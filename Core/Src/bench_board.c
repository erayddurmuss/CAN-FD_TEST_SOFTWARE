/* STM32H753VIT6 board port. The generated peripherals are stopped until
 * commissioning. Route 0 runs both FDCAN connectors side by side. */
#include "bench_board.h"
#include "bench_config.h"
#include "bench_bridge.h"
#include "bench_swd.h"
#include "main.h"

extern FDCAN_HandleTypeDef hfdcan1, hfdcan2;

/* tools/inventory.py produces this optional, local-only table. For IAR
 * versions without __has_include, set BENCH_USE_INVENTORY=1 explicitly. */
#ifndef BENCH_USE_INVENTORY
#if defined(__has_include)
#if __has_include("bench_inventory.inc")
#define BENCH_USE_INVENTORY 1
#endif
#endif
#endif
#ifndef BENCH_USE_INVENTORY
#define BENCH_USE_INVENTORY 0
#endif

#if BENCH_USE_INVENTORY
static const struct {
    uint32_t uid[3];
    BenchBoardConfig config;
} inventory[] = {
#include "bench_inventory.inc"
};
#endif

#if BENCH_USE_INVENTORY && BENCH_FIXED_ADDRESS
#error "Use either a UID inventory or a fixed board address"
#endif
volatile BenchBoardConfig bench_board_config = {
    BENCH_FIXED_ADDRESS, BENCH_FIXED_ROUTE, BENCH_FIXED_ADDRESS == 1
};
volatile enum BenchBoardState bench_board_state;
static bool gateway;

/* One connector with its controller, protocol node, commands and errors.
 * With route 0 two of them run side by side in the same loop. They share only
 * the clock and the PC link, and neither ever waits for the other's bus. */
#define COMMANDS 16u /* A 64-byte upload, PREPARE, START and spare. */
typedef struct {
    FDCAN_HandleTypeDef *h;
    BenchBridge bridge; /* Other boards use only its node. */
    /* Pending data frames, including the last queued one, which may still be
     * pending after the node reaches DONE. */
    uint32_t data_pending, data_since[8];
    /* The rest is used with route 0 only. */
    bool linked;        /* Other boards stay silent until N01 is heard. */
    bool was_off;       /* Reported until a frame gets through again. */
    uint32_t restarted;
    uint8_t command[COMMANDS][BENCH_CMD_LEN];
    uint8_t first, waiting;
    uint32_t command_mask, command_since; /* Command in the TX FIFO */
} Channel;
static Channel channels[2];
static bool dual;
static Channel *uart_lane; /* UART4 is too slow for the status of two buses. */
static BenchPort port;     /* The only port of a single-route board. */

__weak bool bench_board_open_external(uint8_t route, BenchPort *p)
{
    (void)route;
    (void)p;
    return false;
}

static void serial_sink(void *ctx, const char *bytes, uint16_t len)
{
    if (dual && !bench_swd_active() && bytes[0] != 'G' && ctx != uart_lane) return;
    bench_board_serial_write(bytes, len);
}

/* Clock transition only from the supplied .ioc's HSI boot profile. Both
 * generated FDCAN handles are READY (INIT=1) here. No MSP reinitialization
 * after selecting PLL2Q, since the generated MSP selects PLL1Q. */
