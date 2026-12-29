/* STM32H753VIT6 standalone point-to-point CAN FD.
 * Wire format and timing profiles adapted from the user's NUCLEO-H723ZG
 * point_to_point examples (CANFD_TEST_TOOL_REAL, 60a870e). */
#include "periodic.h"
#include "periodic_config.h"
#include "main.h"
#include <string.h>

extern FDCAN_HandleTypeDef hfdcan1, hfdcan2;

#if PERIODIC_ROLE == PERIODIC_TX
#include "periodic_schedule.h"
static PeriodicSchedule schedule;
static FDCAN_TxHeaderTypeDef header;
static uint32_t pending, queued_us;
#endif

volatile PeriodicStats periodic_stats;
const uint32_t periodic_settings[7] = {
    PERIODIC_CHANNEL, PERIODIC_MBPS, PERIODIC_ROLE, PERIODIC_HZ,
    PERIODIC_BYTES, PERIODIC_ID, PERIODIC_PATTERN
};

#if PERIODIC_CHANNEL == 1
static FDCAN_HandleTypeDef *const can = &hfdcan1;
#else
static FDCAN_HandleTypeDef *const can = &hfdcan2;
#endif
#define RETRY_US 100000u /* pause after a Bus-Off or a stuck request */
static uint32_t paused_us;

/* The HAL accesses whole words even for short CAN FD payloads. */
static uint8_t data[64];

static uint32_t payload_dlc(void)
{
    /* H7 HAL in this project uses unshifted DLC codes. */
    static const uint8_t lengths[] = {0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};
    for (uint32_t i = 1; i < sizeof lengths; ++i)
        if (lengths[i] == PERIODIC_BYTES) return i;
    return 0; /* Invalid lengths are already rejected by periodic_config.h. */
}

static void set_stb(GPIO_PinState level)
{
#if PERIODIC_CHANNEL == 1
    HAL_GPIO_WritePin(CAN1_STB_GPIO_Port, CAN1_STB_Pin, level);
#else
    HAL_GPIO_WritePin(CAN2_STB_GPIO_Port, CAN2_STB_Pin, level);
#endif
}

static void drop_pending(void)
{
#if PERIODIC_ROLE == PERIODIC_TX
    if (pending) {
        (void)HAL_FDCAN_AbortTxRequest(can, pending);
        ++periodic_stats.tx_failed;
        pending = 0;
    }
#endif
}

static void stop(enum PeriodicState reason)
{
    HAL_GPIO_WritePin(CAN1_STB_GPIO_Port, CAN1_STB_Pin, GPIO_PIN_SET);
    HAL_GPIO_WritePin(CAN2_STB_GPIO_Port, CAN2_STB_Pin, GPIO_PIN_SET);
    drop_pending();
    periodic_stats.state = reason;
}

/* A bus fault. The transceiver stays awake and the board tries again. */
static void pause(enum PeriodicState reason)
{
    drop_pending();
    paused_us = TIM2->CNT;
    periodic_stats.state = reason;
}

static void resume(void)
{
    const uint32_t now = TIM2->CNT;
    if (now - paused_us < RETRY_US) return;
    paused_us = now;
    if (can->Instance->CCCR & FDCAN_CCCR_INIT) {
        /* Hardware sets INIT on Bus-Off. Recovery takes 129 idle sequences
         * from here, so look again after the next pause. */
        CLEAR_BIT(can->Instance->CCCR, FDCAN_CCCR_INIT);
        return;
    }
    if (can->Instance->PSR & FDCAN_PSR_BO) return;
#if PERIODIC_ROLE == PERIODIC_TX
    schedule.last_us = now;
    schedule.remainder = 0;
#endif
    periodic_stats.state = PERIODIC_ACTIVE;
}

#if PERIODIC_CHANNEL == 1
#define PIN_PORT GPIOD
#define PIN_RX 0u
#define PIN_TX 1u
#else
#define PIN_PORT GPIOB
#define PIN_RX 12u
#define PIN_TX 13u
#endif

/* Every wait also ends by a count, should the timer ever stand still. */
static void wait_us(uint32_t us)
{
    const uint32_t start = TIM2->CNT;
    for (uint32_t n = 0; n < us * 200u && TIM2->CNT - start < us; ++n) { }
}

