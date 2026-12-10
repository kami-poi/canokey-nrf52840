/*
 * canokey-nrf52840 admin.c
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
#include <admin.h>
#include <nrf.h>
#include <string.h>

static int write_string_data(const CAPDU* capdu, RAPDU* rapdu, const void* data, size_t size)
{
    const size_t length = MIN(size, MIN(LE, APDU_BUFFER_SIZE));
    if (length != 0) memcpy(RDATA, data, length);
    LL = (uint16_t)length;
    return 0;
}

int admin_vendor_version(const CAPDU* capdu, RAPDU* rapdu)
{
    return write_string_data(capdu, rapdu, CANOKEY_ADMIN_FIRMWARE_VERSION, sizeof(CANOKEY_ADMIN_FIRMWARE_VERSION) - 1);
}

int admin_vendor_hw_variant(const CAPDU* capdu, RAPDU* rapdu)
{
    return write_string_data(capdu, rapdu, CANOKEY_ADMIN_HW_VARIANT, sizeof(CANOKEY_ADMIN_HW_VARIANT) - 1);
}

int admin_vendor_hw_sn(const CAPDU* capdu, RAPDU* rapdu)
{
    // Match the reference nRF52 port: low word first, both words little-endian.
    const uint32_t device_id[] = {htole32(NRF_FICR->DEVICEID[0]), htole32(NRF_FICR->DEVICEID[1])};
    return write_string_data(capdu, rapdu, device_id, sizeof(device_id));
}

int admin_vendor_specific(const CAPDU* capdu, RAPDU* rapdu)
{
    UNUSED(capdu);
    EXCEPT(SW_INS_NOT_SUPPORTED);
}

int admin_vendor_nfc_enable(const CAPDU* capdu, RAPDU* rapdu, bool pin_validated)
{
    if (LC != 0)
        EXCEPT(SW_WRONG_LENGTH);
    if (P1 > 1 || P2 > 1)
        EXCEPT(SW_WRONG_P1P2);

    if (P1 == 0)
    {
        if (P2 != 0)
            EXCEPT(SW_WRONG_P1P2);
        RDATA[0] = 0;
        LL = 1;
        return 0;
    }

    if (!pin_validated)
        EXCEPT(SW_SECURITY_STATUS_NOT_SATISFIED);

    // Trying to enable NFC
    if (P2 == 1)
#if ENABLE_NFC
#error Enable NFC not yet implemented.
    EXCEPT(SW_INS_NOT_SUPPORTED);
#else
        EXCEPT(SW_INS_NOT_SUPPORTED);
#endif
    return 0;
}