static bool setup_clock(void)
{
    /* This initializer executes once. Keep bulky HAL structs off the IAR stack. */
    static RCC_OscInitTypeDef osc;
    static RCC_ClkInitTypeDef clk;
    static RCC_PeriphCLKInitTypeDef can;

    if (HSE_VALUE != 20000000u || __HAL_RCC_GET_SYSCLK_SOURCE() != RCC_CFGR_SWS_HSI ||
        !__HAL_RCC_GET_FLAG(RCC_FLAG_HSERDY) ||
        hfdcan1.State != HAL_FDCAN_STATE_READY || hfdcan2.State != HAL_FDCAN_STATE_READY ||
        HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1) != HAL_OK) {
        return false;
    }

    /* PLL1P = 20 / 4 * 80 / 2 = 200 MHz. Preserve PLL1Q = 50 MHz for SPI. */
    osc.OscillatorType = RCC_OSCILLATORTYPE_NONE;
    osc.PLL.PLLState = RCC_PLL_ON;
    osc.PLL.PLLSource = RCC_PLLSOURCE_HSE;
    osc.PLL.PLLM = 4;
    osc.PLL.PLLN = 80;
    osc.PLL.PLLP = 2;
    osc.PLL.PLLQ = 8;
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

    can.PeriphClockSelection = RCC_PERIPHCLK_FDCAN;
    can.FdcanClockSelection = RCC_FDCANCLKSOURCE_PLL2;
    can.PLL2.PLL2M = 4;
    can.PLL2.PLL2N = 64;
    can.PLL2.PLL2P = 4;
    can.PLL2.PLL2Q = 4;
    can.PLL2.PLL2R = 4;
    can.PLL2.PLL2RGE = RCC_PLL2VCIRANGE_2;
    can.PLL2.PLL2VCOSEL = RCC_PLL2VCOWIDE;
    if (HAL_RCCEx_PeriphCLKConfig(&can) != HAL_OK ||
        HAL_RCCEx_GetPeriphCLKFreq(RCC_PERIPHCLK_FDCAN) != 80000000u ||
        HAL_RCC_GetPCLK1Freq() != 100000000u || HAL_RCC_GetHCLKFreq() != 200000000u) {
        return false;
    }

    /* TIM2 is reserved exclusively as a 32-bit, 1 us timebase. PCLK1 x 2. */
    __HAL_RCC_TIM2_CLK_ENABLE();
    TIM2->CR1 = 0;
    TIM2->PSC = 199;
    TIM2->ARR = UINT32_MAX;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->SR = 0;
    TIM2->CR1 = TIM_CR1_CEN;
    return true;
}

static uint8_t route_of(const Channel *c)
{
    return c->h == &hfdcan1 ? 1u : 2u;
}

/* Drops data and status. A command in the FIFO still has to go out. */
static void fd_abort(void *ctx)
{
    Channel *c = ctx;
    (void)HAL_FDCAN_AbortTxRequest(c->h, (c->h->Instance->TXBRP | c->data_pending) & ~c->command_mask);
    c->data_pending = 0;
}

