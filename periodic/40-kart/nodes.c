/* Every board sends on both FDCAN channels with its own identifier and counts
 * what it hears from each of the others. A fault on one channel never holds
 * up the other: each has its own state and nothing here blocks. */
#include "../periodic.h"
#include "../periodic_schedule.h"
#include "nodes.h"
#include "main.h"
#include <string.h>

extern FDCAN_HandleTypeDef hfdcan1, hfdcan2;

#define box ((volatile NodeBox *)NODES_BASE)
#define RETRY_US 100000u /* pause after a Bus-Off */

typedef struct {
    FDCAN_HandleTypeDef *can;
    GPIO_TypeDef *pins, *stb_port;
    uint32_t rx, tx, stb_pin;
    volatile NodePort *st;
    PeriodicSchedule schedule;
    uint32_t pending, paused_us, counter;
    uint32_t next[NODE_COUNT];
    uint32_t burst, told_us; /* order: repeats left at a short interval, last time on the bus */
} Port;

static Port ports[2] = {
    {.can = &hfdcan1, .pins = GPIOD, .rx = 0, .tx = 1, .st = &box->port[0],
     .stb_port = CAN1_STB_GPIO_Port, .stb_pin = CAN1_STB_Pin},
    {.can = &hfdcan2, .pins = GPIOB, .rx = 12, .tx = 13, .st = &box->port[1],
     .stb_port = CAN2_STB_GPIO_Port, .stb_pin = CAN2_STB_Pin},
};

static uint32_t asked; /* order received or requested, not applied yet */

/* Channels (both), data Mbit/s, role (both), Hz, bytes, ID, pattern. */
const uint32_t periodic_settings[7] = {
    3, NODE_MBPS, 3, NODE_HZ, 64, NODE_BASE_ID + NODE_NUMBER - 1u, NODE_PATTERN
};

static uint32_t last_ms_us;

/* Same clocks as ../periodic.c: 20 MHz crystal, 200 MHz CPU, 80 MHz FDCAN,
 * TIM2 as a free 1 us counter. */
bool periodic_clock_init(void)
{
    static RCC_OscInitTypeDef osc;
    static RCC_ClkInitTypeDef clk;

    /* SRAM4 powers up with random content and ECC. Write every word once. */
    for (uint32_t i = 0; i < sizeof(NodeBox) / 4u; ++i) ((volatile uint32_t *)NODES_BASE)[i] = 0;
    box->node = NODE_NUMBER;
    box->hz = NODE_HZ;
    box->port[0].state = box->port[1].state = PERIODIC_CLOCK_ERROR;
    __DMB();
    box->magic = NODES_MAGIC;

    if (HSE_VALUE != 20000000u || __HAL_RCC_GET_SYSCLK_SOURCE() != RCC_CFGR_SWS_HSI ||
        HAL_PWREx_ConfigSupply(PWR_LDO_SUPPLY) != HAL_OK ||
        HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1) != HAL_OK) return false;

    osc.OscillatorType = RCC_OSCILLATORTYPE_HSE;
    osc.HSEState = RCC_HSE_ON;
    osc.PLL.PLLState = RCC_PLL_ON;
    osc.PLL.PLLSource = RCC_PLLSOURCE_HSE;
    osc.PLL.PLLM = 4;
    osc.PLL.PLLN = 80;
    osc.PLL.PLLP = 2;
    osc.PLL.PLLQ = 5;
    osc.PLL.PLLR = 2;
    osc.PLL.PLLRGE = RCC_PLL1VCIRANGE_2;
    osc.PLL.PLLVCOSEL = RCC_PLL1VCOWIDE;
    if (HAL_RCC_OscConfig(&osc) != HAL_OK) return false;

    clk.ClockType = RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_PCLK1 |
                    RCC_CLOCKTYPE_PCLK2 | RCC_CLOCKTYPE_D1PCLK1 | RCC_CLOCKTYPE_D3PCLK1;
    clk.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
    clk.SYSCLKDivider = RCC_SYSCLK_DIV1;
    clk.AHBCLKDivider = RCC_HCLK_DIV1;
    clk.APB1CLKDivider = RCC_APB1_DIV2;
    clk.APB2CLKDivider = RCC_APB2_DIV2;
    clk.APB3CLKDivider = RCC_APB3_DIV2;
    clk.APB4CLKDivider = RCC_APB4_DIV2;
    if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_4) != HAL_OK ||
        HAL_RCC_GetPCLK1Freq() != 100000000u || HAL_RCC_GetHCLKFreq() != 200000000u) return false;

    __HAL_RCC_TIM2_CLK_ENABLE();
    TIM2->CR1 = 0;
    TIM2->PSC = 199;
    TIM2->ARR = UINT32_MAX;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->SR = 0;
    TIM2->CR1 = TIM_CR1_CEN;
    box->port[0].state = box->port[1].state = PERIODIC_BOOT;
    return true;
}

