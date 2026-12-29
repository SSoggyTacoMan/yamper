#pragma once

#include <stdint.h>

// Pure device state. All durations use unsigned differences so millis() may wrap.
struct Controls {
    static constexpr int limit = 24 * 3600;
    enum Mode { Normal, SetTime, Cancel, Ring };
    Mode mode = Normal;
    int volume = 50;
    int brightness = 80;
    bool muted = false;
    bool asleep = false;
    int choice = 60;
    uint32_t rangAt = 0;

    int remaining(uint32_t now) const {
        uint32_t elapsed = (now - started) / 1000;
        return elapsed >= duration ? 0 : duration - elapsed;
    }

    bool running() const { return duration != 0; }

    bool set(uint32_t now, int seconds) {
        if (seconds < 0 || seconds > limit || (seconds && running())) return false;
        duration = seconds;
        started = now;
        mode = Normal;
        return true;
    }

    // Signal expiry once so the caller can interrupt recording or playback.
    bool tick(uint32_t now) {
        if (running() && !remaining(now)) {
            asleep = false;
            duration = 0;
            mode = Ring;
            rangAt = now;
            return true;
        } else if (mode == Ring && now - rangAt >= 30000) {
            mode = Normal;
        } else if (editing() && now - interacted >= 10000) {
            mode = Normal;
        }
        return false;
    }

    bool editing() const { return mode == SetTime || mode == Cancel; }

    // Consume a talk press used to dismiss the timer. Never open the mic for it.
    bool dismiss() {
        if (asleep) {
            asleep = false;
            return true;
        }
        if (mode == Normal) return false;
        mode = Normal;
        return true;
    }

    void dial(uint32_t now, bool down, int step, bool canEdit) {
        if (down && !wasDown) {
            pressed = now;
            handled = (mode == Ring || asleep);
            if (handled) dismiss();
        }
        if (step && mode != Ring && !asleep) {
            if (down) handled = true;
            if (mode == SetTime) {
                int unit = choice - (step < 0 ? 1 : 0);
                choice += step * (unit < 60 ? 5 : unit < 3600 ? 60 : 300);
                if (choice < 5) choice = 5;
                if (choice > limit) choice = limit;
                interacted = now;
            } else if (mode == Normal) {
                volume += step * 5;
                if (volume < 0) volume = 0;
                if (volume > 100) volume = 100;
            }
        }
        if (down && !handled && now - pressed >= 700) {
            handled = true;
            if (canEdit && mode == Normal) {
                mode = running() ? Cancel : SetTime;
                interacted = now;
            }
        }
        if (!down && wasDown && !handled) {
            if (editing()) set(now, mode == Cancel ? 0 : choice);
            else if (!dismiss()) muted = !muted;
        }
        wasDown = down;
    }

    uint8_t settings() const { return volume | (muted ? 128 : 0); }
    bool sound(int percent, int mute) {
        if (percent < 0 || percent > 100 || (mute != 0 && mute != 1)) return false;
        volume = percent;
        muted = mute;
        return true;
    }

    bool light(int percent) {
        if (percent < 1 || percent > 100) return false;
        brightness = percent;
        return true;
    }
    void restore(uint8_t value) {
        if ((value & 127) <= 100) {
            volume = value & 127;
            muted = (value & 128) != 0;
        }
    }

private:
    uint32_t started = 0, duration = 0, interacted = 0, pressed = 0;
    bool wasDown = false, handled = false;
};
