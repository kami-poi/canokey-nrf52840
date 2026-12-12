/*
 * canokey-nrf52840 hash.c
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

#include <cc310_backend_mutex.h>
#include <drivers/nrfx_common.h>
#include <memzero.h>
#include <sha.h>
#include <string.h>

enum { HASH_BLOCK_SIZE = SHA256_BLOCK_LENGTH, HASH_DMA_LIMIT = (UINT16_MAX / HASH_BLOCK_SIZE) * HASH_BLOCK_SIZE };

static_assert(SHA1_BLOCK_LENGTH == SHA256_BLOCK_LENGTH);

void sha1_init(sha1_ctx_t* ctx)
{
    ctx->tail_len = 0;
    if (CRYS_HASH_Init(&ctx->backend.sha1, CRYS_HASH_SHA1_mode) != CRYS_OK)
        cc310_fatal();
}

void sha256_init(sha256_ctx_t* ctx)
{
    ctx->tail_len = 0;
    if (nrf_crypto_hash_init(&ctx->backend.sha256, &g_nrf_crypto_hash_sha256_info) != NRF_SUCCESS)
        cc310_fatal();
}

static void hash_blocks(canokey_nrf_hash_ctx_t* ctx, const uint8_t* data, size_t len, bool sha1)
{
    bool success = false;

    if (!sha1)
    {
        success = nrf_crypto_hash_update(&ctx->backend.sha256, data, len) == NRF_SUCCESS;
    }
    else if (cc310_backend_mutex_trylock())
    {
        // SHA-1 uses the low-level API and shares the SDK backend's lock.
        success = CRYS_HASH_Update(&ctx->backend.sha1, (uint8_t*)data, len) == CRYS_OK;
        cc310_backend_mutex_unlock();
    }

    if (!success)
    {
        memzero(ctx, sizeof(*ctx));
        cc310_fatal();
    }
}

static void hash_update(canokey_nrf_hash_ctx_t* ctx, const uint8_t* data, size_t len, bool sha1)
{
    while (len != 0)
    {
        if (ctx->tail_len == 0 && len >= HASH_BLOCK_SIZE && nrfx_is_in_ram(data))
        {
            const size_t count = len > HASH_DMA_LIMIT ? HASH_DMA_LIMIT : len - len % HASH_BLOCK_SIZE;
            hash_blocks(ctx, data, count, sha1);
            data += count;
            len -= count;
            continue;
        }

        // Stage flash reads for DMA and retain the partial block until finalization.
        // The SDK's CC310 backend treats a short update as the last input.
        const size_t room = HASH_BLOCK_SIZE - ctx->tail_len;
        const size_t count = len < room ? len : room;
        memcpy(ctx->tail + ctx->tail_len, data, count);
        ctx->tail_len += count;
        data += count;
        len -= count;
        if (ctx->tail_len == HASH_BLOCK_SIZE)
        {
            hash_blocks(ctx, ctx->tail, HASH_BLOCK_SIZE, sha1);
            ctx->tail_len = 0;
        }
    }
}

static void hash_final(canokey_nrf_hash_ctx_t* ctx, uint8_t* digest, size_t digest_len, bool sha1)
{
    CRYS_HASH_Result_t result;
    if (ctx->tail_len != 0)
        hash_blocks(ctx, ctx->tail, ctx->tail_len, sha1);

    bool success = false;

    if (!sha1)
    {
        size_t size = sizeof(result);
        success = nrf_crypto_hash_finalize(&ctx->backend.sha256, (uint8_t*)result, &size) == NRF_SUCCESS
            && size == digest_len;
    }
    else if (cc310_backend_mutex_trylock())
    {
        success = CRYS_HASH_Finish(&ctx->backend.sha1, result) == CRYS_OK;
        cc310_backend_mutex_unlock();
    }

    memzero(ctx, sizeof(*ctx));

    if (success)
        memcpy(digest, result, digest_len);

    memzero(result, sizeof(result));

    if (!success)
        cc310_fatal();
}

void sha1_update(sha1_ctx_t* ctx, const uint8_t* data, size_t len)
{
    hash_update(ctx, data, len, true);
}

void sha1_final(sha1_ctx_t* ctx, uint8_t digest[SHA1_DIGEST_LENGTH])
{
    hash_final(ctx, digest, SHA1_DIGEST_LENGTH, true);
}

void sha1_raw(const uint8_t* data, size_t len, uint8_t digest[SHA1_DIGEST_LENGTH])
{
    sha1_ctx_t ctx;
    sha1_init(&ctx);
    sha1_update(&ctx, data, len);
    sha1_final(&ctx, digest);
}

void sha256_update(sha256_ctx_t* ctx, const uint8_t* data, size_t len)
{
    hash_update(ctx, data, len, false);
}

void sha256_final(sha256_ctx_t* ctx, uint8_t digest[SHA256_DIGEST_LENGTH])
{
    hash_final(ctx, digest, SHA256_DIGEST_LENGTH, false);
}

void sha256_raw(const uint8_t* data, size_t len, uint8_t digest[SHA256_DIGEST_LENGTH])
{
    sha256_ctx_t ctx;
    sha256_init(&ctx);
    sha256_update(&ctx, data, len);
    sha256_final(&ctx, digest);
}
