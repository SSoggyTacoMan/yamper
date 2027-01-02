#pragma once

#include <stdint.h>
#include <stdio.h>
#include <string.h>

// The bridge receives a sorted snapshot, then returns one add or a removal
// mask in that same order. Expiry interrupts the turn, invalidating its mask.
class Schedule {
public:
    static constexpr int limit = 86400, capacity = 8, labelSize = 30;
    struct Entry {
        uint32_t due;
        char kind, label[labelSize + 1];
    };
    struct Snapshot {
        Entry entries[capacity];
    };

    int count = 0;
    bool dirty = false;
    uint32_t revision = 0;
    Entry ringing{};

    bool running() const { return count > 0; }
    int remaining(uint32_t now, int i = 0) const {
        if (i < 0 || i >= count) return 0;
        int32_t ms = entries[i].due - now;
        return ms > 0 ? (ms + 999) / 1000 : 0;
    }

    bool add(uint32_t now, int seconds, char kind = 't', const char *label = "") {
        if (count >= capacity || seconds <= 0 || seconds > limit ||
            !valid(kind, label)) return false;
        Entry entry{};
        entry.due = now + seconds * 1000u;
        entry.kind = kind;
        strcpy(entry.label, label);
        insert(entry);
        return true;
    }

    bool drop(int mask) {
        if (mask <= 0 || mask >= (1 << count)) return false;
        int kept = 0;
        for (int i = 0; i < count; ++i)
            if (!(mask & (1 << i))) entries[kept++] = entries[i];
        count = kept;
        ++revision;
        dirty = true;
        return true;
    }

    bool expire(uint32_t now) {
        if (!running() || remaining(now)) return false;
        ringing = entries[0];
        return drop(1);
    }

    // A dashboard index belongs to exactly one ordered snapshot.
    bool edit(uint32_t now, uint32_t expected, const char *operation) {
        if (revision != expected || (running() && !remaining(now))) return false;
        if (*operation != '-') return parse(now, operation);
        if (!operation[1] || operation[2] || operation[1] < '0' || operation[1] >= '0' + count)
            return false;
        return drop(1 << (operation[1] - '0'));
    }

    // t60 or r120:746561. Hex keeps delimiters and whitespace out of labels.
    bool parse(uint32_t now, const char *value) {
        char kind = *value++;
        if (!kind || *value < '1' || *value > '9') return false;
        int seconds = 0;
        while (*value >= '0' && *value <= '9') {
            seconds = seconds * 10 + *value++ - '0';
            if (seconds > limit) return false;
        }
        char label[labelSize + 1]{};
        if (*value) {
            if (*value++ != ':' || !*value) return false;
            for (int i = 0; *value; ++i) {
                if (i == labelSize || !value[1]) return false;
                int a = nibble(*value++), b = nibble(*value++);
                if (a < 0 || b < 0 || a * 16 + b < 32 || a * 16 + b > 126) return false;
                label[i] = char(a * 16 + b);
            }
        }
        return add(now, seconds, kind, label);
    }

    // 8 entries of at most 67 bytes plus separators and the terminator.
    static constexpr int wireSize = capacity * (8 + 2 * labelSize) + 1;
    void encode(uint32_t now, char (&out)[wireSize]) const {
        const char *hex = "0123456789abcdef";
        char *p = out;
        if (!count) *p++ = '-';
        for (int i = 0; i < count; ++i) {
            const Entry &e = entries[i];
            if (i) *p++ = ',';
            p += snprintf(p, 8, "%c%d", e.kind, remaining(now, i));
            if (*e.label) *p++ = ':';
            for (const char *s = e.label; *s; ++s) {
                *p++ = hex[*s >> 4];
                *p++ = hex[*s & 15];
            }
        }
        *p = 0;
    }

    // Flash stores epoch seconds. Running timers use only monotonic millis().
    Snapshot snapshot(uint32_t now, uint32_t epoch) const {
        Snapshot saved{};
        for (int i = 0; i < count; ++i) {
            saved.entries[i] = entries[i];
            saved.entries[i].due = epoch + remaining(now, i);
        }
        return saved;
    }

    void recover(uint32_t now, uint32_t epoch, const Snapshot &saved) {
        for (Entry e : saved.entries) {
            if (count == capacity) break;
            if (e.due < epoch - 3600 || e.due > epoch + limit ||
                e.label[labelSize] || !valid(e.kind, e.label)) continue;
            e.due = e.due <= epoch ? now : now + (e.due - epoch) * 1000u;
            insert(e);
        }
        dirty = true;  // Also forget stale or invalid entries.
    }

private:
    Entry entries[capacity]{};

    static int nibble(char c) {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        return -1;
    }

    static bool valid(char kind, const char *label) {
        if (kind != 'a' && kind != 't' && kind != 'r') return false;
        if (strlen(label) > labelSize || (kind == 'r' && !*label)) return false;
        for (; *label; ++label)
            if (*label < 32 || *label > 126) return false;
        return true;
    }

    void insert(Entry e) {
        int i = count++;
        while (i && int32_t(entries[i - 1].due - e.due) > 0) {
            entries[i] = entries[i - 1];
            --i;
        }
        entries[i] = e;
        ++revision;
        dirty = true;
    }
};
