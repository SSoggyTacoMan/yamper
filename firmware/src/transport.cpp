#include "transport.h"

#include <WebSocketsClient.h>
#include <WiFi.h>
#include <atomic>
#include <time.h>

#if __has_include("local.h")
#include "local.h"
#else
#include "settings.example.h"
#endif

// DNS and TLS handshakes can block for seconds. Only this task touches the socket.
namespace transport {
namespace {
QueueHandle_t incoming = nullptr, outgoing = nullptr;
WebSocketsClient client;
const NetworkProfile *profile;
std::atomic<bool> failed{false};
bool ready = false;

void lost() {
    ready = false;
    xQueueReset(outgoing);
    xQueueReset(incoming);
    Packet packet{Packet::Lost};
    xQueueSend(incoming, &packet, 0);
}

void event(WStype_t type, uint8_t *data, size_t size) {
    if (type == WStype_DISCONNECTED || type == WStype_ERROR) {
        lost();
        return;
    }
    if (type != WStype_TEXT && type != WStype_BIN) return;
    if (!ready) {
        if (type != WStype_TEXT || size != 7 || memcmp(data, "ready 1", 7)) {
            failed = true;
            return;
        }
        // Never replay mic data from an earlier connection.
        xQueueReset(outgoing);
        ready = true;
    }
    Packet packet{};
    if (size > sizeof(packet.data)) {
        failed = true;
        return;
    }
    packet.kind = type == WStype_TEXT ? Packet::Text : Packet::Audio;
    packet.size = size;
    memcpy(packet.data, data, size);
    if (!xQueueSend(incoming, &packet, pdMS_TO_TICKS(40))) failed = true;
}

void network(void *) {
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(profile ? profile->ssid : WIFI_SSID, profile ? profile->password : WIFI_PASSWORD);
    configTime(0, 0, "pool.ntp.org", "time.cloudflare.com");
    client.beginSslWithCA(profile ? profile->host : BRIDGE_HOST,
                          profile ? atoi(profile->port) : BRIDGE_PORT, "/v2",
                          profile ? profile->ca : ROOT_CA, "");
    client.setAuthorization((String("Bearer ") + (profile ? profile->token : DEVICE_TOKEN)).c_str());
    client.onEvent(event);
    client.setReconnectInterval(3000);
    client.enableHeartbeat(15000, 5000, 2);
    bool online = false;
    for (;;) {
        bool wifi = WiFi.status() == WL_CONNECTED && time(nullptr) > 1700000000;
        if (failed.exchange(false) || (!wifi && online)) {
            client.disconnect();
            lost();
        }
        online = wifi;
        if (wifi) {
            client.loop();
            Packet packet;
            if (ready && xQueueReceive(outgoing, &packet, 0)) {
                bool ok = packet.kind == Packet::Audio
                              ? client.sendBIN(packet.data, packet.size)
                              : client.sendTXT(packet.data, packet.size);
                if (!ok) failed = true;
            }
        }
        delay(wifi ? 1 : 100);
    }
}
}  // namespace

void begin(const NetworkProfile *saved) {
    profile = saved;
    if (!profile && (!*WIFI_SSID || !*BRIDGE_HOST || strlen(DEVICE_TOKEN) < 32 || !*ROOT_CA))
        return;
    incoming = xQueueCreate(8, sizeof(Packet));
    outgoing = xQueueCreate(8, sizeof(Packet));
    if (incoming && outgoing) xTaskCreate(network, "bridge", 8192, nullptr, 1, nullptr);
}

String ssid() {
    return WiFi.status() == WL_CONNECTED ? WiFi.SSID() : "";
}

bool removable() {
    // A household reset must never fall back to credentials baked into flash.
    return profile && !*WIFI_SSID && !*DEVICE_TOKEN && !*WIFI_PASSWORD;
}

bool audioSpace() {
    // Reserve room for a stop or cancel while draining buffered speech.
    return outgoing && uxQueueSpacesAvailable(outgoing) > 1;
}

bool send(const Packet &packet) {
    if (outgoing && xQueueSend(outgoing, &packet, 0)) return true;
    failed = true;
    return false;
}

bool receive(Packet &packet) {
    return incoming && xQueueReceive(incoming, &packet, 0);
}
}  // namespace transport
