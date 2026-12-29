#include <Arduino.h>
#include <Adafruit_SH110X.h>
#include <WebSocketsClient.h>
#include <WiFi.h>
#include <driver/i2s.h>
#include <time.h>

#if __has_include("local.h")
#include "local.h"
#else
#include "settings.example.h"
#endif

namespace {
constexpr int talkPin = 5, ringPin = 6, dialA = 39, dialB = 40, mutePin = 41;
constexpr int rate = 16000, samples = rate / 50;
constexpr int maxSamples = 15 * rate;
constexpr auto audio = I2S_NUM_0;

enum class State { Offline, Idle, Listening, Thinking, Speaking, Error };
struct Face {
    State state = State::Offline;
    int volume = 50;
    bool muted = false;
};
Face face;
QueueHandle_t faces;
WebSocketsClient socketClient;
bool audioReady = false, connecting = false;
uint32_t turn = 0, started = 0;
int captured = 0;
int32_t stereo[2 * samples];

void setState(State state) {
    digitalWrite(ringPin, state == State::Listening);
    face.state = state;
    xQueueOverwrite(faces, &face);
}

void drawEye(Adafruit_SH1106G &eye, Face f, bool blink, bool showVolume) {
    eye.clearDisplay();
    const int white = SH110X_WHITE;
    if (showVolume) {
        eye.drawRoundRect(13, 24, 102, 16, 5, white);
        if (!f.muted && f.volume) eye.fillRect(14, 26, f.volume, 12, white);
    } else if (blink) {
        eye.fillRoundRect(36, 30, 56, 5, 2, white);
    } else if (f.state == State::Error) {
        eye.setTextSize(5);
        eye.setTextColor(white);
        eye.setCursor(50, 14);
        eye.print("?");
    } else {
        const int radius = f.state == State::Listening ? 30 : 26;
        const int x = f.state == State::Thinking ? 73 : 64;
        const int y = f.state == State::Thinking ? 23 : 32;
        eye.fillCircle(64, 32, radius, white);
        eye.fillCircle(x, y, f.state == State::Speaking ? 12 : 15, SH110X_BLACK);
        eye.fillCircle(x - 5, y - 6, 4, white);
        if (f.state == State::Offline) eye.fillRect(34, 5, 60, 20, SH110X_BLACK);
    }
    if (f.muted) eye.drawLine(113, 56, 122, 47, white);
    eye.display();
}

// A full refresh of both displays takes longer than one audio frame.
void animate(void *) {
    Adafruit_SH1106G left(128, 64, &Wire), right(128, 64, &Wire1);
    bool hasLeft = Wire.begin(8, 9) && left.begin(0x3c);
    bool hasRight = Wire1.begin(1, 2) && right.begin(0x3c);
    Face f;
    uint32_t changed = 0;
    bool redraw = true, blink = false, showVolume = false;
    for (;;) {
        Face next;
        if (xQueueReceive(faces, &next, pdMS_TO_TICKS(25))) {
            if (next.volume != f.volume || next.muted != f.muted) changed = millis();
            f = next;
            redraw = true;
        }
        bool closing = (f.state == State::Idle || f.state == State::Offline)
                       && millis() % 4200 > 4050;
        bool bar = changed && millis() - changed < 850 && f.state != State::Listening;
        if (redraw || closing != blink || bar != showVolume) {
            blink = closing;
            showVolume = bar;
            if (hasLeft) drawEye(left, f, blink, bar);
            if (hasRight) drawEye(right, f, blink, bar);
            redraw = false;
        }
    }
}

bool setupAudio() {
    i2s_config_t config{};
    config.mode = i2s_mode_t(I2S_MODE_MASTER | I2S_MODE_TX | I2S_MODE_RX);
    config.sample_rate = rate;
    config.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
    config.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
    config.communication_format = I2S_COMM_FORMAT_STAND_I2S;
    config.dma_buf_count = 5;
    config.dma_buf_len = 160;
    config.tx_desc_auto_clear = true;
    i2s_pin_config_t pins{};
    pins.mck_io_num = I2S_PIN_NO_CHANGE;
    pins.bck_io_num = 14;
    pins.ws_io_num = 15;
    pins.data_in_num = 16;
    pins.data_out_num = 17;
    return i2s_driver_install(audio, &config, 0, nullptr) == ESP_OK &&
           i2s_set_pin(audio, &pins) == ESP_OK;
}

void offline() {
    if (audioReady) i2s_zero_dma_buffer(audio);
    setState(State::Offline);
}

void command(const char *verb) {
    String message = String(verb) + " " + turn;
    if (!socketClient.sendTXT(message)) {
        offline();
        socketClient.disconnect();
    }
}

void listen() {
    if (face.state == State::Offline || !audioReady) return;
    ++turn;
    captured = 0;
    started = millis();
    setState(State::Listening);
    i2s_zero_dma_buffer(audio);
    // Drop queued RX data and the partly filled DMA block from before the press.
    size_t bytes = 0;
    do {
        i2s_read(audio, stereo, sizeof(stereo), &bytes, 0);
    } while (bytes);
    i2s_read(audio, stereo, sizeof(stereo) / 2, &bytes, pdMS_TO_TICKS(20));
    command("start");
}

void record(bool held) {
    if (!held || captured >= maxSamples || millis() - started >= 15000) {
        setState(State::Thinking);
        command("stop");
        return;
    }
    size_t bytes = 0;
    i2s_read(audio, stereo, sizeof(stereo), &bytes, 0);
    if (!bytes) return;
    const int count = min(int(bytes / 8), maxSamples - captured);
    uint8_t packet[4 + 2 * samples];
    for (int i = 0; i < 4; ++i) packet[i] = turn >> (24 - 8 * i);
    for (int i = 0; i < count; ++i) {
        int16_t sample = stereo[2 * i] >> 16;
        memcpy(packet + 4 + 2 * i, &sample, 2);
    }
    captured += count;
    if (!socketClient.sendBIN(packet, 4 + 2 * count)) {
        offline();
        socketClient.disconnect();
    }
}

void onSocket(WStype_t type, uint8_t *data, size_t size) {
    if (type == WStype_DISCONNECTED || type == WStype_ERROR) {
        offline();
    } else if (type == WStype_TEXT) {
        String message;
        message.concat(reinterpret_cast<char *>(data), size);
        String id = " " + String(turn);
        if (message == "ready 1") setState(State::Idle);
        else if (message == "speaking" + id) setState(State::Speaking);
        else if (message == "idle" + id) setState(State::Idle);
        else if (message == "error" + id) setState(State::Error);
    } else if (type == WStype_BIN && face.state == State::Speaking && !face.muted &&
               size > 4 && size <= 4 + 2 * samples && size % 2 == 0) {
        for (int i = 0; i < 4; ++i) {
            if (data[i] != uint8_t(turn >> (24 - 8 * i))) return;
        }
        const int count = (size - 4) / 2;
        const int gain = face.volume * face.volume;
        for (int i = 0; i < count; ++i) {
            int16_t sample;
            memcpy(&sample, data + 4 + 2 * i, 2);
            stereo[2 * i] = stereo[2 * i + 1] = (sample * gain / 10000) * 65536;
        }
        size_t written;
        i2s_write(audio, stereo, count * 8, &written, pdMS_TO_TICKS(30));
    }
}

struct Button {
    int pin;
    bool down = false, raw = false;
    uint32_t changed = 0;
    explicit Button(int gpio) : pin(gpio) {}
    bool pressed() {
        bool now = !digitalRead(pin);
        if (now != raw) {
            raw = now;
            changed = millis();
        }
        if (raw != down && millis() - changed >= 20) {
            down = raw;
            return down;
        }
        return false;
    }
};
Button talk(talkPin), mute(mutePin);

void controls() {
    static uint8_t history = 0;
    static int steps = 0;
    static const int8_t delta[] = {0, 1, -1, 0, -1, 0, 0, 1, 1, 0, 0, -1, 0, -1, 1, 0};
    history = ((history << 2) | (digitalRead(dialA) << 1) | digitalRead(dialB)) & 15;
    steps += delta[history];
    if (abs(steps) >= 4) {
        face.volume = constrain(face.volume + (steps > 0 ? 5 : -5), 0, 100);
        steps = 0;
        xQueueOverwrite(faces, &face);
    }
    if (mute.pressed()) {
        face.muted = !face.muted;
        if (audioReady && face.muted) i2s_zero_dma_buffer(audio);
        xQueueOverwrite(faces, &face);
    }
    if (talk.pressed()) listen();
    if (face.state == State::Listening) record(talk.down);
}
}  // namespace

