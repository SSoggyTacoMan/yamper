#pragma once

#include <stdint.h>
#include "speech.h"
#include "schedule.h"

// Pure device state. All durations use unsigned differences so millis() may wrap.
struct Controls : Schedule {
    enum Mode { Normal, SetTime, Cancel, Ring, Menu, Adjust, Pairing, Erase };
    enum Item { Timer, Talk, Follow, Eyes, Sleep, Pair, Exit, Items };
    Mode mode = Normal;
    Item item = Timer;
    Speech::Mode talkMode = Speech::Auto;
    bool followUps = false;
    bool wipeRequested = false, eraseConfirmed = false;
    int value = 0;
    int volume = 50;
    // Increases with every actual volume or mute change, so a delayed "sound"
    // response can be ignored even when the value returned to the earlier one.
    uint32_t soundVersion = 0;
    // Same guard for a delayed "light" answer from an older voice turn.
    uint32_t lightVersion = 0;
    int brightness = 80;
    bool muted = false;
    bool asleep = false;
    uint32_t dimSeconds = 60, sleepSeconds = 300;
    bool dimmed = false;
    int choice = 60;
    uint32_t rangAt = 0, petAt = 0, cheerAt = 0;

    bool set(uint32_t now, int seconds) {
        if (seconds && (running() || !add(now, seconds))) return false;
        if (!seconds) drop(1);
        mode = Normal;
        return true;
    }

    // Signal expiry once so the caller can interrupt recording or playback.
    bool tick(uint32_t now) {
        if (mode != Ring && expire(now)) {
            asleep = false;
            mode = Ring;
            rangAt = now;
            return true;
        } else if (mode == Ring && now - rangAt >= 30000) {
            mode = Normal;
        } else if (editing() && now - interacted >= (mode == Pairing ? 600000u : 10000u)) {
            mode = Normal;
        }
        return false;
    }

    const char *ringLabel() const {
        if (*ringing.label) return ringing.label;
        return ringing.kind == 'a' ? "WAKE UP!" : "TIME UP!";
    }

    bool editing() const { return mode != Normal && mode != Ring; }
    bool canPrompt() const { return mode == Normal && !asleep && !wipeRequested; }

    void rest(uint32_t now, bool busy) {
        if (busy || mode != Normal || asleep) activeAt = now;
        uint32_t idle = (now - activeAt) / 1000;
        if (sleepSeconds && idle >= sleepSeconds) asleep = true;
        dimmed = !asleep && dimSeconds && idle >= dimSeconds;
    }

    int contrast() const { return dimmed && brightness > 10 ? 10 : brightness; }

    bool remote(const char *key, int level, uint32_t now) {
        if (editing() || wipeRequested) return false;
        if (!strcmp(key, "hush") && level == 1) {
            if (mode == Ring) dismiss();
            return true;
        }
        if (!strcmp(key, "asleep") && mode == Normal && (level == 0 || level == 1)) {
            asleep = level;
            return true;
        }
        if (!strcmp(key, "find") && level == 1) {
            if (mode != Normal && mode != Ring) return false;
            if (mode == Normal) {
                mode = Ring;
                rangAt = now;
                asleep = false;
                Entry here{};
                here.kind = 'f';
                strcpy(here.label, "OVER HERE!");
                ringing = here;
            }
            return true;
        }
        // Love eyes for a few seconds; the face task times the window.
        if (!strcmp(key, "pet") && level == 1 && mode == Normal) {
            petAt = now;
            return true;
        }
        // Excited eyes and a two-tone chirp; the face task times the window.
        if (!strcmp(key, "cheer") && level == 1 && mode == Normal) {
            cheerAt = now;
            return true;
        }
        return false;
    }

    uint8_t inputSettings() const { return int(talkMode) | (followUps ? 4 : 0); }
    void restoreInput(uint8_t input) {
        if (input <= 6 && (input & 3) <= Speech::Toggle) {
            talkMode = Speech::Mode(input & 3);
            followUps = input & 4;
        }
    }