static bool fd_rate(void *ctx, uint8_t rate)
{
    Channel *c = ctx;
    FDCAN_HandleTypeDef *h = c->h;
    /* Single foreground caller. Keep the full HAL profile off the 1 KiB
     * IAR stack, including when PREPARE arrives through the serial gateway. */
    static FDCAN_InitTypeDef cfg;
    cfg.DataPrescaler = 1;
    switch (rate) {
    case 2:
        cfg.DataTimeSeg1 = 31;
        cfg.DataTimeSeg2 = 8;
        break;
    case 5:
        cfg.DataTimeSeg1 = 12;
        cfg.DataTimeSeg2 = 3;
        break;
    case 8:
        if (h != &hfdcan1) return false;
        cfg.DataTimeSeg1 = 7;
        cfg.DataTimeSeg2 = 2;
        break;
    default:
        return false;
    }

    if (h->State == HAL_FDCAN_STATE_BUSY) {
        /* A management command is confirmed on the wire before its local
         * execution. Pending old status frames may now be discarded. */
        if (h->Instance->PSR & FDCAN_PSR_BO) return false;
        fd_abort(c);
        /* Do not clear message RAM (including queued RX) for the same rate. */
        if (h->Init.DataTimeSeg1 == cfg.DataTimeSeg1) return true;

        /* HAL_FDCAN_Stop polls INIT only 50 times. Allow the current CAN
         * frame to finish, then let HAL perform the normal state transition.
         * SysTick also bounds the wait if the microsecond timer stalls. */
        uint32_t start_us = TIM2->CNT, start_ms = HAL_GetTick();
        SET_BIT(h->Instance->CCCR, FDCAN_CCCR_INIT);
        while (!(h->Instance->CCCR & FDCAN_CCCR_INIT)) {
            if (TIM2->CNT - start_us >= 4000u || HAL_GetTick() - start_ms >= 5u) break;
        }
        if (HAL_FDCAN_Stop(h) != HAL_OK) return false;
    }
    if (h->State != HAL_FDCAN_STATE_READY) return false;
    cfg.FrameFormat = FDCAN_FRAME_FD_BRS;
    cfg.Mode = FDCAN_MODE_NORMAL;
    cfg.AutoRetransmission = ENABLE;
    cfg.ProtocolException = ENABLE;
    cfg.NominalPrescaler = 1;
    cfg.NominalTimeSeg1 = 127;
    cfg.NominalTimeSeg2 = 32;
    cfg.NominalSyncJumpWidth = 16;
    cfg.DataSyncJumpWidth = cfg.DataTimeSeg2;
    /* Each instance uses (48 + 8) * 18 = 1008 words, in separate banks. */
    cfg.MessageRAMOffset = (h == &hfdcan1) ? 0u : 1280u;
    cfg.RxFifo0ElmtsNbr = 48;
    cfg.RxFifo0ElmtSize = FDCAN_DATA_BYTES_64;
    cfg.TxFifoQueueElmtsNbr = 8;
    cfg.TxFifoQueueMode = FDCAN_TX_FIFO_OPERATION;
    cfg.TxElmtSize = FDCAN_DATA_BYTES_64;
    h->Init = cfg;

    /* Initial TDC offset in CAN core cycles. Qualify it on the physical bus. */
    return HAL_FDCAN_Init(h) == HAL_OK &&
           HAL_FDCAN_ConfigGlobalFilter(h, FDCAN_REJECT, FDCAN_ACCEPT_IN_RX_FIFO0,
                                        FDCAN_REJECT_REMOTE, FDCAN_REJECT_REMOTE) == HAL_OK &&
           HAL_FDCAN_ConfigTxDelayCompensation(h, cfg.DataTimeSeg1 + 1u, 0u) == HAL_OK &&
           HAL_FDCAN_EnableTxDelayCompensation(h) == HAL_OK &&
           HAL_FDCAN_Start(h) == HAL_OK;
}

static const uint8_t length_by_dlc[16] = {
     0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64
};

/* Returns the TX buffer in *mask. 1 = queued, 0 = FIFO full, -1 = error. */
static int fd_queue(Channel *c, const BenchFrame *frame, uint32_t *mask)
{
    FDCAN_HandleTypeDef *h = c->h;
    FDCAN_TxHeaderTypeDef tx = {0};
    uint32_t dlc = 0;
    while (dlc < 16 && length_by_dlc[dlc] != frame->len) ++dlc;
    if (dlc == 16 || frame->id > 0x1fffffffu || h->State != HAL_FDCAN_STATE_BUSY ||
        (h->Instance->PSR & FDCAN_PSR_BO)) return -1;
    if (HAL_FDCAN_GetTxFifoFreeLevel(h) == 0) return 0;
    tx.Identifier = frame->id;
    tx.IdType = FDCAN_EXTENDED_ID;
    tx.TxFrameType = FDCAN_DATA_FRAME;
    tx.DataLength = dlc;
    tx.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
    tx.BitRateSwitch = frame->brs ? FDCAN_BRS_ON : FDCAN_BRS_OFF;
    tx.FDFormat = FDCAN_FD_CAN;
    tx.TxEventFifoControl = FDCAN_NO_TX_EVENTS;
    if (HAL_FDCAN_AddMessageToTxFifoQ(h, &tx, frame->data) != HAL_OK) return -1;

    *mask = HAL_FDCAN_GetLatestTxFifoQRequestBuffer(h);
    if (!*mask || *mask > 0x80u) return -1; /* Eight TX FIFO entries. */
    c->data_pending &= ~*mask;
    if (frame->brs) {
        c->data_since[__CLZ(__RBIT(*mask))] = TIM2->CNT;
        c->data_pending |= *mask;
    }
    return 1;
}

