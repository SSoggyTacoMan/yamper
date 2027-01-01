#pragma once

#include <stdint.h>

// Audio stays on the board until the follow-up gate opens. The pre-roll
// retains the first syllable while two consecutive windows confirm speech.
class Speech {
public:
    enum Mode { Auto, Hold, Toggle };
    enum Action { Continue, Send, Cancel };
    static constexpr int rate = 16000;
    static constexpr int window = rate / 10;
    static constexpr int capacity = window * 3;
    Mode mode = Auto;
    bool follow = false;
    bool heard = false;

    void begin(uint32_t now, Mode selected, bool interrupt, bool automatic) {
        mode = selected;
        follow = automatic;
        interrupted = interrupt;
        handsFree = automatic;
        started = now;
        heard = false;
        overflow = false;
        write = queued = quiet = voiced = count = frames = 0;
        sum = squares = 0;
    }

    Action poll(uint32_t now, bool down, bool press) {
        const uint32_t elapsed = now - started;
        if (handsFree && press) return heard ? Send : Cancel;
        if (!handsFree && !down) {
            if (interrupted && elapsed < 350) return Cancel;
            if (mode == Hold || (mode == Auto && elapsed >= 350)) return Send;
            handsFree = true;
        }
        if (elapsed >= 15000) return heard || !handsFree ? Send : Cancel;
        if (!handsFree) return Continue;
        if (!heard && elapsed >= (follow ? 8000u : 6000u)) return Cancel;
        if (heard && quiet >= 12) return Send;
        return Continue;
    }

    void feed(int16_t sample) {
        // Pre-roll may overwrite old audio until the follow-up gate opens.
        // After that, every queued sample is unsent: never silently replace it.
        if ((follow && !heard) || queued < capacity) {
            buffer[write] = sample;
            write = (write + 1) % capacity;
            if (queued < capacity) ++queued;
        } else {
            overflow = true;
        }
        sum += sample;
        squares += int32_t(sample) * sample;
        if (++count < window) return;

        // Mean-free RMS squared, with a two-second rolling noise floor as in V1.
        int64_t power = (squares * window - sum * sum) / (window * window);
        recent[frames % 20] = power;
        ++frames;
        int64_t floor = power;
        for (int i = 0; i < frames && i < 20; ++i)
            if (recent[i] < floor) floor = recent[i];
        if (!heard) {
            bool loud = power > 400 * 400 && (frames < 5 || power * 4 > floor * 25);
            voiced = loud ? voiced + 1 : 0;
            heard = (voiced >= 2);
            if (heard) background = frames < 5 ? 0 : floor;
        } else {
            // Freeze the estimate during speech. A long vowel must not become
            // the new background and stop a turn while the user is talking.
            quiet = power > 240 * 240 && power * 100 > background * 324 ? 0 : quiet + 1;
        }
        sum = squares = count = 0;
    }

    int available() const { return follow && !heard ? 0 : queued; }
    bool overflowed() const { return overflow; }
    int16_t pop() {
        int position = (write + capacity - queued) % capacity;
        --queued;
        return buffer[position];
    }
    void clear() {
        write = queued = 0;
        overflow = false;
        for (auto &value : buffer) value = 0;
    }

private:
    uint32_t started = 0;
    bool interrupted = false, handsFree = false, overflow = false;
    int16_t buffer[capacity]{};
    int write = 0, queued = 0, count = 0, frames = 0, voiced = 0, quiet = 0;
    int64_t sum = 0, squares = 0, background = 0, recent[20]{};
};

// Follow-ups are enabled at the dial, never by the network. Only a reply
// to this device's own speech can open the next short listening window.
struct FollowUps {
    static constexpr int limit = 6;
    int used = 0;
    bool offered = false, waiting = false;
    uint32_t finished = 0;

    void stop() { offered = waiting = false; }
    void manual() { stop(); used = 0; }
    void idle(uint32_t now) {
        waiting = offered && used < limit;
        offered = false;
        finished = now;
    }
    bool ready(uint32_t now, bool allowed) {
        if (!waiting) return false;
        if (!allowed) stop();
        if (!waiting || now - finished < 450) return false;
        waiting = false;
        ++used;
        return true;
    }
};
