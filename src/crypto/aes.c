/*
 * canokey-nrf52840 aes.c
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
#include <aes.h>
#include <drivers/nrfx_common.h>
#include <memzero.h>
#include <nrf_crypto_aes.h>
#include <string.h>

int __real_aes_crypt(aes_mode_t mode, aes_operation_t operation, aes_key_size_t key_size, const uint8_t* key,
                     const uint8_t iv[AES_BLOCK_SIZE], const uint8_t* in, uint8_t* out, size_t len);

static int aes128_crypt(aes_mode_t mode, aes_operation_t operation, const uint8_t* key,
                        const uint8_t* iv, const uint8_t* in, uint8_t* out, size_t len)
{
    if ((mode != AES_MODE_ECB && mode != AES_MODE_CBC) || (operation != AES_OP_ENCRYPT && operation != AES_OP_DECRYPT)
        || len % AES_BLOCK_SIZE != 0)
        return -1;
    if (len == 0)
        return 0;
    if (!key || !in || !out || (mode == AES_MODE_CBC && !iv))
        return -1;

    nrf_crypto_aes_context_t ctx = {0};
    alignas(4) uint8_t iv_copy[AES_BLOCK_SIZE];
    alignas(4) uint8_t key_copy[AES_BLOCK_SIZE];
    alignas(4) uint8_t block[AES_BLOCK_SIZE];
    memcpy(key_copy, key, sizeof(key_copy));

    const nrf_crypto_operation_t direction = operation == AES_OP_ENCRYPT ? NRF_CRYPTO_ENCRYPT : NRF_CRYPTO_DECRYPT;
    const nrf_crypto_aes_info_t* cipher = mode == AES_MODE_CBC
                                              ? &g_nrf_crypto_aes_cbc_128_info
                                              : &g_nrf_crypto_aes_ecb_128_info;
    ret_code_t status = nrf_crypto_aes_init(&ctx, cipher, direction);

    const bool initialized = status == NRF_SUCCESS;
    if (initialized)
        status = nrf_crypto_aes_key_set(&ctx, key_copy);

    if (status == NRF_SUCCESS && mode == AES_MODE_CBC)
    {
        memcpy(iv_copy, iv, sizeof(iv_copy));
        status = nrf_crypto_aes_iv_set(&ctx, iv_copy);
    }

    // Stage flash inputs and in-place operations as the vendor DMA expects
    // separate, RAM-backed input and output buffers.
    const bool stage = in == out || !nrfx_is_in_ram(in);
    while (status == NRF_SUCCESS && len != 0)
    {
        const size_t count = stage ? sizeof(block) : len;
        const uint8_t* source = in;
        if (stage)
        {
            memcpy(block, in, count);
            source = block;
        }
        status = nrf_crypto_aes_update(&ctx, (uint8_t*)source, count, out);
        in += count;
        out += count;
        len -= count;
    }

    if (initialized)
    {
        const ret_code_t cleanup_status = nrf_crypto_aes_uninit(&ctx);
        if (status == NRF_SUCCESS) status = cleanup_status;
    }

    memzero(&ctx, sizeof(ctx));
    memzero(key_copy, sizeof(key_copy));
    memzero(iv_copy, sizeof(iv_copy));
    memzero(block, sizeof(block));
    return status == NRF_SUCCESS ? 0 : -1;
}

int __wrap_aes_crypt(aes_mode_t mode, aes_operation_t operation, aes_key_size_t key_size, const uint8_t* key,
                     const uint8_t iv[AES_BLOCK_SIZE], const uint8_t* in, uint8_t* out, size_t len)
{
    if (key_size != AES_KEY_128)
        return __real_aes_crypt(mode, operation, key_size, key, iv, in, out, len);
    return aes128_crypt(mode, operation, key, iv, in, out, len);
}

int aes128_enc(const uint8_t* in, uint8_t* out, const uint8_t* key)
{
    return aes128_crypt(AES_MODE_ECB, AES_OP_ENCRYPT, key, nullptr, in, out, AES_BLOCK_SIZE);
}

int aes128_dec(const uint8_t* in, uint8_t* out, const uint8_t* key)
{
    return aes128_crypt(AES_MODE_ECB, AES_OP_DECRYPT, key, nullptr, in, out, AES_BLOCK_SIZE);
}