static int fd_send(void *ctx, const BenchFrame *frame)
{
    Channel *c = ctx;
    FDCAN_HandleTypeDef *h = c->h;
    uint32_t mask;
    int queued = fd_queue(c, frame, &mask);
    if (queued != 1) return queued;
    if (frame->id == BENCH_CMD_ID) {
        /* Gateway commands only. A PREPARE can reinitialize this controller.
         * Never lose the triggering frame by switching as soon as it queues.
         * With two buses the wait is done by dual_commands instead. */
        uint32_t start_us = TIM2->CNT, start_ms = HAL_GetTick();
        while ((h->Instance->TXBRP & mask) || !(h->Instance->TXBTO & mask)) {
            if (TIM2->CNT - start_us >= 20000u || HAL_GetTick() - start_ms >= 21u ||
                (h->Instance->PSR & FDCAN_PSR_BO)) {
                (void)HAL_FDCAN_AbortTxRequest(h, mask);
                return -1;
            }
        }
    }
    bench_swd_trace(frame, route_of(c), true, TIM2->CNT);
    return 1;
}

static int fd_receive(void *ctx, BenchFrame *frame)
{
    Channel *c = ctx;
    FDCAN_RxHeaderTypeDef rx;
    if (!HAL_FDCAN_GetRxFifoFillLevel(c->h, FDCAN_RX_FIFO0)) return 0;
    if (HAL_FDCAN_GetRxMessage(c->h, FDCAN_RX_FIFO0, &rx, frame->data) != HAL_OK) return -1;
    if (rx.IdType != FDCAN_EXTENDED_ID || rx.RxFrameType != FDCAN_DATA_FRAME ||
        rx.FDFormat != FDCAN_FD_CAN || rx.DataLength >= 16) return 0;
    frame->id = rx.Identifier;
    frame->len = length_by_dlc[rx.DataLength];
    frame->brs = rx.BitRateSwitch == FDCAN_BRS_ON;
    bench_swd_trace(frame, route_of(c), false, TIM2->CNT);
    return 1;
}

static bool fd_health(void *ctx, uint8_t *tec, uint8_t *rec, bool *bus_off)
{
    Channel *c = ctx;
    FDCAN_HandleTypeDef *h = c->h;
    FDCAN_ErrorCountersTypeDef counters;
    if (h->State != HAL_FDCAN_STATE_BUSY ||
        __HAL_FDCAN_GET_FLAG(h, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST) ||
        HAL_FDCAN_GetErrorCounters(h, &counters) != HAL_OK) return false;
    *tec = (uint8_t)counters.TxErrorCnt;
    *rec = (uint8_t)(counters.RxErrorCnt | (counters.RxErrorPassive << 7));
    *bus_off = (h->Instance->PSR & FDCAN_PSR_BO) != 0;
    /* TXBRP clear alone does not confirm transmission. Retain the watchdog
     * until TXBTO, even after the source has enqueued the last data frame. */
    c->data_pending &= ~(h->Instance->TXBTO & ~h->Instance->TXBRP);
    for (uint32_t flags = c->data_pending; flags && !*bus_off; flags &= flags - 1u) {
        if (TIM2->CNT - c->data_since[__CLZ(__RBIT(flags))] >= 100000u) return false;
    }
    return true;
}

static void fault_node(BenchNode *n, uint8_t error)
{
    if (n->state == B_FAULT) return;
    n->state = B_FAULT;
    n->error = error;
    n->status_pending = true;
}

/* Two buses. An error ends the test on its own bus only, and the controller
 * is restarted so that an unplugged connector never needs a board reset. */
