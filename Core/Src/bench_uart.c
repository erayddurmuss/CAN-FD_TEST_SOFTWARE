/* PC link for the gateway only, STM32H753 UART4 on PC10/PC11 at 115200 8N1.
 * Interrupts move bytes only. Protocol, FDCAN and timers run in foreground. */
#include "bench_board.h"
#include "bench_swd.h"
#include "main.h"

/* Single producer/consumer per queue. Aligned word counters wrap modulo 2^32.
 * RX absorbs a full 64-byte payload upload even during CAN command waits.
 * TX holds one simultaneous 40-card status burst (4160 bytes) plus margin. */
#define RX_CAP 1024u
#define TX_CAP 8192u
#define FAULT_RESERVE 128u
#define UART_BAUD 115200u
#define UART_ERRORS (USART_ISR_PE | USART_ISR_FE | USART_ISR_NE | USART_ISR_ORE)
static volatile uint8_t rx[RX_CAP], tx[TX_CAP];
static volatile uint32_t rx_put, rx_take, tx_put, tx_take;
volatile uint32_t bench_uart_error;
static bool uart_host; /* A valid query was answered over UART4. */

bool bench_uart_open(void)
{
    uint32_t pclk = HAL_RCC_GetPCLK1Freq();
    if (pclk != 100000000u) return false;
    __HAL_RCC_GPIOC_CLK_ENABLE();
    __HAL_RCC_UART4_CONFIG(RCC_UART4CLKSOURCE_D2PCLK1);
    __HAL_RCC_UART4_CLK_ENABLE();
    __HAL_RCC_UART4_FORCE_RESET();
    __HAL_RCC_UART4_RELEASE_RESET();

    GPIO_InitTypeDef pins = {0};
    pins.Pin = GPIO_PIN_10 | GPIO_PIN_11;
    pins.Mode = GPIO_MODE_AF_PP;
    pins.Pull = GPIO_PULLUP;
    pins.Speed = GPIO_SPEED_FREQ_LOW;
    pins.Alternate = GPIO_AF8_UART4;
    HAL_GPIO_Init(GPIOC, &pins);

    UART4->CR1 = 0;
    UART4->CR2 = 0;
    UART4->CR3 = 0;
    UART4->PRESC = 0;
    UART4->BRR = (pclk + UART_BAUD / 2u) / UART_BAUD;
    UART4->ICR = USART_ICR_PECF | USART_ICR_FECF | USART_ICR_NECF | USART_ICR_ORECF;
    UART4->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
    uint32_t start_us = TIM2->CNT, start_ms = HAL_GetTick();
    const uint32_t ack = USART_ISR_TEACK | USART_ISR_REACK;
    while ((UART4->ISR & ack) != ack) {
        if (TIM2->CNT - start_us >= 2000u || HAL_GetTick() - start_ms >= 3u) {
            UART4->CR1 = 0;
            bench_uart_error = UART_INIT_ERROR;
            return false;
        }
    }
    HAL_NVIC_SetPriority(UART4_IRQn, 5, 0);
    NVIC_ClearPendingIRQ(UART4_IRQn);
    UART4->CR3 = USART_CR3_EIE;
    SET_BIT(UART4->CR1, USART_CR1_RXNEIE);
    HAL_NVIC_EnableIRQ(UART4_IRQn);
    return true;
}

bool bench_uart_failed(void)
{
    return bench_uart_error && uart_host;
}

/* The PC took over through the ST-LINK. Leave PC10/PC11 in their reset state
 * (analog), so that nothing on the shared SPI3 nets can disturb the test. */
void bench_uart_close(void)
{
    HAL_NVIC_DisableIRQ(UART4_IRQn);
    UART4->CR1 = 0;
    UART4->CR3 = 0;
    HAL_GPIO_DeInit(GPIOC, GPIO_PIN_10 | GPIO_PIN_11);
    rx_take = rx_put;
    tx_take = tx_put;
    bench_uart_error = 0;
    uart_host = false;
}

void UART4_IRQHandler(void)
{
    uint32_t flags = UART4->ISR;
    if (flags & UART_ERRORS) {
        UART4->ICR = flags & UART_ERRORS;
        if (!bench_uart_error) bench_uart_error = flags & UART_ERRORS;
    }
    if (flags & USART_ISR_RXNE_RXFNE) {
        uint8_t byte = (uint8_t)UART4->RDR;
        if (!bench_uart_error) {
            uint32_t pos = rx_put;
            if (pos - rx_take >= RX_CAP) {
                bench_uart_error = UART_RX_FULL;
            } else {
                rx[pos & (RX_CAP - 1u)] = byte;
                rx_put = pos + 1u;
            }
        }
    }
    if (bench_uart_error) {
        /* A broken RX stream must never form a partial/recombined command. */
        CLEAR_BIT(UART4->CR1, USART_CR1_RXNEIE);
        CLEAR_BIT(UART4->CR3, USART_CR3_EIE);
    }
    if ((flags & USART_ISR_TXE_TXFNF) && (UART4->CR1 & USART_CR1_TXEIE)) {
        uint32_t pos = tx_take;
        if (pos != tx_put) {
            UART4->TDR = tx[pos & (TX_CAP - 1u)];
            tx_take = pos + 1u;
        }
        if (tx_take == tx_put) CLEAR_BIT(UART4->CR1, USART_CR1_TXEIE);
    }
}

void bench_board_serial_write(const char *bytes, uint16_t len)
{
    if (bench_swd_active()) {
        bench_swd_write(bytes, len);
        return;
    }
    if (bytes[0] == 'G') uart_host = true;
    uint32_t pos = tx_put;
    /* Never enqueue a truncated reply. Preserve space for the final fault. */
    uint32_t limit = (bench_board_state == BOARD_ACTIVE) ? TX_CAP - FAULT_RESERVE : TX_CAP;
    if (pos - tx_take + len > limit) {
        if (!bench_uart_error) bench_uart_error = UART_TX_FULL;
        return;
    }
    for (unsigned i = 0; i < len; ++i) {
        tx[(pos + i) & (TX_CAP - 1u)] = (uint8_t)bytes[i];
    }
    tx_put = pos + len;
    SET_BIT(UART4->CR1, USART_CR1_TXEIE);
}

bool bench_board_serial_poll(void)
{
    if (bench_swd_active()) {
        char line[64];
        unsigned count = bench_swd_read(line, sizeof line);
        if (count) bench_board_feed(line, (uint16_t)count);
        return true;
    }
    if (bench_uart_error && !uart_host) {
        /* Nobody uses this port yet. Discard the noise and keep listening. */
        const char end = '\n';
        rx_take = rx_put;
        bench_uart_error = 0;
        bench_board_feed(&end, 1);
        SET_BIT(UART4->CR3, USART_CR3_EIE);
        SET_BIT(UART4->CR1, USART_CR1_RXNEIE);
    }
    /* At most one command dispatch per poll. A management frame can wait
     * up to 20 ms for a hardware ACK while IRQs keep buffering UART bytes. */
    for (unsigned i = 0; i < 64 && rx_take != rx_put && !bench_uart_error; ++i) {
        uint32_t pos = rx_take;
        char byte = (char)rx[pos & (RX_CAP - 1u)];
        rx_take = pos + 1u;
        bench_board_feed(&byte, 1);
        if (byte == '\n') break;
    }
    return !bench_uart_failed();
}
