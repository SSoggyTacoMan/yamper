#pragma once

namespace upgrade {
bool pending();
void check(bool healthy);
bool receive(int cancelPin, bool (*confirm)(), void (*writing)());
}  // namespace upgrade