static uint32_t rx_level(const Port *p) { return (p->pins->IDR >> p->rx) & 1u; }

/* Every wait also ends by a count, should the timer ever stand still. */
static bool wait_rx(const Port *p, uint32_t level, uint32_t limit_us, uint32_t *took)
{
    const uint32_t start = TIM2->CNT;
    for (uint32_t n = 0; n <= limit_us * 200u; ++n) {
        const bool reached = rx_level(p) == level;
        *took = TIM2->CNT - start;
        if (reached) return true;
        if (*took >= limit_us) break;
    }
    return false;
}

/* Up to 39 boards may already be talking. Between two frames in a row the bus
 * is recessive for 11 bits, 22 us, so 24 us means that nobody is sending. */
static bool wait_idle(const Port *p)
{
    const uint32_t start = TIM2->CNT;
    uint32_t since = start;
    for (uint32_t n = 0; n < 1000000u; ++n) {
        const uint32_t now = TIM2->CNT;
        if (!rx_level(p)) since = now;
        else if (now - since >= 24u) return true;
        if (now - start >= 5000u) break;
    }
    return false;
}

/* Eight dominant pulses through the transceiver before the controller starts.
 * Each ends as soon as RX follows, or after 5 us. Another board can still
 * start in the same moment, hence the majority and the shortest release. */
static uint32_t pulse_test(const Port *p, uint32_t *answers)
{
    uint32_t held = 0, dead = 0, shortest = UINT32_MAX, took;
    p->pins->BSRR = 1u << p->tx;
    MODIFY_REG(p->pins->MODER, 3u << (2u * p->tx), 1u << (2u * p->tx));
    for (unsigned i = 0; i < 8; ++i) {
        if (!wait_idle(p)) {
            ++held;
            continue;
        }
        __disable_irq();
        p->pins->BSRR = 1u << (p->tx + 16u);
        const bool answered = wait_rx(p, 0, 5, &took);
        p->pins->BSRR = 1u << p->tx;
        if (answered) {
            (void)wait_rx(p, 1, 50, &took);
            if (took < shortest) shortest = took;
        } else {
            ++dead;
        }
        __enable_irq();
    }
    MODIFY_REG(p->pins->MODER, 3u << (2u * p->tx), 2u << (2u * p->tx));
    *answers = 8u - held - dead;
    p->st->release_us = *answers ? shortest : 0;
    if (held > 4) return PINS_HELD;
    if (dead > 4) return PINS_DEAD;
    return *answers && shortest >= 2u ? PINS_SLOW : PINS_OK;
}

/* STB low is normal mode for both transceivers. Should the board invert that
 * line, only the other level answers, and then to every pulse. */
