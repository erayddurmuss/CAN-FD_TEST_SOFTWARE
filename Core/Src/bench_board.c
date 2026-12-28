/* STM32H753VIT6 board port. The generated peripherals are stopped until
 * commissioning. Only the selected physical route can be active. */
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
static BenchBridge bridge;
static BenchPort port;
static bool gateway;
/* At most one native port can be open. Track pending data, including the
 * last queued frame which may still be pending after the node reaches DONE. */
static uint32_t data_pending, data_since[8];

/* Route 0: both connectors are open and one is active at a time. Moving the
 * cable must never need a reset, so port errors only end the current test. */
static bool dual;
static bool linked;      /* Peers stay silent until the gateway is heard. */
static uint8_t active;   /* 1 or 2 */
static uint8_t port_rate[2];
static uint32_t restarted[2];

__weak bool bench_board_open_external(uint8_t route, BenchPort *p)
{
    (void)route;
    (void)p;
    return false;
}

static void serial_sink(void *ctx, const char *bytes, uint16_t len)
{
    (void)ctx;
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

static void fd_abort(void *ctx)
{
    FDCAN_HandleTypeDef *h = ctx;
    (void)HAL_FDCAN_AbortTxRequest(h, h->Instance->TXBRP | data_pending);
    data_pending = 0;
}

static bool fd_rate(void *ctx, uint8_t rate)
{
    FDCAN_HandleTypeDef *h = ctx;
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
        fd_abort(h);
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

static int fd_send(void *ctx, const BenchFrame *frame)
{
    FDCAN_HandleTypeDef *h = ctx;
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

    uint32_t mask = HAL_FDCAN_GetLatestTxFifoQRequestBuffer(h);
    if (!mask || mask > 0x80u) return -1; /* Eight TX FIFO entries. */
    data_pending &= ~mask;
    if (frame->brs) {
        data_since[__CLZ(__RBIT(mask))] = TIM2->CNT;
        data_pending |= mask;
    }
    if (frame->id == BENCH_CMD_ID) {
        /* Gateway commands only. A PREPARE can reinitialize this controller.
         * Never lose the triggering frame by switching as soon as it queues. */
        uint32_t start_us = TIM2->CNT, start_ms = HAL_GetTick();
        while ((h->Instance->TXBRP & mask) || !(h->Instance->TXBTO & mask)) {
            if (TIM2->CNT - start_us >= 20000u || HAL_GetTick() - start_ms >= 21u ||
                (h->Instance->PSR & FDCAN_PSR_BO)) {
                (void)HAL_FDCAN_AbortTxRequest(h, mask);
                return -1;
            }
        }
    }
    bench_swd_trace(frame, true, TIM2->CNT);
    return 1;
}

static int fd_receive(void *ctx, BenchFrame *frame)
{
    FDCAN_HandleTypeDef *h = ctx;
    FDCAN_RxHeaderTypeDef rx;
    if (!HAL_FDCAN_GetRxFifoFillLevel(h, FDCAN_RX_FIFO0)) return 0;
    if (HAL_FDCAN_GetRxMessage(h, FDCAN_RX_FIFO0, &rx, frame->data) != HAL_OK) return -1;
    if (rx.IdType != FDCAN_EXTENDED_ID || rx.RxFrameType != FDCAN_DATA_FRAME ||
        rx.FDFormat != FDCAN_FD_CAN || rx.DataLength >= 16) return 0;
    frame->id = rx.Identifier;
    frame->len = length_by_dlc[rx.DataLength];
    frame->brs = rx.BitRateSwitch == FDCAN_BRS_ON;
    bench_swd_trace(frame, false, TIM2->CNT);
    return 1;
}

static bool fd_health(void *ctx, uint8_t *tec, uint8_t *rec, bool *bus_off)
{
    FDCAN_HandleTypeDef *h = ctx;
    FDCAN_ErrorCountersTypeDef counters;
    if (h->State != HAL_FDCAN_STATE_BUSY ||
        __HAL_FDCAN_GET_FLAG(h, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST) ||
        HAL_FDCAN_GetErrorCounters(h, &counters) != HAL_OK) return false;
    *tec = (uint8_t)counters.TxErrorCnt;
    *rec = (uint8_t)(counters.RxErrorCnt | (counters.RxErrorPassive << 7));
    *bus_off = (h->Instance->PSR & FDCAN_PSR_BO) != 0;
    /* TXBRP clear alone does not confirm transmission. Retain the watchdog
     * until TXBTO, even after the source has enqueued the last data frame. */
    data_pending &= ~(h->Instance->TXBTO & ~h->Instance->TXBRP);
    for (uint32_t flags = data_pending; flags && !*bus_off; flags &= flags - 1u) {
        if (TIM2->CNT - data_since[__CLZ(__RBIT(flags))] >= 100000u) return false;
    }
    return true;
}

static FDCAN_HandleTypeDef *channel(uint8_t route)
{
    return route == 1u ? &hfdcan1 : &hfdcan2;
}

static bool testing(void)
{
    return bridge.node.state == B_READY || bridge.node.state == B_RUNNING;
}

/* Leave the results of the other connector behind, as a RESET command does. */
static void activate(uint8_t route)
{
    BenchFrame reset = {.id = BENCH_CMD_ID, .len = BENCH_CMD_LEN};
    port.abort_tx(port.io.ctx);
    active = route;
    port.io.ctx = channel(route);
    bridge.node.route = route;
    bridge.node.rate = port_rate[route - 1u];
    bridge.node.bus_off = 0;
    reset.data[0] = B_RESET;
    reset.data[7] = 1;
    bench_receive(&bridge.node, &reset, TIM2->CNT);
}

static bool is_scan(const BenchFrame *f)
{
    return f->id == BENCH_CMD_ID && f->len == BENCH_CMD_LEN && !f->brs &&
           f->data[0] == B_SCAN && f->data[7] == 1u;
}

static int dual_send(void *ctx, const BenchFrame *frame)
{
    (void)ctx;
    /* The panel names the connector in the route byte of SCAN. */
    if (gateway && is_scan(frame) && !testing() && frame->data[6] != active &&
        (frame->data[6] == 1u || frame->data[6] == 2u)) activate(frame->data[6]);
    FDCAN_HandleTypeDef *h = channel(active);
    if (frame->brs || frame->id == BENCH_CMD_ID) return fd_send(h, frame);
    if (!linked) return 1;
    /* Nobody acknowledges on an open connector. Drop the stale report. */
    if (!data_pending && h->Instance->TXBRP) fd_abort(h);
    (void)fd_send(h, frame);
    return 1;
}

static bool dual_rate(void *ctx, uint8_t rate)
{
    (void)ctx;
    if (!fd_rate(channel(active), rate)) return false;
    port_rate[active - 1u] = rate;
    return true;
}

static void dual_health(void)
{
    const uint32_t now = TIM2->CNT;
    for (uint8_t route = 1; route <= 2u; ++route) {
        FDCAN_HandleTypeDef *h = channel(route);
        const bool off = (h->Instance->PSR & FDCAN_PSR_BO) != 0;
        const bool lost = __HAL_FDCAN_GET_FLAG(h, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST) != 0;
        if (route == active) {
            uint8_t tec = 0, rec = 0;
            bool bus_off;
            const bool waiting = data_pending != 0;
            const bool ok = fd_health(h, &tec, &rec, &bus_off);
            const bool busy = testing() || waiting;
            bench_health(&bridge.node, tec, rec, off && (busy || bridge.node.error == B_BUS_OFF));
            if (busy && !ok && bridge.node.state != B_FAULT) {
                bridge.node.state = B_FAULT;
                bridge.node.error = lost || h->State != HAL_FDCAN_STATE_BUSY ? B_IO : B_TRANSMIT;
                bridge.node.status_pending = true;
            }
            if ((busy && !ok) || off) fd_abort(h);
        }
        if (lost) __HAL_FDCAN_CLEAR_FLAG(h, FDCAN_FLAG_RX_FIFO0_MESSAGE_LOST);
        if ((off || h->State != HAL_FDCAN_STATE_BUSY) && now - restarted[route - 1u] >= 1000000u) {
            /* The controller rejoins after 129 idle sequences on the bus. */
            restarted[route - 1u] = now;
            if (h->State != HAL_FDCAN_STATE_BUSY || HAL_FDCAN_Stop(h) == HAL_OK) {
                h->State = HAL_FDCAN_STATE_READY;
                (void)HAL_FDCAN_Start(h);
            }
        }
    }
}

static void dual_receive(void)
{
    for (uint8_t route = 1; route <= 2u; ++route) {
        for (unsigned i = 0; i < 16u; ++i) {
            BenchFrame frame;
            if (fd_receive(channel(route), &frame) <= 0) break;
            if (gateway) {
                if (route == active) bridge_receive(&bridge, &frame, TIM2->CNT);
                continue;
            }
            if (route != active) {
                /* The gateway scans the connector the cable was moved to. */
                if (!is_scan(&frame) || testing()) continue;
                activate(route);
            }
            if (frame.id == BENCH_CMD_ID) linked = true;
            bench_receive(&bridge.node, &frame, TIM2->CNT);
        }
    }
}

static bool open_dual(void)
{
    active = 1;
    port_rate[0] = port_rate[1] = 2;
    restarted[0] = restarted[1] = TIM2->CNT - 1000000u;
    port.io.ctx = &hfdcan1;
    port.io.send = fd_send;
    port.io.set_rate = fd_rate;
    port.abort_tx = fd_abort;
    MODIFY_REG(GPIOD->OSPEEDR, GPIO_OSPEEDR_OSPEED1, GPIO_SPEED_FREQ_HIGH << GPIO_OSPEEDR_OSPEED1_Pos);
    MODIFY_REG(GPIOB->OSPEEDR, GPIO_OSPEEDR_OSPEED13, GPIO_SPEED_FREQ_HIGH << GPIO_OSPEEDR_OSPEED13_Pos);
    if (!fd_rate(&hfdcan1, 2) || !fd_rate(&hfdcan2, 2)) return false;
    HAL_GPIO_WritePin(CAN1_STB_GPIO_Port, CAN1_STB_Pin, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(CAN2_STB_GPIO_Port, CAN2_STB_Pin, GPIO_PIN_RESET);
    return true;
}

static bool open_port(uint8_t route)
{
    if (dual) return open_dual();
    if (route <= 2u) {
        FDCAN_HandleTypeDef *h = (route == 1u) ? &hfdcan1 : &hfdcan2;
        port.io.ctx = h;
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
        if (!fd_rate(h, 2)) return false;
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
    dual = cfg.route == 0;
    if ((cfg.gateway && !bench_uart_open()) || !open_port(cfg.route)) {
        bench_board_state = BOARD_PORT_ERROR;
        return;
    }

    const uint32_t uid[3] = {HAL_GetUIDw0(), HAL_GetUIDw1(), HAL_GetUIDw2()};
    gateway = cfg.gateway != 0;
    const uint8_t route = dual ? active : cfg.route;
    const BenchIO io = dual ? (BenchIO){NULL, dual_send, dual_rate} : port.io;
    bool ok = gateway ?
        bridge_init(&bridge, cfg.address, (const uint8_t *)uid, route, io,
                    serial_sink, NULL, TIM2->CNT) :
        bench_init(&bridge.node, cfg.address, (const uint8_t *)uid, route, io, TIM2->CNT);
    if (!ok) standby();
    bench_board_state = ok ? BOARD_ACTIVE : BOARD_BAD_CONFIG;
}

void bench_board_feed(const char *bytes, uint16_t len)
{
    if (bench_board_state == BOARD_ACTIVE && gateway) {
        bridge_feed(&bridge, bytes, len, TIM2->CNT);
    }
}

static void fault(bool bus_off)
{
    port.abort_tx(port.io.ctx);
    standby();
    bench_board_state = bus_off ? BOARD_BUS_OFF : BOARD_PORT_ERROR;
    bridge.node.state = B_FAULT;
    bridge.node.error = bus_off ? B_BUS_OFF : B_IO;
    if (gateway) {
        BenchFrame status;
        bench_status(&bridge.node, &status);
        bridge.node.io.send(bridge.node.io.ctx, &status);
    }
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

    if (dual) {
        dual_health();
    } else {
        uint8_t tec, rec;
        bool bus_off;
        if (!port.health(port.io.ctx, &tec, &rec, &bus_off)) {
            fault(false);
            return;
        }
        bench_health(&bridge.node, tec, rec, bus_off);
        if (bus_off) {
            fault(true);
            return;
        }
    }

    uint8_t state = bridge.node.state;
    if (gateway && !bench_board_serial_poll()) {
        fault(false);
        return;
    }
    /* Bound the batch even under load to keep the local scheduler moving. */
    if (dual) dual_receive();
    else for (unsigned i = 0; i < 16; ++i) {
        BenchFrame frame;
        int rx = port.receive(port.io.ctx, &frame);
        if (rx < 0) {
            fault(false);
            return;
        }
        if (rx == 0) break;
        if (gateway) bridge_receive(&bridge, &frame, TIM2->CNT);
        else bench_receive(&bridge.node, &frame, TIM2->CNT);
    }

    if (gateway && bench_uart_failed()) {
        fault(false);
        return;
    }

    /* Flush old TX on stop/reset before queuing the new status reply. */
    if (state != bridge.node.state &&
        (bridge.node.state == B_STOPPED || bridge.node.state == B_FAULT ||
         bridge.node.state == B_IDLE)) {
        port.abort_tx(port.io.ctx);
    }

    state = bridge.node.state;
    if (gateway) bridge_tick(&bridge, TIM2->CNT);
    else bench_tick(&bridge.node, TIM2->CNT);
    if (state != B_FAULT && bridge.node.state == B_FAULT) {
        port.abort_tx(port.io.ctx);
    }
}