void setup() {
    pinMode(ringPin, OUTPUT);
    for (int pin : {talkPin, dialA, dialB, mutePin}) pinMode(pin, INPUT_PULLUP);
    faces = xQueueCreate(1, sizeof(Face));
    setState(State::Offline);
    xTaskCreate(animate, "eyes", 4096, nullptr, 1, nullptr);
    audioReady = setupAudio();
    if (!audioReady) setState(State::Error);
    else if (*WIFI_SSID && *BRIDGE_HOST && strlen(DEVICE_TOKEN) >= 32 && *ROOT_CA) {
        WiFi.mode(WIFI_STA);
        WiFi.setAutoReconnect(true);
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
        configTime(0, 0, "pool.ntp.org", "time.cloudflare.com");
    }
}

void loop() {
    controls();
    if (WiFi.status() == WL_CONNECTED && time(nullptr) > 1700000000) {
        if (!connecting) {
            socketClient.beginSslWithCA(BRIDGE_HOST, BRIDGE_PORT, "/v2", ROOT_CA, "");
            socketClient.setAuthorization((String("Bearer ") + DEVICE_TOKEN).c_str());
            socketClient.onEvent(onSocket);
            socketClient.setReconnectInterval(3000);
            socketClient.enableHeartbeat(15000, 5000, 2);
            connecting = true;
        }
        socketClient.loop();
    } else if (connecting) {
        offline();
        socketClient.disconnect();
        connecting = false;
    }
    delay(1);
}
