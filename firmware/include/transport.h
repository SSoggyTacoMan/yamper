#pragma once

#include <Arduino.h>
#include "provision.h"

namespace transport {
struct Packet {
    enum Kind { Text, Audio, Lost } kind;
    size_t size;
    uint8_t data[644];
};
void begin(const NetworkProfile *profile);
bool removable();
String ssid();
bool audioSpace();
bool send(const Packet &packet);
bool receive(Packet &packet);
}  // namespace transport