static void dual_health(Channel *c)
{
    BenchNode *n = &c->bridge.node;
    FDCAN_HandleTypeDef *h = c->h;
    uint8_t tec = 0, rec = 0;
    bool bus_off;
    const bool off = (h->Instance->PSR & FDCAN_PSR_BO) != 0;
    const bool lost = __HAL_FDCAN_GET_FLAG(h, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST) != 0;
    const bool busy = n->state == B_READY || n->state == B_RUNNING || c->data_pending;
    const bool ok = fd_health(c, &tec, &rec, &bus_off);
    /* Without a test there is nothing to fail. Only report the bus state. */
    bench_health(n, tec, rec, off && busy);
    c->was_off |= off;
    n->bus_off = c->was_off;
    if (busy && !ok)
        fault_node(n, lost || h->State != HAL_FDCAN_STATE_BUSY ? B_IO : B_TRANSMIT);
    if ((busy && !ok) || off) fd_abort(c);
    if (lost) __HAL_FDCAN_CLEAR_FLAG(h, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST);
    if ((off || h->State != HAL_FDCAN_STATE_BUSY) && TIM2->CNT - c->restarted >= 1000000u) {
        /* The controller rejoins after 129 idle sequences on the bus. */
        c->restarted = TIM2->CNT;
        if (h->State != HAL_FDCAN_STATE_BUSY || HAL_FDCAN_Stop(h) == HAL_OK) {
            h->State = HAL_FDCAN_STATE_READY;
            (void)HAL_FDCAN_Start(h);
        }
    }
}

static void mark_working(Channel *c)
{
    c->was_off = false;
    c->bridge.node.bus_off = 0;
}

static int dual_send(void *ctx, const BenchFrame *frame)
{
    Channel *c = ctx;
    if (frame->id == BENCH_CMD_ID) {
        uart_lane = c;
        if (c->waiting == COMMANDS) return 0;
        uint8_t *slot = c->command[(c->first + c->waiting++) % COMMANDS];
        for (unsigned i = 0; i < BENCH_CMD_LEN; ++i) slot[i] = frame->data[i];
        return BRIDGE_QUEUED;
    }
    if (frame->brs) return fd_send(c, frame);
    if (!c->linked) return 1;
    /* Nobody acknowledges on an open connector. Drop the stale report. */
    if (!c->data_pending && c->h->Instance->TXBRP) fd_abort(c);
    (void)fd_send(c, frame);
    return 1;
}

/* Sends one command at a time and checks on it in each loop. The gateway
 * obeys a command after the bus has confirmed it, as fd_send does. */
static void dual_commands(Channel *c)
{
    FDCAN_HandleTypeDef *h = c->h;
    if (!c->waiting) return;
    BenchFrame frame = {.id = BENCH_CMD_ID, .len = BENCH_CMD_LEN};
    for (unsigned i = 0; i < BENCH_CMD_LEN; ++i) frame.data[i] = c->command[c->first][i];

    bool sent = false, failed = false;
    if (!c->command_mask) {
        uint32_t mask = 0;
        const int queued = fd_queue(c, &frame, &mask);
        if (queued == 1) {
            c->command_mask = mask;
            c->command_since = TIM2->CNT;
        } else if (queued < 0 || c->data_pending == 0) {
            /* A FIFO full of test data drains or fails by its own watchdog. */
            failed = true;
        }
    } else {
        sent = !(h->Instance->TXBRP & c->command_mask) && (h->Instance->TXBTO & c->command_mask);
        failed = !sent && (TIM2->CNT - c->command_since >= 20000u ||
                           h->State != HAL_FDCAN_STATE_BUSY || (h->Instance->PSR & FDCAN_PSR_BO));
        if (failed) (void)HAL_FDCAN_AbortTxRequest(h, c->command_mask);
    }
    if (!sent && !failed) return;
    c->command_mask = 0;
    c->first = (uint8_t)((c->first + 1u) % COMMANDS);
    --c->waiting;
    if (sent) {
        mark_working(c);
        bench_swd_trace(&frame, route_of(c), true, TIM2->CNT);
    }
    bridge_sent(&c->bridge, &frame, sent, TIM2->CNT);
}

static void dual_receive(Channel *c)
{
    for (unsigned i = 0; i < 16u; ++i) {
        BenchFrame frame;
        if (fd_receive(c, &frame) <= 0) break;
        mark_working(c);
        if (gateway) {
            bridge_receive(&c->bridge, &frame, TIM2->CNT);
        } else {
            if (frame.id == BENCH_CMD_ID) c->linked = true;
            bench_receive(&c->bridge.node, &frame, TIM2->CNT);
        }
    }
}

