/* STM32H753VIT6 independent dual-port CAN FD.
 * Wire format and timing profiles adapted from the user's NUCLEO-H723ZG
 * point_to_point examples (CANFD_TEST_TOOL_REAL, 60a870e). */
#include "periodic.h"
#include "periodic_config.h"
#include "main.h"
#include <string.h>

extern FDCAN_HandleTypeDef hfdcan1, hfdcan2;

#include "../periodic_schedule.h"

typedef struct {
    FDCAN_HandleTypeDef *can;
    GPIO_TypeDef *gpio;
    uint16_t stb;
    volatile PeriodicStats *stats;
    uint32_t fault_us;
#if PERIODIC_ROLE == PERIODIC_TX
    PeriodicSchedule schedule;
    uint32_t pending, queued_us;
#endif
    uint8_t data[64];
} Port;

volatile PeriodicStats periodic_stats[2];
static Port ports[] = {
    { .can=&hfdcan1, .gpio=CAN1_STB_GPIO_Port, .stb=CAN1_STB_Pin, .stats=&periodic_stats[0] },
    { .can=&hfdcan2, .gpio=CAN2_STB_GPIO_Port, .stb=CAN2_STB_Pin, .stats=&periodic_stats[1] }
};
#if PERIODIC_ROLE == PERIODIC_TX
static FDCAN_TxHeaderTypeDef header; /* Identical, read-only once started. */
#endif

/* Port mask 3 means both FDCAN controllers. */
const uint32_t periodic_settings[7] = {
    3, PERIODIC_MBPS, PERIODIC_ROLE, PERIODIC_HZ,
    PERIODIC_BYTES, PERIODIC_ID, PERIODIC_PATTERN
};

static uint32_t payload_dlc(void)
{
    /* H7 HAL in this project uses unshifted DLC codes. */
    static const uint8_t lengths[] = {0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};
    for (uint32_t i = 1; i < sizeof lengths; ++i)
        if (lengths[i] == PERIODIC_BYTES) return i;
    return 0; /* Invalid lengths are already rejected by periodic_config.h. */
}

/* Use the PLL1Q selection already made by the generated FDCAN MSP.
 * The periodic application does not start SPI or require a second PLL.
 * Both transceivers are held in standby before entering this function. */
bool periodic_clock_init(void)
{
    static RCC_OscInitTypeDef osc;
    static RCC_ClkInitTypeDef clk;
    periodic_stats[0].state = periodic_stats[1].state = PERIODIC_CLOCK_ERROR;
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
    periodic_stats[0].state = periodic_stats[1].state = PERIODIC_BOOT;
    return true;
}

static bool configure_can(Port *p)
{
    /* Both CubeMX handles are READY with INIT set. Reuse the existing MSP
     * pins and the 80 MHz PLL1Q selection, start each instance separately. */
    FDCAN_HandleTypeDef *can = p->can;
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
#else
    cfg->DataPrescaler = 1;
    cfg->DataTimeSeg1 = 11;
    cfg->DataTimeSeg2 = 4;
#endif
    cfg->DataSyncJumpWidth = cfg->DataTimeSeg2;
    cfg->MessageRAMOffset = can == &hfdcan1 ? 0u : 1280u;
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
    if (can == &hfdcan1) {
        MODIFY_REG(GPIOD->OSPEEDR, GPIO_OSPEEDR_OSPEED1, GPIO_SPEED_FREQ_HIGH << GPIO_OSPEEDR_OSPEED1_Pos);
    } else {
        MODIFY_REG(GPIOB->OSPEEDR, GPIO_OSPEEDR_OSPEED13, GPIO_SPEED_FREQ_HIGH << GPIO_OSPEEDR_OSPEED13_Pos);
    }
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
    memset(p->data, PERIODIC_PATTERN, PERIODIC_BYTES);
#endif
    return HAL_FDCAN_Start(can) == HAL_OK;
}

static void activate(Port *p, uint32_t now)
{
#if PERIODIC_ROLE == PERIODIC_TX
    p->schedule.last_us = now;
    p->schedule.remainder = 0;
#else
    (void)now;
#endif
    p->stats->state = PERIODIC_ACTIVE;
}

void periodic_init(void)
{
    if (HAL_RCCEx_GetPeriphCLKFreq(RCC_PERIPHCLK_FDCAN) != 80000000u) {
        periodic_stats[0].state = periodic_stats[1].state = PERIODIC_CLOCK_ERROR;
        return;
    }
    for (unsigned i = 0; i < 2; ++i) {
        Port *p = &ports[i];
        if (p->can->State != HAL_FDCAN_STATE_READY || !configure_can(p)) {
            p->stats->state = PERIODIC_IO_ERROR;
            continue;
        }
        HAL_GPIO_WritePin(p->gpio, p->stb, GPIO_PIN_RESET);
        activate(p, TIM2->CNT);
    }
}

static void fault(Port *p, enum PeriodicState reason)
{
    HAL_GPIO_WritePin(p->gpio, p->stb, GPIO_PIN_SET);
#if PERIODIC_ROLE == PERIODIC_TX
    if (p->pending) {
        (void)HAL_FDCAN_AbortTxRequest(p->can, p->pending);
        ++p->stats->tx_failed;
        p->pending = 0;
    }
#endif
    if (reason == PERIODIC_BUS_OFF) ++p->stats->bus_offs;
    if (reason == PERIODIC_TX_TIMEOUT) ++p->stats->timeouts;
    p->fault_us = TIM2->CNT;
    p->stats->state = reason;
}

