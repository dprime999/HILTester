/**
 * Copyright (c) 2020 Raspberry Pi (Trading) Ltd.
 * SPDX-License-Identifier: BSD-3-Clause
 */
#include <stdio.h>
#include "pico/stdlib.h"
#include "hardware/uart.h"

#define UART_ID uart0
#define BAUD_RATE 115200
#define UART_TX_PIN 0
#define UART_RX_PIN 1
#define LOOP_HEADER 0x02
#define DEMO_HEADER 0x01
#define MODEL_PERIOD_MS 333

int main(void) {
    stdio_init_all();
    uart_init(UART_ID, BAUD_RATE);
    gpio_set_function(UART_TX_PIN, GPIO_FUNC_UART);
    gpio_set_function(UART_RX_PIN, GPIO_FUNC_UART);
    uart_set_format(UART_ID, 8, 1, UART_PARITY_NONE);
    uart_set_hw_flow(UART_ID, false, false);

    uint8_t buf[2];
    unsigned idx = 0;
    int temperature = 0;
    int direction = 0;
    int rise_step = 1;
    absolute_time_t next_update = get_absolute_time();

    while (true) {
        int c = getchar_timeout_us(1000);
        if (c >= 0) {
            buf[idx++] = (uint8_t)c;
            if (idx == sizeof(buf)) {
                idx = 0;
                if (buf[0] == LOOP_HEADER) {
                    uart_write_blocking(UART_ID, buf, sizeof(buf));
                } else if (buf[0] == DEMO_HEADER) {
                    if (buf[1] == 0 || buf[1] == 1 || buf[1] == 4) {
                        // Explicit commands: rise, drop, or fast rise.
                        rise_step = (buf[1] == 4) ? 32 : 1;
                        direction = (buf[1] == 1) ? -1 : 1;
                        next_update = get_absolute_time();
                    } else if (buf[1] == 2) {
                        direction = 0;
                    } else if (buf[1] == 3) {
                        // Reset the model and publish a known OFF temperature.
                        direction = 0;
                        rise_step = 1;
                        temperature = 0;
                        uint8_t packet[2] = {DEMO_HEADER, 0};
                        uart_write_blocking(UART_ID, packet, sizeof(packet));
                    }
                }
            }
        }

        // Optional plant model; loop packets never wait for this timer.
        if (direction != 0 && time_reached(next_update)) {
            int next = temperature + (direction > 0 ? rise_step : -1);
            if (next > 255) next = 255;
            if (next < 0) next = 0;
            if (next != temperature) {
                temperature = next;
                uint8_t packet[2] = {DEMO_HEADER, (uint8_t)temperature};
                uart_write_blocking(UART_ID, packet, sizeof(packet));
                next_update = make_timeout_time_ms(MODEL_PERIOD_MS);
            } else {
                direction = 0;
            }
        }
    }
}
