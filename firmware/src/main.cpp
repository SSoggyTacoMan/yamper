#include <Arduino.h>
#include <Adafruit_SH110X.h>
#include <Preferences.h>
#include <driver/i2s.h>
#include "controls.h"
#include "transport.h"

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
    Controls::Mode mode = Controls::Normal;
    int seconds = 0;
};
Face face;
Controls panel;
Preferences preferences;
QueueHandle_t faces;
bool audioReady = false, preferencesReady = false;
uint32_t turn = 0, started = 0;
int captured = 0;
int32_t stereo[2 * samples];

void setState(State state) {
    digitalWrite(ringPin, state == State::Listening);
    face.state = state;
    xQueueOverwrite(faces, &face);
}

void drawEye(Adafruit_SH1106G &eye, Face f, bool blink, bool showVolume, bool left) {
    eye.clearDisplay();
    const int white = SH110X_WHITE;
    bool countdown = f.seconds && (f.state == State::Idle || f.state == State::Offline ||
                                  f.state == State::Error);
    if (f.mode != Controls::Normal || (countdown && !showVolume)) {
        char label[16];
        if (f.mode == Controls::Ring) {
            strcpy(label, left ? "TIME" : "UP!");
        } else if (left) {
            strcpy(label, f.mode == Controls::SetTime ? "SET" :
                          f.mode == Controls::Cancel ? "STOP?" : "LEFT");
        } else if (f.seconds >= 3600) {
            snprintf(label, sizeof(label), "%d:%02d:%02d", f.seconds / 3600,
                     f.seconds / 60 % 60, f.seconds % 60);
        } else {
            snprintf(label, sizeof(label), "%02d:%02d", f.seconds / 60, f.seconds % 60);
        }
        int scale = strlen(label) > 5 ? 2 : 4;
        eye.setTextSize(scale);
        eye.setTextColor(white);
        eye.setCursor(64 - int(strlen(label)) * 3 * scale, 32 - 4 * scale);
        eye.print(label);
        if (f.state == State::Offline) eye.fillRect(4, 57, 12, 3, white);
    } else if (showVolume) {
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
        bool closing = !f.seconds && (f.state == State::Idle || f.state == State::Offline)
                       && millis() % 4200 > 4050;
        bool bar = changed && millis() - changed < 850 && f.state != State::Listening;
        if (redraw || closing != blink || bar != showVolume) {
            blink = closing;
            showVolume = bar;
            if (hasLeft) drawEye(left, f, blink, bar, true);
            if (hasRight) drawEye(right, f, blink, bar, false);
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
    if (audioReady && panel.mode != Controls::Ring) i2s_zero_dma_buffer(audio);
    setState(State::Offline);
}

void command(const char *verb) {
    transport::Packet packet{transport::Packet::Text};
    packet.size = snprintf(reinterpret_cast<char *>(packet.data), sizeof(packet.data),
                           "%s %lu", verb, (unsigned long)turn);
    if (!strcmp(verb, "stop")) {
        packet.size += snprintf(reinterpret_cast<char *>(packet.data + packet.size),
                                sizeof(packet.data) - packet.size, " %d", panel.remaining(millis()));
    }
    if (!transport::send(packet)) offline();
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
    transport::Packet chunk{transport::Packet::Audio};
    chunk.size = 4 + 2 * count;
    auto packet = chunk.data;
    for (int i = 0; i < 4; ++i) packet[i] = turn >> (24 - 8 * i);
    for (int i = 0; i < count; ++i) {
        int16_t sample = stereo[2 * i] >> 16;
        memcpy(packet + 4 + 2 * i, &sample, 2);
    }
    captured += count;
    if (!transport::send(chunk)) offline();
}

void onPacket(transport::Packet &packet) {
    auto data = packet.data;
    size_t size = packet.size;
    if (packet.kind == transport::Packet::Lost) {
        offline();
    } else if (packet.kind == transport::Packet::Text) {
        String message;
        message.concat(reinterpret_cast<char *>(data), size);
        const String id = " " + String(turn);
        const String timerPrefix = "timer" + id + " ";
        if (message == "ready 1") setState(State::Idle);
        else if (face.state == State::Thinking && message.startsWith(timerPrefix)) {
            String duration = message.substring(timerPrefix.length());
            int seconds = duration.toInt();
            if (duration == String(seconds)) panel.set(millis(), seconds);
        } else if (message == "speaking" + id) setState(State::Speaking);
        else if (message == "idle" + id) setState(State::Idle);
        else if (message == "error" + id) setState(State::Error);
    } else if (face.state == State::Speaking && !panel.muted && panel.mode != Controls::Ring &&
               size > 4 && size <= 4 + 2 * samples && size % 2 == 0) {
        for (int i = 0; i < 4; ++i) {
            if (data[i] != uint8_t(turn >> (24 - 8 * i))) return;
        }
        const int count = (size - 4) / 2;
        const int gain = panel.volume * panel.volume;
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

// A short, tapered 1 kHz alert repeated once a second. No network or audio file needed.
void alert(uint32_t now) {
    static uint32_t last = 0;
    if (!audioReady || panel.muted || now - last < 20) return;
    uint32_t offset = (now - panel.rangAt) % 1000;
    if (offset >= 200) return;
    last = now;
    static const int wave[] = {0, 1531, 2828, 3696, 4000, 3696, 2828, 1531,
                               0, -1531, -2828, -3696, -4000, -3696, -2828, -1531};
    int gain = panel.volume * panel.volume;
    int fade = min(int(offset + 20), 200 - int(offset));
    for (int i = 0; i < samples; i++) {
        int value = wave[i % 16] * gain / 10000 * fade / 100;
        stereo[2 * i] = stereo[2 * i + 1] = value * 65536;
    }
    size_t written;
    i2s_write(audio, stereo, sizeof(stereo), &written, pdMS_TO_TICKS(20));
}

void saveSettings(uint32_t now) {
    static uint8_t saved = panel.settings();
    static uint8_t last = saved;
    static uint32_t changed = now;
    if (last != panel.settings()) {
        last = panel.settings();
        changed = now;
    }
    if (preferencesReady && saved != last && now - changed >= 1500 &&
        face.state != State::Listening && face.state != State::Speaking) {
        if (preferences.putUChar("sound", last)) saved = last;
        changed = now;
    }
}

int dialStep() {
    static uint8_t history = 0;
    static int steps = 0;
    static const int8_t delta[] = {0, 1, -1, 0, -1, 0, 0, 1, 1, 0, 0, -1, 0, -1, 1, 0};
    history = ((history << 2) | (digitalRead(dialA) << 1) | digitalRead(dialB)) & 15;
    steps += delta[history];
    if (abs(steps) >= 4) {
        int step = steps > 0 ? 1 : -1;
        steps = 0;
        return step;
    }
    return 0;
}

void controls() {
    uint32_t now = millis();
    if (panel.tick(now)) {
        if (audioReady) i2s_zero_dma_buffer(audio);
        if (face.state == State::Listening || face.state == State::Thinking ||
            face.state == State::Speaking) {
            setState(State::Idle);
            command("cancel");
            ++turn;  // Ignore audio still in transit for the interrupted turn.
        }
    }
    mute.pressed();
    bool canEdit = face.state == State::Idle || face.state == State::Offline ||
                   face.state == State::Error;
    panel.dial(now, mute.down, dialStep(), canEdit);
    if (talk.pressed() && !panel.dismiss()) listen();
    if (face.state == State::Listening) record(talk.down);
    if (panel.mode == Controls::Ring) {
        alert(now);
    } else if (audioReady && (face.mode == Controls::Ring || (!face.muted && panel.muted))) {
        i2s_zero_dma_buffer(audio);
    }
    int seconds = panel.mode == Controls::SetTime ? panel.choice : panel.remaining(now);
    if (face.mode != panel.mode || face.seconds != seconds || face.muted != panel.muted ||
        face.volume != panel.volume) {
        face.mode = panel.mode;
        face.seconds = seconds;
        face.muted = panel.muted;
        face.volume = panel.volume;
        xQueueOverwrite(faces, &face);
    }
    saveSettings(now);
}
}  // namespace

void setup() {
    pinMode(ringPin, OUTPUT);
    for (int pin : {talkPin, dialA, dialB, mutePin}) pinMode(pin, INPUT_PULLUP);
    preferencesReady = preferences.begin("yamper", false);
    if (preferencesReady) panel.restore(preferences.getUChar("sound", 50));
    face.volume = panel.volume;
    face.muted = panel.muted;
    faces = xQueueCreate(1, sizeof(Face));
    setState(State::Offline);
    xTaskCreate(animate, "eyes", 4096, nullptr, 1, nullptr);
    audioReady = setupAudio();
    if (!audioReady) setState(State::Error);
    else transport::begin();
}

void loop() {
    controls();
    transport::Packet packet;
    if (transport::receive(packet)) onPacket(packet);
    delay(1);
}