static void wake_transceiver(Port *p)
{
    uint32_t answers, took;
    HAL_GPIO_WritePin(p->stb_port, p->stb_pin, GPIO_PIN_RESET);
    (void)wait_rx(p, 2, 100, &took); /* no such level: just waits */
    p->st->pins = pulse_test(p, &answers);
    if (p->st->pins != PINS_DEAD) return;
    HAL_GPIO_WritePin(p->stb_port, p->stb_pin, GPIO_PIN_SET);
    (void)wait_rx(p, 2, 100, &took);
    const uint32_t other = pulse_test(p, &answers);
    if (answers == 8u) {
        p->st->pins = other;
        p->st->stb_level = 1;
        return;
    }
    HAL_GPIO_WritePin(p->stb_port, p->stb_pin, GPIO_PIN_RESET);
    (void)wait_rx(p, 2, 100, &took);
}

static bool valid(uint32_t order)
{
    const uint32_t sample = order >> 8 & 0xFFu, offset = order & 0xFFu;
    return (!sample || (sample >= 50u && sample <= 95u)) &&
           (!offset || (offset >= 20u && offset <= 150u));
}

/* Percent of a data bit to quanta. */
static void choose(uint32_t sample, uint32_t offset)
{
    uint32_t before = sample ? (sample * DATA_TQ + 50u) / 100u : DATA_BEFORE;
    if (before > DATA_TQ - 1u) before = DATA_TQ - 1u;
    box->sample = sample;
    box->offset = offset;
    box->data[0] = DATA_PRESCALER;
    box->data[1] = before - 1u;
    box->data[2] = box->data[3] = DATA_TQ - before;
    box->tdco = offset ? (offset * DATA_TQ * DATA_PRESCALER + 50u) / 100u
                       : (before - 1u) * DATA_PRESCALER;
}

/* While the controller is stopped. */
static bool delay_compensation(Port *p)
{
    return HAL_FDCAN_ConfigTxDelayCompensation(p->can, box->tdco, 0) == HAL_OK &&
           HAL_FDCAN_EnableTxDelayCompensation(p->can) == HAL_OK;
}

static bool configure(Port *p)
{
    FDCAN_InitTypeDef *cfg = &p->can->Init;
    cfg->FrameFormat = FDCAN_FRAME_FD_BRS;
    cfg->Mode = FDCAN_MODE_NORMAL;
    /* With many senders a frame often loses arbitration. Without automatic
     * retransmission the controller would drop it. */
    cfg->AutoRetransmission = ENABLE;
    cfg->TransmitPause = DISABLE;
    cfg->ProtocolException = DISABLE;
    cfg->NominalPrescaler = 8; /* 500 kbit/s */
    cfg->NominalTimeSeg1 = 15;
    cfg->NominalTimeSeg2 = 4;
    cfg->NominalSyncJumpWidth = 4;
    cfg->DataPrescaler = box->data[0];
    cfg->DataTimeSeg1 = box->data[1];
    cfg->DataTimeSeg2 = box->data[2];
    cfg->DataSyncJumpWidth = box->data[3];
    cfg->MessageRAMOffset = p == ports ? 0u : 1280u;
    cfg->StdFiltersNbr = 1;
    cfg->ExtFiltersNbr = 0;
    cfg->RxFifo0ElmtsNbr = 64;
    cfg->RxFifo0ElmtSize = FDCAN_DATA_BYTES_64;
    cfg->RxFifo1ElmtsNbr = 0;
    cfg->RxBuffersNbr = 0;
    cfg->TxEventsNbr = 0;
    cfg->TxBuffersNbr = 0;
    /* One frame and one order. In a queue the order goes first, even while
     * the frame is being repeated without success. */
    cfg->TxFifoQueueElmtsNbr = 2;
    cfg->TxFifoQueueMode = FDCAN_TX_QUEUE_OPERATION;
    cfg->TxElmtSize = FDCAN_DATA_BYTES_64;
    MODIFY_REG(p->pins->OSPEEDR, 3u << (2u * p->tx), GPIO_SPEED_FREQ_HIGH << (2u * p->tx));

    const FDCAN_FilterTypeDef filter = {
        .IdType = FDCAN_STANDARD_ID, .FilterIndex = 0, .FilterType = FDCAN_FILTER_RANGE,
        .FilterConfig = FDCAN_FILTER_TO_RXFIFO0,
        .FilterID1 = ORDER_BASE_ID, .FilterID2 = NODE_BASE_ID + NODE_COUNT - 1u
    };
    return HAL_FDCAN_Init(p->can) == HAL_OK &&
        HAL_FDCAN_ConfigGlobalFilter(p->can, FDCAN_REJECT, FDCAN_REJECT,
                                     FDCAN_REJECT_REMOTE, FDCAN_REJECT_REMOTE) == HAL_OK &&
        HAL_FDCAN_ConfigFilter(p->can, (FDCAN_FilterTypeDef *)&filter) == HAL_OK &&
        delay_compensation(p) && HAL_FDCAN_Start(p->can) == HAL_OK;
}

