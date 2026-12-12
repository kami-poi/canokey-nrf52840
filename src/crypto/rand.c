/*
 * canokey-nrf52840 rand.c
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

#include <memzero.h>
#include <nrf_crypto_rng.h>
#include <psa/crypto.h>
#include <rand.h>

static ret_code_t generate_random(uint8_t* output, size_t size)
{
    while (size != 0)
    {
        // The CC310 backend accepts at most UINT16_MAX bytes per request.
        // The SDK handles DRBG reseeding when the backend requests it.
        const size_t count = size > UINT16_MAX ? UINT16_MAX : size;
        const ret_code_t status = nrf_crypto_rng_vector_generate(output, count);
        if (status != NRF_SUCCESS)
            return status;

        output += count;
        size -= count;
    }

    return NRF_SUCCESS;
}

void random_buffer(uint8_t* buf, size_t len)
{
    if (generate_random(buf, len) != NRF_SUCCESS)
    {
        memzero(buf, len);
        cc310_fatal();
    }
}

uint32_t random32(void)
{
    uint32_t value;
    random_buffer((uint8_t*)&value, sizeof(value));
    return value;
}

psa_status_t mbedtls_psa_external_get_random(mbedtls_psa_external_random_context_t* context, uint8_t* output,
                                             size_t size, size_t* output_length)
{
    (void)context;
    *output_length = 0;

    if (generate_random(output, size) != NRF_SUCCESS)
    {
        memzero(output, size);
        return PSA_ERROR_INSUFFICIENT_ENTROPY;
    }

    *output_length = size;
    return PSA_SUCCESS;
}
