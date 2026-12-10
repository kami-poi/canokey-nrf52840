/*
 * canokey-nrf52840 gpio.c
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

#include <device.h>
#include <pca10059.h>

void board_gpio_init(void)
{
    led_off();
    nrf_gpio_cfg_output(LED_1);
    nrf_gpio_cfg_input(BUTTON_1, BUTTON_PULL);
}

bool board_button_pressed(void)
{
    return nrf_gpio_pin_read(BUTTON_1) == BUTTONS_ACTIVE_STATE;
}

void led_on(void)
{
    nrf_gpio_pin_write(LED_1, LEDS_ACTIVE_STATE);
}

void led_off(void)
{
    nrf_gpio_pin_write(LED_1, !LEDS_ACTIVE_STATE);
}
