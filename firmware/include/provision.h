#pragma once

#include <stdlib.h>
#include <string.h>

// The dashboard protocol accepts printable ASCII SSIDs only. Valid WiFi names
// outside that set stay connected but are omitted from the optional name report.
inline bool printableSsid(const char *value) {
    size_t length = strlen(value);
    if (!length || length > 32) return false;
    for (size_t i = 0; i < length; ++i) {
        unsigned char c = value[i];
        if (c < 32 || c > 126) return false;
    }
    return true;
}

// Six NUL-padded fields, mirrored by v2/provision.py. One NVS blob keeps a
// partial transfer or a failed validation from mixing old and new credentials.
struct NetworkProfile {
    char ssid[33], password[64], host[254], port[6], token[129], ca[3073];

    bool valid() const {
        if (!field(ssid) || !field(password) || !field(host) || !field(port) ||
            !field(token) || !field(ca) || !*ssid || !*host || strlen(token) < 32 ||
            (*password && strlen(password) < 8)) return false;
        for (const char *p = token; *p; ++p)
            if (!safe(*p) && *p != '_') return false;
        for (const char *p = host; *p; ++p)
            if (!safe(*p) && *p != '.') return false;
        for (const char *p = port; *p; ++p)
            if (*p < '0' || *p > '9') return false;
        return atoi(port) > 0 && atoi(port) <= 65535 &&
               !strncmp(ca, "-----BEGIN CERTIFICATE-----", 27) &&
               strstr(ca, "-----END CERTIFICATE-----") && !strstr(ca, "PRIVATE KEY");
    }

private:
    template <size_t N> static bool field(const char (&value)[N]) {
        if (value[N - 1]) return false;
        for (size_t i = strlen(value); i < N; ++i)
            if (value[i]) return false;
        return true;
    }

    static bool safe(char c) {
        return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
               (c >= '0' && c <= '9') || c == '-';
    }
};

static_assert(sizeof(NetworkProfile) == 3559, "USB setup packet size");

// Only the dial hold may persist a ticket. A request alone never authorizes clear().
struct Wipe {
    char ticket[33]{};
    bool pending = false;

    bool request(const char *value) {
        if (pending || strlen(value) != 32 || strspn(value, "0123456789abcdef") != 32)
            return false;
        strcpy(ticket, value);
        return true;
    }

    template <class Store> bool confirm(Store &store) {
        if (pending || !ticket[0]) return false;
        pending = store.putBytes("wipe", ticket, sizeof(ticket)) == sizeof(ticket);
        return pending;
    }

    template <class Store> void restore(Store &store) {
        char saved[sizeof(ticket)]{};
        pending = store.isKey("wipe") &&
                  store.getBytes("wipe", saved, sizeof(saved)) == sizeof(saved) &&
                  !saved[32] && request(saved);
    }

    bool acknowledged(const char *value) const {
        return pending && !strcmp(ticket, value);
    }
};
