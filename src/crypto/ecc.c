/*
 * canokey-nrf52840 ecc.c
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

#include <ecc.h>
#include <memzero.h>
#include <nrf_crypto_ecc.h>
#include <nrf_crypto_ecdh.h>
#include <nrf_crypto_ecdsa.h>
#include <nrf_crypto_eddsa.h>
#include <string.h>

int __real_K__short_weierstrass_generate(key_type_t type, ecc_key_t* key);
int __real_K__short_weierstrass_sign(key_type_t type, const ecc_key_t* key, const uint8_t* digest, size_t len,
                                     uint8_t* sig);
int __real_ecc_sign(key_type_t type, const ecc_key_t* key, const uint8_t* data, size_t len, uint8_t* sig);

// The applet session serializes crypto operations on the main loop.
static struct
{
    nrf_crypto_ecc_private_key_t private_key;
    nrf_crypto_ecc_public_key_t public_key;

    union
    {
        nrf_crypto_ecc_key_pair_generate_context_t generate;
        nrf_crypto_ecc_public_key_calculate_context_t calculate;
        nrf_crypto_ecdsa_sign_context_t ecdsa;
        nrf_crypto_eddsa_sign_context_t eddsa;
        nrf_crypto_ecdh_context_t derive;
    } work;
} ecc_scratch;

static const nrf_crypto_ecc_curve_info_t* weierstrass_curve(key_type_t type)
{
    switch (type)
    {
    case SECP256R1: return &g_nrf_crypto_ecc_secp256r1_curve_info;
    case SECP256K1: return &g_nrf_crypto_ecc_secp256k1_curve_info;
    case SECP384R1: return &g_nrf_crypto_ecc_secp384r1_curve_info;
    case SECP521R1: return &g_nrf_crypto_ecc_secp521r1_curve_info;
    default: return nullptr;
    }
}

int __wrap_K__short_weierstrass_generate(key_type_t type, ecc_key_t* key)
{
    const nrf_crypto_ecc_curve_info_t* curve = weierstrass_curve(type);
    if (!curve)
        return __real_K__short_weierstrass_generate(type, key);

    size_t private_size = sizeof(key->pri);
    size_t public_size = sizeof(key->pub);

    ret_code_t status = nrf_crypto_ecc_key_pair_generate(
        &ecc_scratch.work.generate, curve, &ecc_scratch.private_key, &ecc_scratch.public_key);
    if (status == NRF_SUCCESS)
        status = nrf_crypto_ecc_private_key_to_raw(&ecc_scratch.private_key, key->pri, &private_size);
    if (status == NRF_SUCCESS)
        status = nrf_crypto_ecc_public_key_to_raw(&ecc_scratch.public_key, key->pub, &public_size);
    memzero(&ecc_scratch, sizeof(ecc_scratch));

    if (status != NRF_SUCCESS || private_size != PRIVATE_KEY_LENGTH[type] || public_size != PUBLIC_KEY_LENGTH[type])
    {
        memzero(key, sizeof(*key));
        return -1;
    }
    return 0;
}

int __wrap_K__short_weierstrass_sign(key_type_t type, const ecc_key_t* key, const uint8_t* digest,
                                     size_t len, uint8_t* sig)
{
    const nrf_crypto_ecc_curve_info_t* curve = weierstrass_curve(type);
    if (!curve)
        return __real_K__short_weierstrass_sign(type, key, digest, len, sig);

    const size_t width = PRIVATE_KEY_LENGTH[type];
    if (len < width)
        return -1;

    size_t digest_len = width;
    if (type == SECP521R1)
    {
        // Core signs bytes 1–65 of this integer. The CC310 backend expects
        // a standard digest size, so discard the extra byte only if it is zero.
        if (digest[1] != 0)
            return __real_K__short_weierstrass_sign(type, key, digest, len, sig);
        digest += 2;
        digest_len = SHA512_DIGEST_LENGTH;
    }

    alignas(4) uint8_t input[SHA512_DIGEST_LENGTH];
    alignas(4) uint8_t signature[MAX_EC_PUBLIC_KEY];
    memcpy(input, digest, digest_len);

    size_t sig_len = sizeof(signature);
    ret_code_t status = nrf_crypto_ecc_private_key_from_raw(curve, &ecc_scratch.private_key, key->pri, width);
    if (status == NRF_SUCCESS)
        status = nrf_crypto_ecdsa_sign(&ecc_scratch.work.ecdsa, &ecc_scratch.private_key,
                                       input, digest_len, signature, &sig_len);
    memzero(&ecc_scratch, sizeof(ecc_scratch));
    memzero(input, sizeof(input));

    if (status != NRF_SUCCESS || sig_len != SIGNATURE_LENGTH[type]) return -1;
    memcpy(sig, signature, sig_len);
    return 0;
}

static int derive_x(const nrf_crypto_ecc_curve_info_t* curve, const uint8_t* private_key, size_t width,
                    const uint8_t* peer, size_t peer_len, uint8_t* out)
{
    alignas(4) uint8_t secret[MAX_EC_PRIVATE_KEY];
    size_t size = sizeof(secret);
    ret_code_t status = nrf_crypto_ecc_private_key_from_raw(curve, &ecc_scratch.private_key, private_key, width);

    if (status == NRF_SUCCESS)
        status = nrf_crypto_ecc_public_key_from_raw(curve, &ecc_scratch.public_key, peer, peer_len);

    // For the cofactor-one Weierstrass curves, the backend's partial point
    // validation checks curve membership before multiplying by the scalar.
    if (status == NRF_SUCCESS)
        status = nrf_crypto_ecdh_compute(&ecc_scratch.work.derive, &ecc_scratch.private_key, &ecc_scratch.public_key,
                                         secret, &size);
    memzero(&ecc_scratch, sizeof(ecc_scratch));

    const bool success = status == NRF_SUCCESS && size == width;
    if (success)
        memcpy(out, secret, size);

    memzero(secret, sizeof(secret));
    return success ? 0 : -1;
}

int cc310_ecdh_x(key_type_t type, const uint8_t* private_key, const uint8_t* peer, uint8_t* out)
{
    const nrf_crypto_ecc_curve_info_t* curve = weierstrass_curve(type);
    if (!curve)
        return ecdh(type, private_key, peer, out);

    return derive_x(curve, private_key, PRIVATE_KEY_LENGTH[type], peer, PUBLIC_KEY_LENGTH[type], out);
}

void K__ed25519_publickey(const K__ed25519_secret_key seed, K__ed25519_public_key pub)
{
    size_t size = sizeof(K__ed25519_public_key);

    ret_code_t status = nrf_crypto_ecc_private_key_from_raw(
        &g_nrf_crypto_ecc_ed25519_curve_info, &ecc_scratch.private_key, seed, sizeof(K__ed25519_secret_key));
    if (status == NRF_SUCCESS)
        status = nrf_crypto_ecc_public_key_calculate(&ecc_scratch.work.calculate, &ecc_scratch.private_key,
                                                     &ecc_scratch.public_key);

    if (status == NRF_SUCCESS)
        status = nrf_crypto_ecc_public_key_to_raw(&ecc_scratch.public_key, pub, &size);

    memzero(&ecc_scratch, sizeof(ecc_scratch));

    if (status != NRF_SUCCESS || size != sizeof(K__ed25519_public_key))
        cc310_fatal();
}

int __wrap_ecc_sign(key_type_t type, const ecc_key_t* key, const uint8_t* data, size_t len, uint8_t* sig)
{
    if (type != ED25519)
        return __real_ecc_sign(type, key, data, len, sig);

    K__ed25519_signature signature;
    size_t size = sizeof(signature);

    ret_code_t status = nrf_crypto_ecc_private_key_from_raw(
        &g_nrf_crypto_ecc_ed25519_curve_info, &ecc_scratch.private_key, key->pri, sizeof(K__ed25519_secret_key));

    const uint8_t empty = 0;
    if (status == NRF_SUCCESS)
        status = nrf_crypto_eddsa_sign(&ecc_scratch.work.eddsa, &ecc_scratch.private_key, len == 0 ? &empty : data, len,
                                       signature, &size);
    memzero(&ecc_scratch, sizeof(ecc_scratch));

    if (status != NRF_SUCCESS || size != sizeof(signature))
        return -1;
    memcpy(sig, signature, size);

    return 0;
}

void K__x25519(K__x25519_key secret, const K__x25519_key private_key, const K__x25519_key peer)
{
    // sdk_config.h selects the same big-endian raw representation as CanoKey.
    const size_t width = sizeof(K__x25519_key);
    if (derive_x(&g_nrf_crypto_ecc_curve25519_curve_info, private_key, width, peer, width, secret) < 0)
        memzero(secret, width); // ecdh() rejects the all-zero result.
}