static bool open_port(uint8_t route)
{
    if (route <= 2u) {
        Channel *c = &channels[route - 1u];
        c->h = (route == 1u) ? &hfdcan1 : &hfdcan2;
        c->restarted = TIM2->CNT - 1000000u;
        port.io.ctx = c;
        port.io.send = fd_send;
        port.io.set_rate = fd_rate;
        port.receive = fd_receive;
        port.health = fd_health;
        port.abort_tx = fd_abort;
        /* Retain CubeMX pin and alternate function, increase TX slew rate. */
        if (route == 1u) {
            MODIFY_REG(GPIOD->OSPEEDR, GPIO_OSPEEDR_OSPEED1, GPIO_SPEED_FREQ_HIGH << GPIO_OSPEEDR_OSPEED1_Pos);
        } else {
            MODIFY_REG(GPIOB->OSPEEDR, GPIO_OSPEEDR_OSPEED13, GPIO_SPEED_FREQ_HIGH << GPIO_OSPEEDR_OSPEED13_Pos);
        }
        if (!fd_rate(c, 2)) return false;
    } else if (!bench_board_open_external(route, &port) || !port.io.send ||
               !port.io.set_rate || !port.receive || !port.health || !port.abort_tx) {
        return false;
    }

    if (route == 1u || route == 3u) {
        HAL_GPIO_WritePin(CAN1_STB_GPIO_Port, CAN1_STB_Pin, GPIO_PIN_RESET);
    } else {
        HAL_GPIO_WritePin(CAN2_STB_GPIO_Port, CAN2_STB_Pin, GPIO_PIN_RESET);
    }
    return true;
}

static void standby(void)
{
    HAL_GPIO_WritePin(CAN1_STB_GPIO_Port, CAN1_STB_Pin, GPIO_PIN_SET);
    HAL_GPIO_WritePin(CAN2_STB_GPIO_Port, CAN2_STB_Pin, GPIO_PIN_SET);
}

void bench_board_init(void)
{
    standby();
    bench_board_state = BOARD_UNASSIGNED;
    bench_swd_init();
#if BENCH_USE_INVENTORY
    const uint32_t w0 = HAL_GetUIDw0(), w1 = HAL_GetUIDw1(), w2 = HAL_GetUIDw2();
    for (unsigned i = 0; i < sizeof inventory / sizeof inventory[0]; ++i) {
        const uint32_t *uid = inventory[i].uid;
        if (uid[0] == w0 && uid[1] == w1 && uid[2] == w2) {
            bench_board_config = inventory[i].config;
            break;
        }
    }
#endif
}

static void commission(void)
{
    const BenchBoardConfig cfg = bench_board_config;
    if (cfg.address > BENCH_MAX || cfg.route > 4 || cfg.gateway > 1 ||
        (cfg.gateway && cfg.route > 2)) {
        bench_board_state = BOARD_BAD_CONFIG;
        return;
    }
    if (!setup_clock()) {
        bench_board_state = BOARD_CLOCK_ERROR;
        return;
    }
    /* Flash needs 4 wait states at 200 MHz. Two buses at 500 us need the cache. */
    SCB_EnableICache();
    dual = cfg.route == 0;
    uart_lane = &channels[0];
    if ((cfg.gateway && !bench_uart_open()) ||
        !(dual ? open_port(1) && open_port(2) : open_port(cfg.route))) {
        bench_board_state = BOARD_PORT_ERROR;
        return;
    }

    const uint32_t uid[3] = {HAL_GetUIDw0(), HAL_GetUIDw1(), HAL_GetUIDw2()};
    gateway = cfg.gateway != 0;
    bool ok = true;
    for (uint8_t i = 0; ok && i < (dual ? 2u : 1u); ++i) {
        Channel *c = &channels[i];
        const uint8_t route = dual ? (uint8_t)(i + 1u) : cfg.route;
        const BenchIO io = dual ? (BenchIO){c, dual_send, fd_rate} : port.io;
        ok = gateway ?
            bridge_init(&c->bridge, cfg.address, (const uint8_t *)uid, route, io,
                        serial_sink, c, TIM2->CNT) :
            bench_init(&c->bridge.node, cfg.address, (const uint8_t *)uid, route, io, TIM2->CNT);
        if (ok && dual) c->bridge.lane = (uint8_t)(i + 1u);
    }
    if (!ok) standby();
    bench_board_state = ok ? BOARD_ACTIVE : BOARD_BAD_CONFIG;
}