void periodic_init(void)
{
    const bool ready = HAL_RCCEx_GetPeriphCLKFreq(RCC_PERIPHCLK_FDCAN) == 80000000u;
    box->mbps = NODE_MBPS;
    box->nominal[0] = 8;
    box->nominal[1] = 15;
    box->nominal[2] = box->nominal[3] = 4;
    choose(0, 0);
    for (Port *p = ports; p < ports + 2; ++p) {
        if (!ready || p->can->State != HAL_FDCAN_STATE_READY) {
            p->st->state = PERIODIC_CLOCK_ERROR;
            continue;
        }
        wake_transceiver(p);
        p->st->state = configure(p) ? PERIODIC_ACTIVE : PERIODIC_IO_ERROR;
        /* Boards powered up together spread over the period. */
        p->schedule.last_us = TIM2->CNT;
        p->schedule.remainder = (NODE_NUMBER - 1u) * (1000000u / NODE_COUNT);
    }
    last_ms_us = TIM2->CNT;
}

static void transmit(Port *p, uint32_t now)
{
    FDCAN_GlobalTypeDef *reg = p->can->Instance;
    if (p->pending && !(reg->TXBRP & p->pending)) {
        if (reg->TXBTO & p->pending) ++p->st->acked;
        else ++p->st->failed;
        p->pending = 0;
    }
    const uint32_t due = periodic_due(&p->schedule, now, NODE_HZ);
    if (!due) return;
    /* A frame without an answer stays with the controller, which repeats it.
     * It leaves as soon as another board is there. */
    if (p->pending) {
        p->st->skipped += due;
        return;
    }
    p->st->skipped += due - 1u;
    const FDCAN_TxHeaderTypeDef header = {
        .Identifier = NODE_BASE_ID + NODE_NUMBER - 1u, .IdType = FDCAN_STANDARD_ID,
        .TxFrameType = FDCAN_DATA_FRAME, .DataLength = FDCAN_DLC_BYTES_64,
        .ErrorStateIndicator = FDCAN_ESI_ACTIVE, .BitRateSwitch = FDCAN_BRS_ON,
        .FDFormat = FDCAN_FD_CAN, .TxEventFifoControl = FDCAN_NO_TX_EVENTS
    };
    uint8_t data[64];
    memset(data, NODE_PATTERN, sizeof data);
    memcpy(data, &p->counter, 4);
    if (HAL_FDCAN_AddMessageToTxFifoQ(p->can, (FDCAN_TxHeaderTypeDef *)&header, data) != HAL_OK) {
        ++p->st->failed;
        return;
    }
    p->pending = HAL_FDCAN_GetLatestTxFifoQRequestBuffer(p->can);
    ++p->counter;
    ++p->st->sent;
}