static bool wait_rx(uint32_t level, uint32_t limit_us, uint32_t *took)
{
    const uint32_t start = TIM2->CNT;
    for (uint32_t n = 0; n <= limit_us * 200u; ++n) {
        const bool reached = ((PIN_PORT->IDR >> PIN_RX) & 1u) == level;
        *took = TIM2->CNT - start;
        if (reached) return true;
        if (*took >= limit_us) break;
    }
    return false;
}

/* Eight dominant pulses of at most 5 us through the transceiver, before the
 * controller starts. TIM2 resolves 1 us, half a nominal bit. */
static uint32_t pulse_test(uint32_t *answers)
{
    uint32_t held = 0, dead = 0, longest = 0, took;
    PIN_PORT->BSRR = 1u << PIN_TX;
    MODIFY_REG(PIN_PORT->MODER, 3u << (2u * PIN_TX), 1u << (2u * PIN_TX));
    for (unsigned i = 0; i < 8; ++i) {
        wait_us(20);
        if (!wait_rx(1, 50, &took)) {
            ++held;
            continue;
        }
        __disable_irq();
        PIN_PORT->BSRR = 1u << (PIN_TX + 16u);
        const bool answered = wait_rx(0, 5, &took);
        PIN_PORT->BSRR = 1u << PIN_TX;
        if (answered) {
            (void)wait_rx(1, 50, &took);
            if (took > longest) longest = took;
        } else {
            ++dead;
        }
        __enable_irq();
    }
    MODIFY_REG(PIN_PORT->MODER, 3u << (2u * PIN_TX), 2u << (2u * PIN_TX));
    *answers = 8u - held - dead;
    periodic_stats.release_us = longest;
    if (held > 4) return PINS_HELD;
    if (dead > 4) return PINS_DEAD;
    return longest >= 2 ? PINS_SLOW : PINS_OK;
}

/* STB low is normal mode for both transceivers. Should the board invert that
 * line, only the other level answers, and then to every pulse. */
static void wake_transceiver(void)
{
    uint32_t answers;
    set_stb(GPIO_PIN_RESET);
    wait_us(100);
    periodic_stats.pins = pulse_test(&answers);
    if (periodic_stats.pins != PINS_DEAD) return;
    set_stb(GPIO_PIN_SET);
    wait_us(100);
    const uint32_t other = pulse_test(&answers);
    if (answers == 8) {
        periodic_stats.pins = other;
        periodic_stats.stb_level = 1;
        return;
    }
    set_stb(GPIO_PIN_RESET);
    wait_us(100);
}

/* Use the PLL1Q selection already made by the generated FDCAN MSP.
 * The periodic application does not start SPI or require a second PLL.
 * Both transceivers are held in standby before entering this function. */
bool periodic_clock_init(void)
{
    static RCC_OscInitTypeDef osc;
    static RCC_ClkInitTypeDef clk;
    periodic_stats.state = PERIODIC_CLOCK_ERROR;
    if (HSE_VALUE != 20000000u || __HAL_RCC_GET_SYSCLK_SOURCE() != RCC_CFGR_SWS_HSI ||
        HAL_PWREx_ConfigSupply(PWR_LDO_SUPPLY) != HAL_OK ||
        HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1) != HAL_OK) return false;

    /* 20 MHz crystal / 4 * 80 = 400 MHz. P / 2 = CPU, Q / 5 = FDCAN. */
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
    if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_4) != HAL_OK) return false;

    if (HAL_RCC_GetPCLK1Freq() != 100000000u || HAL_RCC_GetHCLKFreq() != 200000000u)
        return false;

    /* TIM2 is reserved exclusively as a 32-bit, 1 us timebase. PCLK1 x 2. */
    __HAL_RCC_TIM2_CLK_ENABLE();
    TIM2->CR1 = 0;
    TIM2->PSC = 199;
    TIM2->ARR = UINT32_MAX;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->SR = 0;
    TIM2->CR1 = TIM_CR1_CEN;
    periodic_stats.state = PERIODIC_BOOT;
    return true;
}