void bench_board_feed(const char *bytes, uint16_t len)
{
    if (bench_board_state == BOARD_ACTIVE && gateway) {
        bridge_feed(&channels[0].bridge, bytes, len, TIM2->CNT);
        if (dual) bridge_feed(&channels[1].bridge, bytes, len, TIM2->CNT);
    }
}

static void fault(bool bus_off)
{
    standby();
    bench_board_state = bus_off ? BOARD_BUS_OFF : BOARD_PORT_ERROR;
    for (unsigned i = 0; i < (dual ? 2u : 1u); ++i) {
        BenchNode *n = &channels[i].bridge.node;
        port.abort_tx(dual ? &channels[i] : port.io.ctx);
        n->state = B_FAULT;
        n->error = bus_off ? B_BUS_OFF : B_IO;
        if (gateway) {
            BenchFrame status;
            bench_status(n, &status);
            n->io.send(n->io.ctx, &status);
        }
    }
}

/* Runs the protocol after RX and commands. state is from before them. */
static void run_node(Channel *c, uint8_t state)
{
    BenchNode *n = &c->bridge.node;
    void *ctx = dual ? c : port.io.ctx;
    /* Flush old TX on stop/reset before queuing the new status reply. */
    if (state != n->state &&
        (n->state == B_STOPPED || n->state == B_FAULT || n->state == B_IDLE)) port.abort_tx(ctx);

    state = n->state;
    if (gateway) bridge_tick(&c->bridge, TIM2->CNT);
    else bench_tick(n, TIM2->CNT);
    if (state != B_FAULT && n->state == B_FAULT) port.abort_tx(ctx);
}

static void poll_dual(void)
{
    uint8_t state[2];
    for (unsigned i = 0; i < 2u; ++i) {
        dual_health(&channels[i]);
        state[i] = channels[i].bridge.node.state;
    }
    if (gateway && (!bench_board_serial_poll() || bench_uart_failed())) {
        fault(false);
        return;
    }
    for (unsigned i = 0; i < 2u; ++i) {
        dual_receive(&channels[i]);
        dual_commands(&channels[i]);
        run_node(&channels[i], state[i]);
    }
}

static void poll_single(void)
{
    BenchBridge *bridge = &channels[0].bridge;
    uint8_t tec, rec;
    bool bus_off;
    if (!port.health(port.io.ctx, &tec, &rec, &bus_off)) {
        fault(false);
        return;
    }
    bench_health(&bridge->node, tec, rec, bus_off);
    if (bus_off) {
        fault(true);
        return;
    }

    const uint8_t state = bridge->node.state;
    if (gateway && !bench_board_serial_poll()) {
        fault(false);
        return;
    }
    /* Bound the batch even under load to keep the local scheduler moving. */
    for (unsigned i = 0; i < 16; ++i) {
        BenchFrame frame;
        int rx = port.receive(port.io.ctx, &frame);
        if (rx < 0) {
            fault(false);
            return;
        }
        if (rx == 0) break;
        if (gateway) bridge_receive(bridge, &frame, TIM2->CNT);
        else bench_receive(&bridge->node, &frame, TIM2->CNT);
    }

    if (gateway && bench_uart_failed()) {
        fault(false);
        return;
    }
    run_node(&channels[0], state);
}

void bench_board_poll(void)
{
    if (bench_board_state == BOARD_UNASSIGNED && bench_board_config.address) {
        commission();
    }
    /* Also runs after a fault, so that the panel can read the reason. */
    if (bench_swd_service(gateway)) {
        const char end = '\n';
        bench_uart_close();
        bench_board_feed(&end, 1); /* Drop a partial UART line. */
    }
    if (bench_board_state != BOARD_ACTIVE) return;
    if (dual) poll_dual();
    else poll_single();
}