static void receive(Port *p)
{
    if (__HAL_FDCAN_GET_FLAG(p->can, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST)) {
        ++p->st->overrun;
        __HAL_FDCAN_CLEAR_FLAG(p->can, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST);
    }
    for (unsigned i = 0; i < 64 && HAL_FDCAN_GetRxFifoFillLevel(p->can, FDCAN_RX_FIFO0); ++i) {
        FDCAN_RxHeaderTypeDef rx;
        uint8_t data[64];
        if (HAL_FDCAN_GetRxMessage(p->can, FDCAN_RX_FIFO0, &rx, data) != HAL_OK) {
            p->st->state = PERIODIC_IO_ERROR;
            return;
        }
        if (rx.Identifier < NODE_BASE_ID) {
            uint32_t order;
            memcpy(&order, data, 4);
            if (rx.DataLength != FDCAN_DLC_BYTES_6 || data[4] != NODE_MBPS || data[5] != REQUEST_KEY ||
                !valid(order)) continue;
            if (order > box->order && order > asked) asked = order;
            else if (order == box->order) p->told_us = TIM2->CNT; /* another board does it */
            continue;
        }
        ++p->st->received;
        const uint32_t from = rx.Identifier - NODE_BASE_ID;
        unsigned k = 4;
        while (k < 64 && data[k] == NODE_PATTERN) ++k;
        if (rx.IdType != FDCAN_STANDARD_ID || from >= NODE_COUNT || k < 64 ||
            rx.RxFrameType != FDCAN_DATA_FRAME || rx.FDFormat != FDCAN_FD_CAN ||
            rx.BitRateSwitch != FDCAN_BRS_ON || rx.DataLength != FDCAN_DLC_BYTES_64) {
            ++p->st->bad;
            continue;
        }
        uint32_t counter;
        memcpy(&counter, data, 4);
        /* A smaller counter is a board that started again. */
        if (p->st->heard[from] && counter > p->next[from])
            p->st->lost[from] += counter - p->next[from];
        p->next[from] = counter + 1u;
        ++p->st->heard[from];
    }
}

static void poll(Port *p)
{
    volatile NodePort *st = p->st;
    FDCAN_GlobalTypeDef *reg = p->can->Instance;
    const uint32_t now = TIM2->CNT;
    if (st->state == PERIODIC_BUS_OFF) {
        /* Hardware sets INIT on Bus-Off. Once it is cleared, BO stays until
         * the bus has been idle for 129 sequences. */
        if (reg->CCCR & FDCAN_CCCR_INIT) {
            if (now - p->paused_us >= RETRY_US) CLEAR_BIT(reg->CCCR, FDCAN_CCCR_INIT);
            return;
        }
        if (reg->PSR & FDCAN_PSR_BO) return;
        p->schedule.last_us = now;
        st->state = PERIODIC_ACTIVE;
    }
    if (st->state != PERIODIC_ACTIVE) return;
    const uint32_t psr = reg->PSR, ecr = reg->ECR;
    const uint32_t lec = psr & FDCAN_PSR_LEC;
    const uint32_t dlec = (psr & FDCAN_PSR_DLEC) >> FDCAN_PSR_DLEC_Pos;
    const uint32_t tdcv = (psr & FDCAN_PSR_TDCV) >> FDCAN_PSR_TDCV_Pos;
    if (tdcv) box->tdcv[p - ports] = tdcv;
    box->errors[p - ports] += (ecr & FDCAN_ECR_CEL) >> FDCAN_ECR_CEL_Pos; /* cleared by reading */
    if (lec && lec != 7u) st->lec = lec;
    if (dlec && dlec != 7u) st->dlec = dlec;
    st->tec = ecr & FDCAN_ECR_TEC;
    st->rec = (ecr & (FDCAN_ECR_REC | FDCAN_ECR_RP)) >> FDCAN_ECR_REC_Pos;
    receive(p);
    if (psr & FDCAN_PSR_BO) {
        ++st->bus_offs;
        p->paused_us = now;
        st->state = PERIODIC_BUS_OFF;
        return;
    }
    transmit(p, now);
}

