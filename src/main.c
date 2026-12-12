/*
 * canokey-nrf52840 main.c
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
#include "platform.h"

#include <apdu.h>
#include <applets.h>
#include <device.h>
#include <usb_device.h>

int main(void)
{
    platform_device_init();
    if (
        platform_crypto_init() < 0 ||
        platform_storage_init() < 0 ||
        applets_install() < 0
    )
    {
        // Blink led to inform error.
        start_blinking_interval(0, 500);
        for (;;)
        {
            device_update_led();
        }
    }

    init_apdu_buffer();
    device_init();
    usb_device_init();

    for (;;)
    {
        platform_usb_poll();
        device_loop();
    }
}
