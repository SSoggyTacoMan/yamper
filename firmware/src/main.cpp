#include <Arduino.h>
#include <Adafruit_SH110X.h>
#include <Preferences.h>
#include <atomic>
#include <time.h>
#include <mbedtls/x509_crt.h>
#include <driver/i2s.h>
#include "controls.h"
#include "transport.h"
#include "upgrade.h"

namespace {
constexpr int talkPin = 5, ringPin = 6, dialA = 39, dialB = 40, mutePin = 41;
constexpr int rate = 16000, samples = rate / 50;
constexpr int maxSamples = 15 * rate;
constexpr auto audio = I2S_NUM_0;

// v2/eyes.py emits two loudness levels per emotion, then 10 fps state loops.
extern const uint8_t eyes[] asm("_binary_eyes_bin_start");
constexpr int emotions = 19, stateFrames = 40;
constexpr int idleEye = emotions, listenEye = emotions + 1, thinkEye = emotions + 2,
              sleepEye = emotions + 3;
enum class State { Offline, Idle, Listening, Thinking, Speaking, Error };
enum class Setup { Off, Wait, Save, Clear, Done, Failed, Reset, Install, Writing };
struct Face {
    Setup usb = Setup::Off;
    char code[5] = "WAIT";
    bool wipe = false;
    State state = State::Offline;
    int volume = 50;
    int brightness = 80;
    int emotion = 0, activity = thinkEye;
    bool loud = false, asleep = false;
    bool muted = false;
    Controls::Mode mode = Controls::Normal;
    int seconds = 0, count = 0;
    Schedule::Entry alert{};
    bool syncing = false;
    uint32_t petAt = 0, cheerAt = 0;
    Controls::Item item = Controls::Timer;
    int value = 0;
    bool heard = false;
};
Face face;
Controls panel;
Speech speech;
FollowUps followUps;
Preferences preferences;
NetworkProfile profile{};
Schedule::Snapshot savedTimers{};
bool syncing = false;
bool dashboard = false;
Wipe removal;
bool agendaSent = false;
bool ringSent = false;
uint32_t resetAt = 0;
QueueHandle_t faces;
bool audioReady = false, preferencesReady = false;
std::atomic<bool> eyesReady{false};
bool trial = false;

const char *MENU_NAMES[] = {"Timer", "Talk", "Follow", "Eyes", "Sleep", "Pair", "Exit"};

void menuValue(int item, int setting, int seconds, bool wipe, char *label, size_t size) {
    static const char *modes[] = {"Auto", "Hold", "Toggle"};
    if (item == Controls::Eyes) snprintf(label, size, "%d%%", setting);
    else if (item == Controls::Talk) strcpy(label, modes[setting]);
    else if (item == Controls::Follow) strcpy(label, setting ? "On" : "Off");
    else if (item == Controls::Pair && wipe) strcpy(label, "Wipe");
    else strcpy(label, item == Controls::Timer ? (seconds ? "Stop?" : "Set") : "OK");
}
bool typedTurn = false;
#if defined(YAMPER_BATTERY)
constexpr int batteryPin = 4;  // V1.2: equal 100 kOhm divider on ADC1.
int batteryMv = 0;
bool batterySent = false;
#endif
uint32_t turn = 0;
uint32_t soundAtStop = 0, lightAtStop = 0;
int captured = 0;
int32_t stereo[2 * samples];

void setState(State state) {
    digitalWrite(ringPin, state == State::Listening);
    if (face.state == State::Listening && state != State::Listening) speech.clear();
    face.heard = false;
    if (state != State::Speaking) {
        face.emotion = 0;
        face.loud = false;
    }
    face.activity = thinkEye;
    face.state = state;
    xQueueOverwrite(faces, &face);
}

const uint8_t *stateFrame(int index, int frame, bool left) {
    int pair = emotions * 2 + (index - emotions) * stateFrames + frame;
    return eyes + (2 * pair + !left) * 1024;
}

void drawEye(Adafruit_SH1106G &eye, Face f, int frame, bool showVolume, bool left) {
    eye.clearDisplay();
    const int white = SH110X_WHITE;
    bool countdown = f.seconds && (f.state == State::Idle || f.state == State::Offline ||
                                  f.state == State::Error);
    if (f.usb != Setup::Off) {
        const char *labels[] = {"", "WAIT", "SAVE?", "WIPE?", "DONE", "FAIL", "WAIT", "FW?", "WRITE"};
        const char *label = left ? (f.usb == Setup::Reset ? "WIPE" : "USB") : labels[int(f.usb)];
        eye.setTextSize(4);
        eye.setTextColor(white);
        eye.setCursor(64 - int(strlen(label)) * 12, 16);
        eye.print(label);
    } else if (f.mode == Controls::Pairing || f.mode == Controls::Erase) {
        const char *label = f.mode == Controls::Erase ? (left ? "WIPE?" : "HOLD") :
                            left ? "PAIR" : f.code;
        eye.setTextSize(4);
        eye.setTextColor(white);
        eye.setCursor(64 - int(strlen(label)) * 12, 16);
        eye.print(label);
    } else if (f.asleep) {
        eye.drawBitmap(0, 0, stateFrame(sleepEye, frame, left), 128, 64, white);
    } else if (f.mode == Controls::Menu || f.mode == Controls::Adjust) {
        bool edit = f.mode == Controls::Adjust;
        char value[12];
        menuValue(f.item, f.value, f.seconds, f.wipe, value, sizeof(value));
        const char *label = left ? MENU_NAMES[f.item] : value;
        int scale = strlen(label) > 5 ? 3 : 4;
        eye.setTextSize(scale);
        eye.setTextColor(white);
        eye.setCursor(64 - int(strlen(label)) * 3 * scale, 31 - 4 * scale);
        eye.print(label);
        if (left) {
            for (int i = 0; i < Controls::Items; ++i)
                eye.fillCircle(28 + 12 * i, 56, i == f.item ? 3 : 1, white);
        } else if (edit) {
            eye.fillRoundRect(34, 54, 60, 4, 2, white);
        }
    } else if (f.mode == Controls::Ring && *f.alert.label) {
        // Three 10-character rows fit each OLED at 2x, even for long words.
        eye.setTextColor(white);
        eye.setTextWrap(false);
        if (left) {
            const char *name = f.alert.kind == 'r' ? "REMIND" :
                               f.alert.kind == 'f' ? "HERE!" : "TIMER";
            eye.setTextSize(3);
            eye.setCursor(64 - int(strlen(name)) * 9, 20);
            eye.print(name);
        } else {
            eye.setTextSize(2);
            for (int i = 0; f.alert.label[i]; ++i) {
                eye.setCursor(4 + (i % 10) * 12, 4 + (i / 10) * 19);
                eye.write(f.alert.label[i]);
            }
        }
    } else if (f.mode != Controls::Normal || (countdown && !showVolume)) {
        char label[16];
        if (f.mode == Controls::Ring) {
            if (f.alert.kind == 'a') strcpy(label, left ? "WAKE" : "UP!");
            else strcpy(label, left ? "TIME" : "UP!");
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
        if (left && f.count > 1) {
            eye.setCursor(117, 3);
            eye.setTextSize(1);
            eye.print(f.count);
        }
    } else if (showVolume) {
        eye.drawRoundRect(13, 24, 102, 16, 5, white);
        if (!f.muted && f.volume) eye.fillRect(14, 26, f.volume, 12, white);
    } else if (f.state == State::Error) {
        eye.setTextSize(5);
        eye.setTextColor(white);
        eye.setCursor(50, 14);
        eye.print("?");
    } else {
        // A petted board shows love eyes for four seconds instead of idling.
        int index = f.state == State::Speaking ? f.emotion :
                    f.state == State::Listening ? listenEye :
                    f.state == State::Thinking ? f.activity :
                    millis() - f.cheerAt < 1600 ? 2 :
                    millis() - f.petAt < 4000 ? 3 : idleEye;
        const uint8_t *bitmap = index < emotions
            ? eyes + (index * 4 + 2 * f.loud + !left) * 1024
            : stateFrame(index, frame, left);
        eye.drawBitmap(0, 0, bitmap, 128, 64, white);
        if (f.state == State::Offline) eye.fillRect(34, 5, 60, 20, SH110X_BLACK);
        if (f.state == State::Listening && f.heard) eye.fillCircle(left ? 14 : 114, 32, 4, white);
    }
    if (left && f.syncing && f.mode == Controls::Normal && !f.asleep) {
        eye.setTextColor(white, SH110X_BLACK);
        eye.setTextSize(1);
        eye.setCursor(2, 55);
        eye.print("SYNC");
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
    int contrast = -1;
    uint32_t changed = 0;
    bool redraw = true, showVolume = false;
    int frame = 0;
    uint32_t began = millis();
    for (;;) {
        Face next;
        if (xQueueReceive(faces, &next, pdMS_TO_TICKS(25))) {
            if (next.volume != f.volume || next.muted != f.muted) changed = millis();
            if (next.state != f.state || next.activity != f.activity || next.asleep != f.asleep)
                began = millis();
            f = next;
            redraw = true;
        }
        int target = f.asleep ? 1 : f.brightness * 255 / 100;
        if (target != contrast) {
            contrast = target;
            if (hasLeft) left.setContrast(contrast);
            if (hasRight) right.setContrast(contrast);
        }
        bool animated = f.usb == Setup::Off && f.mode == Controls::Normal &&
                        (f.asleep || f.state == State::Listening || f.state == State::Thinking ||
                         (!f.seconds && (f.state == State::Idle || f.state == State::Offline)));
        int nextFrame = animated ? ((millis() - began) / 100) % stateFrames : 0;
        bool bar = changed && millis() - changed < 850 && f.state != State::Listening;
        if (redraw || nextFrame != frame || bar != showVolume) {
            frame = nextFrame;
            showVolume = bar;
            if (hasLeft) drawEye(left, f, frame, bar, true);
            if (hasRight) drawEye(right, f, frame, bar, false);
            eyesReady = hasLeft && hasRight;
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
    dashboard = false;
    if (!removal.pending) removal.ticket[0] = 0;
#if defined(YAMPER_BATTERY)
    batterySent = false;
#endif
    agendaSent = false;
    ringSent = false;
    panel.wipeRequested = false;
    if (panel.mode == Controls::Pairing || panel.mode == Controls::Erase) panel.dismiss();
    followUps.stop();
    if (audioReady && panel.mode != Controls::Ring) i2s_zero_dma_buffer(audio);
    setState(State::Offline);
}

void report(const char *text) {
    transport::Packet packet{transport::Packet::Text};
    packet.size = strlen(text);
    memcpy(packet.data, text, packet.size);
    if (!transport::send(packet)) offline();
}

void command(const char *verb, int request = 0) {
    transport::Packet packet{transport::Packet::Text};
    packet.size = snprintf(reinterpret_cast<char *>(packet.data), sizeof(packet.data),
                           "%s %lu", verb, (unsigned long)turn);
    if (!strcmp(verb, "start") && panel.followUps) {
        packet.size += snprintf(reinterpret_cast<char *>(packet.data + packet.size),
                                sizeof(packet.data) - packet.size, speech.follow ? " follow" : " chat");
    }
    if (request) {
        packet.size += snprintf(reinterpret_cast<char *>(packet.data + packet.size),
                                sizeof(packet.data) - packet.size, " %d", request);
    }
    if (request || !strcmp(verb, "stop")) {
        soundAtStop = panel.soundVersion;
        lightAtStop = panel.lightVersion;
        uint32_t now = millis();
        if (panel.running() && !panel.remaining(now)) {
            // The next control tick will cancel this turn and ring the alert.
            if (request) {
                char refused[24];
                snprintf(refused, sizeof(refused), "refused %d", request);
                report(refused);
                setState(State::Idle);
            }
            return;
        }
        char schedule[Schedule::wireSize];
        panel.encode(now, schedule);
        static_assert(Schedule::wireSize + 48 <= sizeof(packet.data), "Stop packet too large");
        packet.size += snprintf(reinterpret_cast<char *>(packet.data + packet.size),
                                sizeof(packet.data) - packet.size, " %d %d %d %d %s",
                                panel.remaining(now), panel.volume, int(panel.muted),
                                panel.brightness, schedule);
    }
    if (!transport::send(packet)) offline();
}

void listen(bool automatic = false) {
    if (face.state == State::Offline || !audioReady) return;
    typedTurn = false;
    ++turn;
    captured = 0;
    if (!automatic) followUps.manual();
    speech.begin(millis(), panel.talkMode,
                 face.state == State::Thinking || face.state == State::Speaking, automatic);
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

// Send one buffered speech chunk. Returns false when the queue is full or sending fails.
bool sendSpeechChunk(bool waitForSpace = false) {
    if (!speech.available()) return false;
    if (waitForSpace) {
        // A transient full queue must not cost a sample. Sustained backpressure
        // still reaches the overflow path and cancels instead of truncating audio.
        for (int tries = 0; tries < 25 && !transport::audioSpace() &&
             face.state != State::Offline; ++tries)
            delay(2);
    }
    if (face.state == State::Offline || !transport::audioSpace()) return false;
    transport::Packet chunk{transport::Packet::Audio};
    const int length = min(samples, speech.available());
    chunk.size = 4 + 2 * length;
    for (int i = 0; i < 4; ++i) chunk.data[i] = turn >> (24 - 8 * i);
    for (int i = 0; i < length; ++i) {
        int16_t sample = speech.pop();
        memcpy(chunk.data + 4 + 2 * i, &sample, 2);
    }
    if (!transport::send(chunk)) {
        offline();
        return false;
    }
    return true;
}

void endRecording(bool cancel) {
    // Drain buffered speech before stop so the tail of the recording is not lost.
    // A full queue frees up as the network task drains it, so retry briefly.
    if (!cancel) {
        for (int tries = 0; tries < 50 && speech.available(); ++tries) {
            while (sendSpeechChunk()) {}
            if (!speech.available() || face.state == State::Offline) break;
            delay(20);
        }
        if (face.state == State::Offline) return;
        // Never acknowledge a truncated recording as a complete stop.
        cancel = speech.overflowed() || speech.available() > 0;
    }
    setState(cancel ? State::Idle : State::Thinking);
    command(cancel ? "cancel" : "stop");
    if (cancel) ++turn;
}

void record(bool held, bool pressed) {
    if (speech.follow && (panel.muted || panel.volume == 0 || !panel.followUps)) {
        endRecording(true);
        return;
    }
    auto decision = speech.poll(millis(), held, pressed);
    if (decision != Speech::Continue || captured >= maxSamples) {
        endRecording(decision == Speech::Cancel || !captured);
        return;
    }
    size_t bytes = 0;
    i2s_read(audio, stereo, sizeof(stereo), &bytes, 0);
    const int count = min(int(bytes / 8), maxSamples - captured);
    for (int i = 0; i < count; ++i) {
        // Retry a brief queue-full before feeding a full, sendable buffer. This
        // also handles the sample where follow-up pre-roll becomes an active upload.
        if (speech.available() == Speech::capacity && !sendSpeechChunk(true) &&
            face.state == State::Offline) return;
        speech.feed(stereo[2 * i] >> 16);
        if (speech.overflowed()) {
            endRecording(true);
            return;
        }
    }
    captured += count;
    if (face.heard != speech.heard) {
        face.heard = speech.heard;
        xQueueOverwrite(faces, &face);
    }
    // Drain one frame per loop to avoid flooding the network queue
    // when the follow-up gate opens with a few hundred ms of buffered speech.
    sendSpeechChunk();
}

void interruptTurn() {
    followUps.stop();
    if (audioReady) i2s_zero_dma_buffer(audio);
    if (face.state == State::Listening || face.state == State::Thinking ||
        face.state == State::Speaking) {
        endRecording(true);  // Cancel and ignore any audio still in transit.
    }
}

void setupScreen(Setup screen);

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
        if (removal.pending) {
            if (message == "dashboard" && transport::removable()) {
                dashboard = true;
                resetAt = millis() - 5000;
            } else if (dashboard && message.startsWith("wipe-saved ") &&
                       removal.acknowledged(message.c_str() + 11)) {
                if (preferences.clear()) ESP.restart();
                else setupScreen(Setup::Failed);
            }
            return;
        }
        if (message == "ready 1") setState(State::Idle);
        else if (message == "dashboard" && transport::removable()) {
            dashboard = true;
            report("wipe-v2");
            if (String name = transport::ssid(); printableSsid(name.c_str())) {
                char network[40];
                snprintf(network, sizeof(network), "wifi %s", name.c_str());
                report(network);
            }
            // A pairing screen opened before the first connection still needs a code.
            if (panel.mode == Controls::Pairing) report("pair");
        }
        else if (dashboard && message.startsWith("agenda ")) {
            int number;
            unsigned long revision;
            char operation[68], extra;
            if (sscanf(message.c_str(), "agenda %10d %10lu %67s%c", &number, &revision,
                       operation, &extra) == 3 && number > 0) {
                bool accepted = !syncing && !panel.wipeRequested && panel.mode == Controls::Normal &&
                    (face.state == State::Idle || face.state == State::Error) &&
                    panel.edit(millis(), revision, operation);
                char confirmation[24];
                snprintf(confirmation, sizeof(confirmation), "%s %d",
                         accepted ? "applied" : "refused", number);
                report(confirmation);
            }
        }
        else if (dashboard && message.startsWith("prompt ")) {
            int request = message.substring(7).toInt();
            if (request <= 0 || message.substring(7) != String(request)) return;
            if (!panel.canPrompt() || syncing ||
                (face.state != State::Idle && face.state != State::Error)) {
                char refused[24];
                snprintf(refused, sizeof(refused), "refused %d", request);
                report(refused);
            } else {
                // A typed turn allocates an ID without opening the microphone.
                ++turn;
                typedTurn = true;
                followUps.stop();
                setState(State::Thinking);
                command("typed", request);
            }
        }
        else if (dashboard && !panel.wipeRequested && message.startsWith("adjust ")) {
            int number, value;
            char key[20], extra;
            if (sscanf(message.c_str(), "adjust %10d %19s %5d%c", &number, key, &value,
                       &extra) == 3 && number > 0) {
                if (!strcmp(key, "restart") && value == 1 && !panel.editing() &&
                    !panel.wipeRequested) {
                    char confirmation[24];
                    snprintf(confirmation, sizeof(confirmation), "applied %d", number);
                    report(confirmation);
                    // Let the network task actually send it before resetting.
                    delay(150);
                    ESP.restart();
                }
                bool accepted = panel.adjust(key, value);
                if (!accepted && panel.remote(key, value, millis())) {
                    // Wake never opens or interrupts the mic. A pet just shows eyes.
                    if (value && strcmp(key, "pet") && strcmp(key, "cheer")) interruptTurn();
                    accepted = true;
                }
                if (accepted) panel.rest(millis(), true);
                char confirmation[24];
                snprintf(confirmation, sizeof(confirmation), "%s %d",
                         accepted ? "applied" : "refused", number);
                if (dashboard) report(confirmation);
            }
        }
        else if (dashboard && message.startsWith("wipe ") && removal.request(message.c_str() + 5)) {
            panel.wipeRequested = true;
            if (panel.mode == Controls::Pairing) panel.dismiss();
        }
        else if (dashboard && panel.mode == Controls::Pairing &&
                 message.startsWith("link ") && message.length() == 9) {
            message.substring(5).toCharArray(face.code, sizeof(face.code));
            xQueueOverwrite(faces, &face);
        }
        else if (face.state == State::Thinking && message.startsWith(timerPrefix)) {
            uint32_t now = millis();
            if (panel.running() && !panel.remaining(now)) return;
            String duration = message.substring(timerPrefix.length());
            int seconds = duration.toInt();
            if (duration == String(seconds)) panel.set(now, seconds);
        } else if (face.state == State::Thinking && message.startsWith("add" + id + " ")) {
            uint32_t now = millis();
            if (panel.running() && !panel.remaining(now)) return;
            panel.parse(now, message.c_str() + 4 + id.length());
        } else if (face.state == State::Thinking && message.startsWith("drop" + id + " ")) {
            uint32_t now = millis();
            if (panel.running() && !panel.remaining(now)) return;
            String mask = message.substring(5 + id.length());
            if (mask == String(mask.toInt())) panel.drop(mask.toInt());
        } else if (face.state == State::Thinking && message.startsWith("work" + id + " ")) {
            String activity = message.substring(5 + id.length());
            face.activity = activity == "searching" ? sleepEye + 1 :
                            activity == "reading" ? sleepEye + 2 :
                            activity == "writing" ? sleepEye + 3 : thinkEye;
            xQueueOverwrite(faces, &face);
        } else if (message.startsWith("face" + id + " ") &&
                   (face.state == State::Thinking || face.state == State::Speaking)) {
            String value = message.substring(5 + id.length());
            int index = value.toInt();
            if (index >= 0 && index < emotions && value == String(index)) {
                face.emotion = index;
                xQueueOverwrite(faces, &face);
            }
        } else if (face.state == State::Thinking && message.startsWith("sound" + id + " ")) {
            // A dial change during transcription takes precedence over the old turn.
            int volume, muted;
            char extra;
            if (panel.soundVersion == soundAtStop &&
                sscanf(message.c_str() + 6 + id.length(), "%3d %1d%c", &volume, &muted, &extra) == 2)
                panel.sound(volume, muted);
        } else if (face.state == State::Thinking && message.startsWith("light" + id + " ")) {
            String value = message.substring(6 + id.length());
            if (panel.lightVersion == lightAtStop && value == String(value.toInt()))
                panel.light(value.toInt());
        } else if (message == "sleep" + id && (face.state == State::Speaking ||
                                                face.state == State::Thinking)) {
            panel.asleep = true;
        } else if (message == "speaking" + id) setState(State::Speaking);
        else if (message == "follow" + id && face.state == State::Speaking)
            followUps.offered = panel.followUps && !typedTurn;
        else if (message == "idle" + id) {
            if (face.state == State::Speaking) followUps.idle(millis());
            setState(State::Idle);
        }
        else if (message == "error" + id) setState(State::Error);
    } else if (face.state == State::Speaking && !panel.muted && panel.mode != Controls::Ring &&
               size > 4 && size <= 4 + 2 * samples && size % 2 == 0) {
        for (int i = 0; i < 4; ++i) {
            if (data[i] != uint8_t(turn >> (24 - 8 * i))) return;
        }
        const int count = (size - 4) / 2;
        const int gain = panel.volume * panel.volume;
        int peak = 0;
        for (int i = 0; i < count; ++i) {
            int16_t sample;
            memcpy(&sample, data + 4 + 2 * i, 2);
            peak = max(peak, abs(int(sample)));
            stereo[2 * i] = stereo[2 * i + 1] = (sample * gain / 10000) * 65536;
        }
        // Limit OLED redraws to ten per second, independent of the audio rate.
        static uint32_t lastMotion = 0;
        if (millis() - lastMotion >= 100 && face.loud != (peak > 5000)) {
            face.loud = !face.loud;
            lastMotion = millis();
            xQueueOverwrite(faces, &face);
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
static const int wave[] = {0, 1531, 2828, 3696, 4000, 3696, 2828, 1531,
                           0, -1531, -2828, -3696, -4000, -3696, -2828, -1531};

void alert(uint32_t now) {
    static uint32_t last = 0;
    if (!audioReady || panel.muted || now - last < 20) return;
    uint32_t offset = (now - panel.rangAt) % 1000;
    if (offset >= 200) return;
    last = now;
    int gain = panel.volume * panel.volume;
    int fade = min(int(offset + 20), 200 - int(offset));
    for (int i = 0; i < samples; i++) {
        int value = wave[i % 16] * gain / 10000 * fade / 100;
        stereo[2 * i] = stereo[2 * i + 1] = value * 65536;
    }
    size_t written;
    i2s_write(audio, stereo, sizeof(stereo), &written, pdMS_TO_TICKS(20));
}

// A rising two-note success chirp, 320 ms, reusing the same wave table.
void chirp(uint32_t now) {
    static uint32_t last = 0;
    uint32_t offset = now - panel.cheerAt;
    if (!audioReady || panel.muted || offset >= 320 || now - last < 20) return;
    last = now;
    int gain = panel.volume * panel.volume;
    int fade = min(100, min(int(offset) + 20, 320 - int(offset)));
    for (int i = 0; i < samples; i++) {
        int step = offset < 160 ? i : i * 4 / 3;
        int value = wave[step % 16] * gain / 10000 * fade / 100;
        stereo[2 * i] = stereo[2 * i + 1] = value * 65536;
    }
    size_t written;
    i2s_write(audio, stereo, sizeof(stereo), &written, pdMS_TO_TICKS(20));
}

void saveSettings(uint32_t now) {
    static uint32_t dim = panel.dimSeconds, sleep = panel.sleepSeconds;
    if (preferencesReady && dim != panel.dimSeconds &&
        preferences.putUInt("dim", panel.dimSeconds)) dim = panel.dimSeconds;
    if (preferencesReady && sleep != panel.sleepSeconds &&
        preferences.putUInt("sleep", panel.sleepSeconds)) sleep = panel.sleepSeconds;
    static uint8_t input = panel.inputSettings();
    if (preferencesReady && input != panel.inputSettings() &&
        preferences.putUChar("input", panel.inputSettings())) input = panel.inputSettings();
    static uint16_t saved = panel.settings() | (panel.brightness << 8);
    static uint16_t last = saved;
    uint16_t current = panel.settings() | (panel.brightness << 8);
    static uint32_t changed = now;
    if (last != current) {
        last = current;
        changed = now;
    }
    if (preferencesReady && saved != last && now - changed >= 1500 &&
        face.state != State::Listening && face.state != State::Speaking) {
        if (preferences.putUShort("levels", last)) saved = last;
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

void panelStatus(uint32_t now) {
    static char previous[64]{};
    static char previousMenu[32] = "menu";
    static uint32_t reported = 0, revision = 0;
    if (!dashboard) {
        previous[0] = 0;
        strcpy(previousMenu, "menu");
        return;
    }
    if (now - reported < 120 || !transport::audioSpace()) return;
    char current[64];
    int state = int(face.state);
    if (panel.mode == Controls::Ring) state = 6;
    else if (face.state == State::Thinking && face.activity > sleepEye)
        state = 6 + face.activity - sleepEye;
    int emotion = face.state == State::Idle
                      ? (now - face.cheerAt < 1600 ? 2 : now - face.petAt < 4000 ? 3 : face.emotion)
                      : face.emotion;
    snprintf(current, sizeof(current), "panel %d %d %d %d %d %d %d %d %lu %lu v2", panel.volume,
             int(panel.muted), panel.brightness, int(panel.talkMode), int(panel.asleep),
             state, emotion, int(panel.followUps), (unsigned long)panel.dimSeconds,
             (unsigned long)panel.sleepSeconds);
    // The dial menu is mirrored to the site so watchers see the same labels.
    char menuLine[32];
    if (panel.mode == Controls::Menu || panel.mode == Controls::Adjust ||
        panel.mode == Controls::SetTime || panel.mode == Controls::Cancel) {
        char label[12], name[8];
        int view = panel.mode == Controls::Menu ? 0 :
                   panel.mode == Controls::Adjust ? 1 : 2;
        if (panel.mode == Controls::SetTime) strcpy(name, "SET");
        else if (panel.mode == Controls::Cancel) strcpy(name, "STOP?");
        else strcpy(name, MENU_NAMES[panel.item]);
        if (panel.mode == Controls::SetTime || panel.mode == Controls::Cancel) {
            int seconds = panel.mode == Controls::SetTime ? panel.choice : panel.remaining(now);
            if (seconds >= 3600) {
                snprintf(label, sizeof(label), "%d:%02d:%02d", seconds / 3600,
                         seconds / 60 % 60, seconds % 60);
            } else {
                snprintf(label, sizeof(label), "%02d:%02d", seconds / 60, seconds % 60);
            }
        } else {
            int setting = panel.mode == Controls::Adjust
                              ? panel.value
                              : panel.item == Controls::Talk
                                    ? int(panel.talkMode)
                                    : panel.item == Controls::Follow
                                          ? int(panel.followUps)
                                          : panel.brightness;
            menuValue(panel.item, setting, panel.remaining(now), panel.wipeRequested, label,
                      sizeof(label));
        }
        snprintf(menuLine, sizeof(menuLine), "menu %d %d %s %s", int(panel.item), view, name,
                 label);
    } else {
        strcpy(menuLine, "menu");
    }
    if (strcmp(previousMenu, menuLine)) {
        report(menuLine);
        strcpy(previousMenu, menuLine);
        reported = now;
    }
    if (strcmp(previous, current)) {
        report(current);
        strcpy(previous, current);
        reported = now;
    } else if (!syncing && (!agendaSent || revision != panel.revision) &&
               (!panel.running() || panel.remaining(now))) {
        char slots[Schedule::wireSize], line[Schedule::wireSize + 32];
        static_assert(sizeof(line) <= sizeof(transport::Packet::data), "Agenda too large");
        panel.encode(now, slots);
        snprintf(line, sizeof(line), "agenda %lu %d %s", (unsigned long)panel.revision,
                 panel.remaining(now), slots);
        report(line);
        revision = panel.revision;
        agendaSent = dashboard;
        reported = now;
    }
}

#if defined(YAMPER_BATTERY)
void sampleBattery(uint32_t now) {
    static uint32_t last = 0;
    if (!last || now - last >= 30000) {
        last = now;
        int total = 0;
        for (int i = 0; i < 8; ++i) total += analogReadMilliVolts(batteryPin);
        int mv = (total + 2) / 4;
        if (mv < 2500 || mv > 4400) mv = 0;
        if (!mv || abs(mv - batteryMv) >= 20) {
            batteryMv = mv;
            batterySent = false;
        }
    }
    if (!batterySent && face.state == State::Idle && transport::audioSpace()) {
        char line[20];
        snprintf(line, sizeof(line), "battery %d", batteryMv);
        report(line);
        batterySent = face.state == State::Idle;
    }
}
#endif

void controls() {
    uint32_t now = millis();
    if (syncing && time(nullptr) > 1700000000) {
        panel.recover(now, time(nullptr), savedTimers);
        savedTimers = {};
        syncing = false;
    }
    if (panel.tick(now)) interruptTurn();
    mute.pressed();
    bool canEdit = face.state == State::Idle || face.state == State::Offline ||
                   face.state == State::Error;
#if defined(YAMPER_BATTERY)
    if (canEdit && panel.mode == Controls::Normal) sampleBattery(now);
#endif
    int step = dialStep();
    // Menu edits wait for schedule recovery so a new timer cannot evict a saved alert.
    panel.dial(now, mute.down, step, canEdit && !syncing);
    if (panel.eraseConfirmed) {
        panel.eraseConfirmed = false;
        if (dashboard && panel.wipeRequested && preferencesReady && removal.confirm(preferences)) {
            resetAt = now - 5000;
            followUps.stop();
            setupScreen(Setup::Reset);
            return;
        }
        setState(State::Error);
    }
    bool press = talk.pressed();
    panel.rest(now, !canEdit || press || mute.down || step || followUps.waiting);
    if (face.state == State::Listening) {
        record(talk.down, press);
    } else if (press) {
        followUps.stop();
        if (!panel.dismiss()) listen();
    } else if (followUps.ready(now, panel.followUps && !panel.muted && panel.volume > 0 &&
                               !panel.asleep && panel.mode == Controls::Normal &&
                               !mute.down && face.state == State::Idle)) {
        listen(true);
    }
    if (panel.mode == Controls::Ring) {
        alert(now);
        if (dashboard && !ringSent) {
            ringSent = true;
            char message[40];
            snprintf(message, sizeof(message), "ring %s", panel.ringLabel());
            report(message);
        }
    } else {
        ringSent = false;
        if (audioReady && (face.mode == Controls::Ring || (!face.muted && panel.muted))) {
            i2s_zero_dma_buffer(audio);
        }
    }
    if (panel.cheerAt && panel.mode == Controls::Normal && face.state == State::Idle) {
        chirp(now);
    }
    if (panel.mode == Controls::Pairing && face.mode != Controls::Pairing) {
        strcpy(face.code, dashboard ? "WAIT" : "OFF");
        if (dashboard) report("pair");
    } else if (face.mode == Controls::Pairing && panel.mode != Controls::Pairing && dashboard) {
        report("pair-close");
    }
    int seconds = panel.mode == Controls::SetTime ? panel.choice : panel.remaining(now);
    int value = panel.mode == Controls::Adjust ? panel.value :
                panel.item == Controls::Talk ? int(panel.talkMode) :
                panel.item == Controls::Follow ? int(panel.followUps) : panel.brightness;
    if (face.count != panel.count || face.syncing != syncing || face.wipe != panel.wipeRequested ||
        face.item != panel.item || face.value != value || face.petAt != panel.petAt ||
        face.cheerAt != panel.cheerAt ||
        face.mode != panel.mode || face.seconds != seconds || face.muted != panel.muted ||
        face.volume != panel.volume || face.brightness != panel.contrast() ||
        face.asleep != panel.asleep) {
        face.wipe = panel.wipeRequested;
        face.petAt = panel.petAt;
        face.cheerAt = panel.cheerAt;
        face.count = panel.count;
        face.alert = panel.ringing;
        face.syncing = syncing;
        face.item = panel.item;
        face.value = value;
        face.brightness = panel.contrast();
        face.asleep = panel.asleep;
        face.mode = panel.mode;
        face.seconds = seconds;
        face.muted = panel.muted;
        face.volume = panel.volume;
        xQueueOverwrite(faces, &face);
    }
    panelStatus(now);
    saveSettings(now);
    static uint32_t attempted = 0;
    static bool retry = false;
    if (panel.dirty && preferencesReady && !syncing && (!retry || now - attempted >= 1000)) {
        time_t epoch = time(nullptr);
        if (epoch > 1700000000) {
            auto snapshot = panel.snapshot(now, epoch);
            if (preferences.putBytes("schedule", &snapshot, sizeof(snapshot)) == sizeof(snapshot))
                panel.dirty = false;
        }
        retry = panel.dirty;
        attempted = now;
    }
}

void setupScreen(Setup screen) {
    face.usb = screen;
    xQueueOverwrite(faces, &face);
}

bool confirmUsb() {
    Serial.println("CONFIRM");
    uint32_t started = millis();
    bool released = false;
    while (millis() - started < 30000 && digitalRead(talkPin)) {
        if (digitalRead(mutePin)) released = true;
        else if (released) {
            delay(35);
            if (!digitalRead(mutePin) && digitalRead(talkPin)) return true;
        }
        delay(10);
    }
    return false;
}

// Only the physical boot gesture opens the USB listener. A separate local
// press commits a complete transfer. Normal operation never reads USB input.
bool usbSetup() {
    // Provisioning sends a 3,559-byte profile before its first reply. HWCDC
    // defaults to 256 bytes, so allocate the queue before begin() initializes USB.
    if (Serial.setRxBufferSize(8192) != 8192) return false;
    Serial.begin(115200);
    Serial.setTimeout(250);
    setupScreen(Setup::Wait);
    uint32_t started = millis();
    while (!digitalRead(mutePin) && millis() - started < 10000) delay(10);
    if (!digitalRead(mutePin)) return false;
    bool wipe = false, received = false;
    char line[16]{};
    while (millis() - started < 120000 && digitalRead(talkPin)) {
        if (!Serial.available()) {
            delay(10);
            continue;
        }
        size_t length = Serial.readBytesUntil('\n', line, sizeof(line) - 1);
        line[length] = 0;
        if (!strcmp(line, "YAMPER?")) Serial.println("YAMPER SETUP 1");
        else if (!strcmp(line, "UPDATE")) {
            if (!upgrade::receive(talkPin, []() {
                setupScreen(Setup::Install);
                return confirmUsb();
            }, []() { setupScreen(Setup::Writing); })) return false;
            setupScreen(Setup::Done);
            Serial.println("STAGED");
            delay(1000);
            ESP.restart();
            return false;
        }
        else if (!strcmp(line, "WIPE")) {
            wipe = true;
            break;
        } else if (!strcmp(line, "NETWORK")) {
            size_t used = 0;
            uint32_t began = millis();
            char *data = reinterpret_cast<char *>(&profile);
            while (used < sizeof(profile) && millis() - began < 10000) {
                int available = Serial.available();
                if (available > 0)
                    used += Serial.readBytes(data + used, min(size_t(available), sizeof(profile) - used));
                else delay(1);
            }
            if (used != sizeof(profile) || !profile.valid()) return false;
            mbedtls_x509_crt root;
            mbedtls_x509_crt_init(&root);
            int result = mbedtls_x509_crt_parse(&root, reinterpret_cast<uint8_t *>(profile.ca),
                                                strlen(profile.ca) + 1);
            mbedtls_x509_crt_free(&root);
            if (result != 0) return false;
            received = true;
            break;
        }
    }
    if (!wipe && !received) return false;
    setupScreen(wipe ? Setup::Clear : Setup::Save);
    if (!confirmUsb()) return false;
    if (wipe) return !preferences.isKey("network") || preferences.remove("network");
    return preferences.putBytes("network", &profile, sizeof(profile)) == sizeof(profile);
}

bool loadNetwork() {
    if (!preferencesReady) return false;
    if (!trial && !digitalRead(mutePin)) {
        uint32_t began = millis();
        while (!digitalRead(mutePin) && millis() - began < 1500) delay(10);
        if (!digitalRead(mutePin)) {
            bool ok = usbSetup();
            Serial.println(ok ? "DONE" : "FAILED");
            setupScreen(ok ? Setup::Done : Setup::Failed);
            delay(1000);
            setupScreen(Setup::Off);
        }
    }
    memset(&profile, 0, sizeof(profile));
    return preferences.getBytesLength("network") == sizeof(profile) &&
           preferences.getBytes("network", &profile, sizeof(profile)) == sizeof(profile) &&
           profile.valid();
}
}  // namespace

void setup() {
    trial = upgrade::pending();
#if defined(YAMPER_BATTERY)
    analogSetPinAttenuation(batteryPin, ADC_11db);
#endif
    pinMode(ringPin, OUTPUT);
    for (int pin : {talkPin, dialA, dialB, mutePin}) pinMode(pin, INPUT_PULLUP);
    preferencesReady = preferences.begin("yamper", false);
    if (preferencesReady) {
        uint16_t levels = preferences.getUShort("levels", 80 << 8 | preferences.getUChar("sound", 50));
        panel.restore(levels & 255);
        panel.light(levels >> 8);
        panel.restoreInput(preferences.getUChar("input", 0));
        panel.adjust("idle_dim_seconds", preferences.getUInt("dim", panel.dimSeconds));
        panel.adjust("idle_sleep_seconds", preferences.getUInt("sleep", panel.sleepSeconds));
        if (preferences.getBytesLength("schedule") == sizeof(savedTimers) &&
            preferences.getBytes("schedule", &savedTimers, sizeof(savedTimers)) == sizeof(savedTimers))
            syncing = savedTimers.entries[0].due != 0;
    }
    face.brightness = panel.brightness;
    face.volume = panel.volume;
    face.muted = panel.muted;
    faces = xQueueCreate(1, sizeof(Face));
    setState(State::Offline);
    xTaskCreate(animate, "eyes", 4096, nullptr, 1, nullptr);
    bool configured = loadNetwork();
    if (preferencesReady) removal.restore(preferences);
    if (removal.pending) setupScreen(Setup::Reset);
    // A held setup or cancel button must not start a recording on boot.
    talk.raw = talk.down = !digitalRead(talkPin);
    mute.raw = mute.down = !digitalRead(mutePin);
    // Receipt recovery needs only the network, even if the audio hardware failed.
    if (!removal.pending || trial) audioReady = setupAudio();
    if (audioReady || removal.pending) transport::begin(configured ? &profile : nullptr);
    else setState(State::Error);
}

void loop() {
    if (trial && millis() >= 8000) {
        upgrade::check(preferencesReady && audioReady && eyesReady.load());
        trial = false;
    }
    if (!removal.pending) controls();
    else if (dashboard && millis() - resetAt >= 5000) {
        resetAt = millis();
        char line[48];
        snprintf(line, sizeof(line), "wipe-confirm %s", removal.ticket);
        report(line);
    }
    transport::Packet packet;
    if (transport::receive(packet)) onPacket(packet);
    delay(1);
}
