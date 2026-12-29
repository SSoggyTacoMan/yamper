#pragma once

#include <stdlib.h>
#include <string.h>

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