static bool configure_can(void)
{
    /* Both CubeMX handles are READY with INIT set. Reuse the existing MSP
     * pins and the 80 MHz PLL1Q selection, then start only one instance. */
    FDCAN_InitTypeDef *cfg = &can->Init;
    cfg->FrameFormat = FDCAN_FRAME_FD_BRS;
    cfg->Mode = FDCAN_MODE_NORMAL;
    cfg->AutoRetransmission = DISABLE;
    cfg->TransmitPause = DISABLE;
    cfg->ProtocolException = DISABLE;
    cfg->NominalPrescaler = 8;
    cfg->NominalTimeSeg1 = 15;
    cfg->NominalTimeSeg2 = 4;
    cfg->NominalSyncJumpWidth = 4;
#if PERIODIC_MBPS == 2
    cfg->DataPrescaler = 2;
    cfg->DataTimeSeg1 = 15;
    cfg->DataTimeSeg2 = 4;
#elif PERIODIC_MBPS == 5
    cfg->DataPrescaler = 1;
    cfg->DataTimeSeg1 = 11;
    cfg->DataTimeSeg2 = 4;
#else
    cfg->DataPrescaler = 1;
    cfg->DataTimeSeg1 = 7;
    cfg->DataTimeSeg2 = 2;
#endif
    cfg->DataSyncJumpWidth = cfg->DataTimeSeg2;
    cfg->MessageRAMOffset = (PERIODIC_CHANNEL - 1u) * 1280u;
    cfg->StdFiltersNbr = 1;
    cfg->ExtFiltersNbr = 0;
    cfg->RxFifo0ElmtsNbr = 32;
    cfg->RxFifo0ElmtSize = FDCAN_DATA_BYTES_64;
    cfg->RxFifo1ElmtsNbr = 0;
    cfg->RxBuffersNbr = 0;
    cfg->TxEventsNbr = 0;
    cfg->TxBuffersNbr = 0;
    cfg->TxFifoQueueElmtsNbr = 8;
    cfg->TxFifoQueueMode = FDCAN_TX_FIFO_OPERATION;
    cfg->TxElmtSize = FDCAN_DATA_BYTES_64;
#if PERIODIC_CHANNEL == 1
    MODIFY_REG(GPIOD->OSPEEDR, GPIO_OSPEEDR_OSPEED1, GPIO_SPEED_FREQ_HIGH << GPIO_OSPEEDR_OSPEED1_Pos);
#else
    MODIFY_REG(GPIOB->OSPEEDR, GPIO_OSPEEDR_OSPEED13, GPIO_SPEED_FREQ_HIGH << GPIO_OSPEEDR_OSPEED13_Pos);
#endif
    if (HAL_FDCAN_Init(can) != HAL_OK ||
        HAL_FDCAN_ConfigGlobalFilter(can, FDCAN_REJECT, FDCAN_REJECT,
                                     FDCAN_REJECT_REMOTE, FDCAN_REJECT_REMOTE) != HAL_OK) return false;
#if PERIODIC_ROLE == PERIODIC_RX
    FDCAN_FilterTypeDef filter = {0};
    filter.IdType = FDCAN_STANDARD_ID;
    filter.FilterIndex = 0;
    filter.FilterType = FDCAN_FILTER_MASK;
    filter.FilterConfig = FDCAN_FILTER_TO_RXFIFO0;
    filter.FilterID1 = PERIODIC_ID;
    filter.FilterID2 = 0x7FFu;
    if (HAL_FDCAN_ConfigFilter(can, &filter) != HAL_OK) return false;
#else
    const uint32_t offset = cfg->DataTimeSeg1 * cfg->DataPrescaler;
    if (HAL_FDCAN_ConfigTxDelayCompensation(can, offset, 0) != HAL_OK ||
        HAL_FDCAN_EnableTxDelayCompensation(can) != HAL_OK) return false;
    header.Identifier = PERIODIC_ID;
    header.IdType = FDCAN_STANDARD_ID;
    header.TxFrameType = FDCAN_DATA_FRAME;
    header.DataLength = payload_dlc();
    header.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
    header.BitRateSwitch = FDCAN_BRS_ON;
    header.FDFormat = FDCAN_FD_CAN;
    header.TxEventFifoControl = FDCAN_NO_TX_EVENTS;
    memset(data, PERIODIC_PATTERN, PERIODIC_BYTES);
#endif
    return HAL_FDCAN_Start(can) == HAL_OK;
}

void periodic_init(void)
{
    if (HAL_RCCEx_GetPeriphCLKFreq(RCC_PERIPHCLK_FDCAN) != 80000000u ||
        hfdcan1.State != HAL_FDCAN_STATE_READY || hfdcan2.State != HAL_FDCAN_STATE_READY) {
        stop(PERIODIC_CLOCK_ERROR);
        return;
    }
    wake_transceiver();
    if (!configure_can()) {
        stop(PERIODIC_IO_ERROR);
        return;
    }
#if PERIODIC_ROLE == PERIODIC_TX
    schedule.last_us = TIM2->CNT;
#endif
    periodic_stats.state = PERIODIC_ACTIVE;
}

