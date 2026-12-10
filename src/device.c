/*
 * canokey-nrf52840 device.c
 * Copyright (C)  2026  kami-poi
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU Lesser General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU Lesser General Public License
 * along with this program.  If not, see <https://www.gnu.org/licenses/>.
 */

/* SPDX-License-Identifier: LGPL-3.0-or-later */
#include "board.h"
#include "platform.h"

#include <app_util.h>
#include <device.h>
#include <nrf_delay.h>
#include <nrf.h>
#include <nrfx_atomic.h>
#include <picotls.h>
#include <psa/crypto.h>
#include <rand.h>

enum { BUTTON_DEBOUNCE_MS = 20, BUTTON_HOLD_MS = 500 };

static volatile uint32_t milliseconds;
static void (*timeout_callback)(void);
static uint32_t timeout_deadline;

extern char __tls_start[];

static void update_button(uint32_t); // Declare for SysTick_Handler()

void platform_device_init(void)
{
    _set_tls(__tls_start);
    SCB->VTOR = (uint32_t)&__isr_vector;
    __DSB();
    __ISB();
    board_gpio_init();
    SystemCoreClockUpdate();
    SysTick_Config(SystemCoreClock / 1000u);
}

void SysTick_Handler(void)
{
    const uint32_t now = ++milliseconds;
    update_button(now);
    device_update_led();

    __disable_irq();
    void (*callback)(void) = timeout_callback;
    if (callback && (int32_t)(now - timeout_deadline) >= 0)
    {
        timeout_callback = nullptr;
    }
    else
    {
        callback = nullptr;
    }
    __enable_irq();
    if (callback) callback();
}

uint32_t device_get_tick(void)
{
    return milliseconds;
}

void device_delay(int ms)
{
    nrf_delay_ms(ms);
}

int device_atomic_compare_and_swap(volatile uint32_t* var, uint32_t expect, uint32_t update)
{
    return nrfx_atomic_u32_cmp_exch(var, &expect, update);
}

int device_spinlock_lock(volatile uint32_t* lock, uint32_t blocking)
{
    do
    {
        if (device_atomic_compare_and_swap(lock, 0, 1) == 0) return 0;
    }
    while (blocking);
    return -1;
}

void device_spinlock_unlock(volatile uint32_t* lock)
{
    nrfx_atomic_u32_store(lock, 0);
}

void device_set_timeout(void (*callback)(void), uint16_t timeout)
{
    __disable_irq();
    timeout_deadline = milliseconds + timeout;
    timeout_callback = timeout ? callback : nullptr;
    __enable_irq();
}

static void update_button(const uint32_t now)
{
    static bool previous, pressed, held;
    static uint32_t changed_at, pressed_at, touch_at;
    const bool sample = board_button_pressed();

    if (sample != previous)
    {
        previous = sample;
        changed_at = now;
    }
    if (sample != pressed && now - changed_at >= BUTTON_DEBOUNCE_MS)
    {
        pressed = sample;
        if (pressed)
        {
            pressed_at = now;
            held = false;
        }
        else if (!held)
        {
            touch_at = now;
            set_touch_result(TOUCH_SHORT);
        }
    }
    if (pressed && !held && now - pressed_at >= BUTTON_HOLD_MS)
    {
        held = true;
        touch_at = now;
        set_touch_result(TOUCH_LONG);
    }
    if (now - touch_at >= TOUCH_EXPIRE_TIME && get_touch_result() != TOUCH_NO) set_touch_result(TOUCH_NO);
}

// TODO: 将加密实现迁移到 nRF 硬件平台
void random_buffer(uint8_t* buf, size_t len)
{
    if (len == 0) return;
    NRF_RNG->CONFIG = RNG_CONFIG_DERCEN_Enabled << RNG_CONFIG_DERCEN_Pos;
    NRF_RNG->EVENTS_VALRDY = 0;
    NRF_RNG->TASKS_START = 1;
    while (len--)
    {
        while (NRF_RNG->EVENTS_VALRDY == 0)
        {
        }
        *buf++ = (uint8_t)NRF_RNG->VALUE;
        NRF_RNG->EVENTS_VALRDY = 0;
    }
    NRF_RNG->TASKS_STOP = 1;
}

uint32_t random32(void)
{
    uint32_t value;
    random_buffer((uint8_t*)&value, sizeof(value));
    return value;
}

psa_status_t mbedtls_psa_external_get_random(mbedtls_psa_external_random_context_t* context,
                                             uint8_t* output, size_t size, size_t* output_length)
{
    (void)context;
    random_buffer(output, size);
    *output_length = size;
    return PSA_SUCCESS;
}
