#include <Arduino.h>
#include <esp_ota_ops.h>
#include <mbedtls/pk.h>
#include <mbedtls/sha256.h>
#include "release.h"
#include "upgrade.h"

#if !CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE
#error "Yamper requires an ESP32-S3 bootloader with OTA rollback"
#endif

#if __has_include("update_key.h")
#include "update_key.h"
#else
constexpr char updateKey[] = "";
constexpr char buildTag[] = "YAMPER-T8-S3:0000000000";
#endif

// Arduino normally accepts a trial image before setup() runs.
extern "C" bool verifyRollbackLater() { return true; }

namespace upgrade {
bool pending() {
    esp_ota_img_states_t state;
    return esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK &&
           state == ESP_OTA_IMG_PENDING_VERIFY;
}

void check(bool healthy) {
    if (!pending()) return;
    if (healthy && esp_ota_mark_app_valid_cancel_rollback() == ESP_OK) return;
    esp_ota_mark_app_invalid_rollback_and_reboot();
}

static bool readExact(uint8_t *out, size_t size, int cancelPin) {
    uint32_t began = millis();
    while (size && millis() - began < 5000 && digitalRead(cancelPin)) {
        int available = Serial.available();
        if (available > 0) {
            size_t n = Serial.readBytes(out, min(size_t(available), size));
            out += n;
            size -= n;
        } else delay(1);
    }
    return size == 0 && digitalRead(cancelPin);
}

static bool trusted(const Release &release) {
    mbedtls_pk_context key;
    mbedtls_pk_init(&key);
    uint8_t digest[32];
    bool ok = !mbedtls_pk_parse_public_key(&key, reinterpret_cast<const uint8_t *>(updateKey),
                                           sizeof(updateKey)) &&
              !mbedtls_sha256_ret(reinterpret_cast<const uint8_t *>(&release), 48, digest, 0) &&
              !mbedtls_pk_verify(&key, MBEDTLS_MD_SHA256, digest, sizeof(digest),
                                 release.signature, release.signatureSize);
    mbedtls_pk_free(&key);
    return ok;
}

bool receive(int cancelPin, bool (*confirm)(), void (*writing)()) {
    Release release{};
    auto slot = esp_ota_get_next_update_partition(nullptr);
    unsigned long current;
    if (!*updateKey || !slot || pending() ||
        sscanf(buildTag, "YAMPER-T8-S3:%10lu", &current) != 1 ||
        !readExact(reinterpret_cast<uint8_t *>(&release), releaseBytes, cancelPin) ||
        !release.valid(current, slot->size) ||
        !trusted(release) || !confirm()) return false;

    writing();
    esp_ota_handle_t handle;
    if (esp_ota_begin(slot, OTA_WITH_SEQUENTIAL_WRITES, &handle) != ESP_OK) return false;
    mbedtls_sha256_context hash;
    mbedtls_sha256_init(&hash);
    bool ok = !mbedtls_sha256_starts_ret(&hash, 0);
    uint8_t chunk[1024], digest[32];
    uint32_t started = millis();
    for (size_t left = release.size; ok && left; ) {
        size_t count = min(left, sizeof(chunk));
        Serial.println("NEXT");
        ok = millis() - started < 300000 && readExact(chunk, count, cancelPin) &&
             !mbedtls_sha256_update_ret(&hash, chunk, count) &&
             esp_ota_write(handle, chunk, count) == ESP_OK;
        left -= count;
    }
    ok = ok && !mbedtls_sha256_finish_ret(&hash, digest) &&
         !memcmp(digest, release.digest, sizeof(digest)) && digitalRead(cancelPin);
    mbedtls_sha256_free(&hash);
    if (!ok) {
        esp_ota_abort(handle);
        return false;
    }
    return esp_ota_end(handle) == ESP_OK && esp_ota_set_boot_partition(slot) == ESP_OK;
}
}  // namespace upgrade
