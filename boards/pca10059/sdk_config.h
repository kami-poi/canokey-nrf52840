/*
* canokey-nrf52840 sdk_config.c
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
#ifndef CANOKEY_SDK_CONFIG_H
#define CANOKEY_SDK_CONFIG_H

#define NRFX_USBD_ENABLED 1
#define NRFX_USBD_CONFIG_IRQ_PRIORITY 4
#define NRFX_USBD_CONFIG_LOG_ENABLED 0
#define NRFX_USBD_CONFIG_DMASCHEDULER_ISO_BOOST 0
#define NRF_LOG_ENABLED 0

#define NRF_CRYPTO_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_INTERRUPTS_ENABLED 0
#define NRF_CRYPTO_BACKEND_CC310_BL_HASH_SHA256_ENABLED 0
#define NRF_CRYPTO_BACKEND_CC310_RNG_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_HASH_SHA256_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_AES_ECB_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_AES_CBC_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_ECC_SECP256R1_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_ECC_SECP256K1_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_ECC_SECP384R1_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_ECC_SECP521R1_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_ECC_CURVE25519_ENABLED 1
#define NRF_CRYPTO_BACKEND_CC310_ECC_ED25519_ENABLED 1
#define NRF_CRYPTO_CURVE25519_BIG_ENDIAN_ENABLED 1
#define NRF_CRYPTO_RNG_AUTO_INIT_ENABLED 1
#define NRF_CRYPTO_RNG_STATIC_MEMORY_BUFFERS_ENABLED 1

#endif