    void select(uint32_t now) {
        interacted = now;
        if (mode == Pairing || mode == Erase) {
            mode = Normal;
        } else if (mode == SetTime || mode == Cancel) {
            set(now, mode == Cancel ? 0 : choice);
        } else if (mode == Adjust) {
            if (item == Talk) talkMode = Speech::Mode(value);
            if (item == Follow) followUps = value != 0;
            if (item == Eyes) light(value);
            mode = Menu;
        } else if (item == Timer) {
            mode = running() ? Cancel : SetTime;
        } else if (item == Pair) {
            mode = wipeRequested ? Erase : Pairing;
        } else if (item == Exit || item == Sleep) {
            asleep = item == Sleep;
            mode = Normal;
        } else {
            value = item == Eyes ? brightness : item == Follow ? int(followUps) : int(talkMode);
            mode = Adjust;
        }
    }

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
            // A press is an interaction too, or a menu could time out mid-tap
            // and the release would toggle mute instead of selecting.
            if (editing()) interacted = now;
            handled = (mode == Ring || asleep);
            if (handled) dismiss();
        }
        if (mode == Ring && step && !down) {
            wasDown = false;
            if (add(now, 300, ringing.kind, ringing.label)) mode = Normal;
            return;
        }
        if (step && mode != Ring && !asleep) {
            if (down) handled = true;
            if (mode == Menu) {
                item = Item((int(item) + step + Items) % Items);
                interacted = now;
            } else if (mode == Adjust) {
                if (item == Eyes) {
                    value += 5 * step;
                    if (value < 5) value = 5;
                    if (value > 100) value = 100;
                } else {
                    int options = item == Talk ? 3 : 2;
                    value = (value + step + options) % options;
                }
                interacted = now;
            } else if (mode == SetTime) {
                int unit = choice - (step < 0 ? 1 : 0);
                choice += step * (unit < 60 ? 5 : unit < 3600 ? 60 : 300);
                if (choice < 5) choice = 5;
                if (choice > limit) choice = limit;
                interacted = now;
            } else if (mode == Normal) {
                int adjusted = volume + step * 5;
                if (adjusted < 0) adjusted = 0;
                if (adjusted > 100) adjusted = 100;
                if (adjusted != volume) ++soundVersion;
                volume = adjusted;
            }
        }
        if (down && !handled && mode == Erase && wipeRequested) {
            if (now - pressed >= 2500) {
                eraseConfirmed = true;
                handled = true;
                mode = Normal;
            }
        } else if (down && !handled && now - pressed >= 700) {
            handled = true;
            if (canEdit && mode == Normal) {
                mode = Menu;
                item = Timer;
                interacted = now;
            }
        }
        if (!down && wasDown && !handled) {
            if (editing()) select(now);
            else if (!dismiss()) { muted = !muted; ++soundVersion; }
        }
        wasDown = down;
    }

    uint8_t settings() const { return volume | (muted ? 128 : 0); }
    bool sound(int percent, int mute) {
        if (percent < 0 || percent > 100 || (mute != 0 && mute != 1)) return false;
        if (percent != volume || mute != muted) ++soundVersion;
        volume = percent;
        muted = mute;
        return true;
    }

    bool adjust(const char *key, int level) {
        if (!strcmp(key, "volume")) return sound(level, muted);
        if (!strcmp(key, "muted")) return sound(volume, level);
        if (!strcmp(key, "brightness")) return light(level);
        if (level < 0 || level > 86400) return false;
        if (!strcmp(key, "idle_dim_seconds")) dimSeconds = level;
        else if (!strcmp(key, "idle_sleep_seconds")) sleepSeconds = level;
        else return false;
        return true;
    }

    bool light(int percent) {
        if (percent < 1 || percent > 100) return false;
        if (percent != brightness) ++lightVersion;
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
    uint32_t interacted = 0, pressed = 0, activeAt = 0;
    bool wasDown = false, handled = false;
};