/* Bus-off sets INIT in hardware. Do not reset shared RCC, reallocate RAM,
 * spin on the bus, or touch the other controller during recovery. */
static void recover(Port *p, uint32_t now)
{
    FDCAN_GlobalTypeDef *regs = p->can->Instance;
    uint32_t elapsed = now - p->fault_us;
    if (p->stats->state == PERIODIC_BUS_OFF || p->stats->state == PERIODIC_TX_TIMEOUT) {
        if (elapsed < 1000000u) return;
        HAL_GPIO_WritePin(p->gpio, p->stb, GPIO_PIN_RESET);
        p->fault_us = now;
        p->stats->state = PERIODIC_RECOVERING;
    } else if (p->stats->state == PERIODIC_RECOVERING && elapsed >= 1000u) {
        /* Let the transceiver wake, then allow M_CAN to observe bus idle.
         * Only write INIT when set, so a long recovery is not restarted. */
        if (regs->CCCR & FDCAN_CCCR_INIT) {
            CLEAR_BIT(regs->CCCR, FDCAN_CCCR_INIT);
            p->fault_us = now;
            return;
        }
        if (regs->PSR & FDCAN_PSR_BO) return;
        if (regs->TXBRP) {
            if (elapsed >= 100000u) {
                (void)HAL_FDCAN_AbortTxRequest(p->can, regs->TXBRP);
                fault(p, PERIODIC_TX_TIMEOUT);
            }
            return;
        }
        ++p->stats->recoveries;
        activate(p, now);
    }
}

#if PERIODIC_ROLE == PERIODIC_TX
static void transmit(Port *p, uint32_t now)
{
    /* TX FIFO acceptance is separate from successful transmission.
     * In DAR mode a single failed attempt may report a cancellation. */
    if (p->pending) {
        const uint32_t waiting = p->can->Instance->TXBRP & p->pending;
        if (!waiting && (p->can->Instance->TXBTO & p->pending)) {
            ++p->stats->tx_confirmed;
            p->pending = 0;
        } else if (!waiting && (p->can->Instance->TXBCF & p->pending)) {
            ++p->stats->tx_failed;
            p->pending = 0;
        } else if (now - p->queued_us >= 100000u) {
            fault(p, PERIODIC_TX_TIMEOUT);
            return;
        }
    }
    uint32_t due = periodic_due(&p->schedule, now, PERIODIC_HZ);
    if (!due) return;
    p->stats->tx_skipped += due - 1u;
    if (p->pending || !HAL_FDCAN_GetTxFifoFreeLevel(p->can)) {
        ++p->stats->tx_skipped;
        return;
    }
    if (HAL_FDCAN_AddMessageToTxFifoQ(p->can, &header, p->data) != HAL_OK) {
        ++p->stats->tx_failed;
        return;
    }
    ++p->stats->tx_enqueued;
    p->pending = HAL_FDCAN_GetLatestTxFifoQRequestBuffer(p->can);
    p->queued_us = now;
    if (!p->pending || (p->pending & ~0xFFu)) fault(p, PERIODIC_IO_ERROR);
}
#else
static void receive(Port *p)
{
    if (__HAL_FDCAN_GET_FLAG(p->can, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST)) {
        ++p->stats->rx_overrun;
        __HAL_FDCAN_CLEAR_FLAG(p->can, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST);
    }
    for (unsigned i = 0; i < 4 && HAL_FDCAN_GetRxFifoFillLevel(p->can, FDCAN_RX_FIFO0); ++i) {
        FDCAN_RxHeaderTypeDef rx;
        if (HAL_FDCAN_GetRxMessage(p->can, FDCAN_RX_FIFO0, &rx, p->data) != HAL_OK) {
            fault(p, PERIODIC_IO_ERROR);
            return;
        }
        ++p->stats->rx_total;
        if (rx.IdType != FDCAN_STANDARD_ID || rx.Identifier != PERIODIC_ID ||
            rx.RxFrameType != FDCAN_DATA_FRAME || rx.FDFormat != FDCAN_FD_CAN ||
            rx.BitRateSwitch != FDCAN_BRS_ON || rx.DataLength != payload_dlc()) {
            ++p->stats->rx_header_error;
            continue;
        }
        unsigned k = 0;
        while (k < PERIODIC_BYTES && p->data[k] == PERIODIC_PATTERN) ++k;
        if (k == PERIODIC_BYTES) ++p->stats->rx_ok;
        else ++p->stats->rx_payload_error;
    }
}
#endif

static void poll_port(Port *p)
{
    if (p->stats->state != PERIODIC_ACTIVE) {
        recover(p, TIM2->CNT);
        return;
    }
    const uint32_t psr = p->can->Instance->PSR, ecr = p->can->Instance->ECR;
    const uint32_t lec = psr & FDCAN_PSR_LEC;
    const uint32_t dlec = (psr & FDCAN_PSR_DLEC) >> FDCAN_PSR_DLEC_Pos;
    if (lec && lec != 7u) p->stats->lec = lec;
    if (dlec && dlec != 7u) p->stats->dlec = dlec;
    p->stats->tec = ecr & FDCAN_ECR_TEC;
    p->stats->rec = (ecr & (FDCAN_ECR_REC | FDCAN_ECR_RP)) >> FDCAN_ECR_REC_Pos;
    if (psr & FDCAN_PSR_BO) {
        fault(p, PERIODIC_BUS_OFF);
        return;
    }
#if PERIODIC_ROLE == PERIODIC_TX
    transmit(p, TIM2->CNT);
#else
    receive(p);
#endif
}

void periodic_poll(void)
{
    poll_port(&ports[0]);
    poll_port(&ports[1]);
}