#if PERIODIC_ROLE == PERIODIC_TX
static void transmit(uint32_t now)
{
    /* TX FIFO acceptance is separate from successful transmission.
     * In DAR mode a single failed attempt may report a cancellation. */
    if (pending) {
        const uint32_t waiting = can->Instance->TXBRP & pending;
        if (!waiting && (can->Instance->TXBTO & pending)) {
            ++periodic_stats.tx_confirmed;
            pending = 0;
        } else if (!waiting && (can->Instance->TXBCF & pending)) {
            ++periodic_stats.tx_failed;
            pending = 0;
        } else if (now - queued_us >= 100000u) {
            pause(PERIODIC_TX_TIMEOUT);
            return;
        }
    }
    uint32_t due = periodic_due(&schedule, now, PERIODIC_HZ);
    if (!due) return;
    periodic_stats.tx_skipped += due - 1u;
    if (pending || !HAL_FDCAN_GetTxFifoFreeLevel(can)) {
        ++periodic_stats.tx_skipped;
        return;
    }
    if (HAL_FDCAN_AddMessageToTxFifoQ(can, &header, data) != HAL_OK) {
        ++periodic_stats.tx_failed;
        return;
    }
    ++periodic_stats.tx_enqueued;
    pending = HAL_FDCAN_GetLatestTxFifoQRequestBuffer(can);
    queued_us = now;
    if (!pending || (pending & ~0xFFu)) stop(PERIODIC_IO_ERROR);
}
#else
static void receive(void)
{
    if (__HAL_FDCAN_GET_FLAG(can, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST)) {
        ++periodic_stats.rx_overrun;
        __HAL_FDCAN_CLEAR_FLAG(can, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST);
    }
    for (unsigned i = 0; i < 32 && HAL_FDCAN_GetRxFifoFillLevel(can, FDCAN_RX_FIFO0); ++i) {
        FDCAN_RxHeaderTypeDef rx;
        if (HAL_FDCAN_GetRxMessage(can, FDCAN_RX_FIFO0, &rx, data) != HAL_OK) {
            stop(PERIODIC_IO_ERROR);
            return;
        }
        ++periodic_stats.rx_total;
        if (rx.IdType != FDCAN_STANDARD_ID || rx.Identifier != PERIODIC_ID ||
            rx.RxFrameType != FDCAN_DATA_FRAME || rx.FDFormat != FDCAN_FD_CAN ||
            rx.BitRateSwitch != FDCAN_BRS_ON || rx.DataLength != payload_dlc()) {
            ++periodic_stats.rx_header_error;
            continue;
        }
        unsigned k = 0;
        while (k < PERIODIC_BYTES && data[k] == PERIODIC_PATTERN) ++k;
        if (k == PERIODIC_BYTES) ++periodic_stats.rx_ok;
        else ++periodic_stats.rx_payload_error;
    }
}
#endif

void periodic_poll(void)
{
    if (periodic_stats.state == PERIODIC_BUS_OFF || periodic_stats.state == PERIODIC_TX_TIMEOUT) {
        resume();
        return;
    }
    if (periodic_stats.state != PERIODIC_ACTIVE) return;
    const uint32_t psr = can->Instance->PSR, ecr = can->Instance->ECR;
    const uint32_t lec = psr & FDCAN_PSR_LEC;
    const uint32_t dlec = (psr & FDCAN_PSR_DLEC) >> FDCAN_PSR_DLEC_Pos;
    if (lec && lec != 7u) periodic_stats.lec = lec;
    if (dlec && dlec != 7u) periodic_stats.dlec = dlec;
    periodic_stats.tec = ecr & FDCAN_ECR_TEC;
    periodic_stats.rec = (ecr & (FDCAN_ECR_REC | FDCAN_ECR_RP)) >> FDCAN_ECR_REC_Pos;
    if (psr & FDCAN_PSR_BO) {
        ++periodic_stats.bus_offs;
        pause(PERIODIC_BUS_OFF);
        return;
    }
#if PERIODIC_ROLE == PERIODIC_TX
    transmit(TIM2->CNT);
#else
    receive();
#endif
}