/* New data timing on both channels, and all counters from zero. */
static void apply(uint32_t order)
{
    choose(order >> 8 & 0xFFu, order & 0xFFu);
    box->order = order;
    for (Port *p = ports; p < ports + 2; ++p) {
        volatile NodePort *st = p->st;
        if (st->state != PERIODIC_ACTIVE && st->state != PERIODIC_BUS_OFF) continue;
        /* Stopping drops the waiting frame. Its number is used again. */
        if (p->pending) --p->counter;
        p->pending = 0;
        if (HAL_FDCAN_Stop(p->can) != HAL_OK) {
            st->state = PERIODIC_IO_ERROR;
            continue;
        }
        MODIFY_REG(p->can->Instance->DBTP,
                   FDCAN_DBTP_DSJW | FDCAN_DBTP_DTSEG2 | FDCAN_DBTP_DTSEG1 | FDCAN_DBTP_DBRP,
                   (box->data[3] - 1u) << FDCAN_DBTP_DSJW_Pos |
                   (box->data[2] - 1u) << FDCAN_DBTP_DTSEG2_Pos |
                   (box->data[1] - 1u) << FDCAN_DBTP_DTSEG1_Pos |
                   (box->data[0] - 1u) << FDCAN_DBTP_DBRP_Pos);
        const bool started = delay_compensation(p) && HAL_FDCAN_Start(p->can) == HAL_OK;
        const uint32_t pins = st->pins, release = st->release_us, level = st->stb_level;
        for (uint32_t i = 0; i < sizeof(NodePort) / 4u; ++i) ((volatile uint32_t *)st)[i] = 0;
        st->pins = pins;
        st->release_us = release;
        st->stb_level = level;
        box->tdcv[p - ports] = box->errors[p - ports] = 0;
        st->state = !started ? PERIODIC_IO_ERROR
                  : p->can->Instance->PSR & FDCAN_PSR_BO ? PERIODIC_BUS_OFF : PERIODIC_ACTIVE;
    }
    box->counting_ms = box->uptime_ms;
}

/* Orders travel at the nominal rate, so they arrive whatever the data timing
 * is. The board with the lowest number keeps repeating the order for boards
 * that are switched on later. The next one takes over when it is gone. */
static void pass_on(Port *p, uint32_t now)
{
    if (!box->order || p->st->state != PERIODIC_ACTIVE ||
        now - p->told_us < (p->burst ? 20000u : 500000u + 20000u * NODE_NUMBER)) return;
    p->told_us = now;
    if (p->burst) --p->burst;
    if (p->can->Instance->TXBRP & ~p->pending) return; /* the last one still waits */
    const FDCAN_TxHeaderTypeDef header = {
        .Identifier = ORDER_BASE_ID + NODE_NUMBER - 1u, .IdType = FDCAN_STANDARD_ID,
        .TxFrameType = FDCAN_DATA_FRAME, .DataLength = FDCAN_DLC_BYTES_6,
        .ErrorStateIndicator = FDCAN_ESI_ACTIVE, .BitRateSwitch = FDCAN_BRS_OFF,
        .FDFormat = FDCAN_CLASSIC_CAN, .TxEventFifoControl = FDCAN_NO_TX_EVENTS
    };
    const uint32_t order = box->order;
    uint8_t data[8] = {0, 0, 0, 0, NODE_MBPS, REQUEST_KEY};
    memcpy(data, &order, 4);
    (void)HAL_FDCAN_AddMessageToTxFifoQ(p->can, (FDCAN_TxHeaderTypeDef *)&header, data);
}

void periodic_poll(void)
{
    const uint32_t ms = (TIM2->CNT - last_ms_us) / 1000u;
    last_ms_us += ms * 1000u;
    box->uptime_ms += ms;
    poll(&ports[0]);
    poll(&ports[1]);
    const uint32_t request = box->request;
    if (request) {
        box->request = 0;
        if (request >> 24 == REQUEST_KEY && valid(request)) {
            asked = ((box->order >> 16) + 1u) << 16 | (request & 0xFFFFu);
            ports[0].burst = ports[1].burst = 10;
        }
    }
    if (asked) apply(asked);
    asked = 0;
    pass_on(&ports[0], TIM2->CNT);
    pass_on(&ports[1], TIM2->CNT);
}
