#pragma once

#include <stddef.h>
#include <stdint.h>
#include <string.h>

// Little-endian on ESP32-S3. The signature covers the target, build, size and hash.
struct Release {
    char target[8];
    uint32_t build, size;
    uint8_t digest[32], signatureSize, signature[72];

    bool valid(uint32_t current, uint32_t space) const {
        return !memcmp(target, "YAMPER2", 8) && build > current &&
               size >= 256 && size <= space && signatureSize >= 8 && signatureSize <= 72;
    }
};

static_assert(offsetof(Release, signatureSize) == 48, "Signed release header");
constexpr int releaseBytes = offsetof(Release, signature) + sizeof(Release::signature);
static_assert(releaseBytes == 121, "USB release packet size");
