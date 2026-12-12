/*
 * canokey-nrf52840 cryptocell.c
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
#include "cryptocell.h"
#include "platform.h"

#include <device.h>
#include <nrf_crypto_init.h>

int platform_crypto_init(void)
{
    return nrf_crypto_init() == NRF_SUCCESS ? 0 : -1;
}

[[noreturn]] void cc310_fatal(void)
{
    /* CanoKey's void crypto APIs cannot return a hardware error. */
    // Blink led to inform error.
    start_blinking_interval(0, 1000);
    for (;;)
    {
        device_update_led();
    }
}
