/*
 * canokey-nrf52840 sha.h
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
#ifndef CANOKEY_NRF52840_SHA_API_H
#define CANOKEY_NRF52840_SHA_API_H

#include_next <sha.h>

#ifndef CANOKEY_USE_PSA_SHA_API
#include <crys_hash.h>
#include <nrf_crypto_hash.h>

// Applets may abandon a hash by wiping their scratch, so the state is inline.
typedef struct
{
    union
    {
        CRYS_HASHUserContext_t sha1;
        nrf_crypto_hash_context_t sha256;
    } backend;

    alignas(4) uint8_t tail[SHA256_BLOCK_LENGTH];
    size_t tail_len;
} canokey_nrf_hash_ctx_t;

#define sha1_ctx_t canokey_nrf_hash_ctx_t
#define sha1_init canokey_nrf_sha1_init
#define sha1_update canokey_nrf_sha1_update
#define sha1_final canokey_nrf_sha1_final
#define sha1_raw canokey_nrf_sha1_raw
#define sha256_ctx_t canokey_nrf_hash_ctx_t
#define sha256_init canokey_nrf_sha256_init
#define sha256_update canokey_nrf_sha256_update
#define sha256_final canokey_nrf_sha256_final
#define sha256_raw canokey_nrf_sha256_raw

void sha1_init(sha1_ctx_t* ctx);
void sha1_update(sha1_ctx_t* ctx, const uint8_t* data, size_t len);
void sha1_final(sha1_ctx_t* ctx, uint8_t digest[SHA1_DIGEST_LENGTH]);
void sha1_raw(const uint8_t* data, size_t len, uint8_t digest[SHA1_DIGEST_LENGTH]);
void sha256_init(sha256_ctx_t* ctx);
void sha256_update(sha256_ctx_t* ctx, const uint8_t* data, size_t len);
void sha256_final(sha256_ctx_t* ctx, uint8_t digest[SHA256_DIGEST_LENGTH]);
void sha256_raw(const uint8_t* data, size_t len, uint8_t digest[SHA256_DIGEST_LENGTH]);
#endif

#endif
