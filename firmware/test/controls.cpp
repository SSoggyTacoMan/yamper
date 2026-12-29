// Compile directly with a host C++11 compiler. No Arduino SDK or board required.
#include "controls.h"
#include <cassert>

void tap(Controls &c, uint32_t now) {
    c.dial(now, true, 0, true);
    c.dial(now + 50, false, 0, true);
}

void hold(Controls &c, uint32_t now) {
    c.dial(now, true, 0, true);
    c.dial(now + 699, true, 0, true);
    assert(c.mode == Controls::Normal);
    c.dial(now + 700, true, 0, true);
    c.dial(now + 750, false, 0, true);
}

int main() {
    Controls c;
    c.dial(0, false, 1, true);
    tap(c, 10);
    assert(c.volume == 55 && c.muted);
    Controls reboot;
    reboot.restore(c.settings());
    assert(reboot.volume == 55 && reboot.muted);
    reboot.restore(255);
    assert(reboot.volume == 55 && reboot.muted);
    tap(c, 100);

    // Start, preview cancellation, then back out with the talk button.
    hold(c, 1000);
    assert(c.mode == Controls::SetTime && !c.muted);
    c.dial(1800, false, -1, true);
    assert(c.choice == 55 && c.volume == 55);
    tap(c, 1900);
    assert(c.remaining(1950) == 55 && c.mode == Controls::Normal);
    hold(c, 2000);
    assert(c.mode == Controls::Cancel && c.dismiss());
    assert(c.remaining(3950) == 53);
    assert(!c.set(4000, 30));  // Don't overwrite a timer in progress.
    hold(c, 5000);
    tap(c, 6000);
    assert(!c.running() && !c.muted);

    // A held and rotated dial must not also tap on release.
    c.dial(6200, true, 1, true);
    c.dial(7200, true, 0, true);
    c.dial(7300, false, 0, true);
    assert(c.mode == Controls::Normal && !c.muted && c.volume == 60);
    hold(c, 8000);
    c.tick(18700);
    assert(c.mode == Controls::Normal && !c.running());

    // millis() wraps during a running timer. Alert fires once and can be
    // dismissed with either button, without also toggling mute.
    uint32_t start = UINT32_MAX - 1000;
    assert(c.set(start, 2));
    assert(!c.tick(start + 1999));
    assert(c.remaining(start + 1999) == 1);
    assert(c.tick(start + 2000));
    assert(!c.tick(start + 2001));
    assert(c.mode == Controls::Ring && !c.running());
    assert(c.dismiss());
    c.tick(start + 3000);
    assert(c.mode == Controls::Normal);
    assert(c.set(4000, 1));
    c.tick(5000);
    tap(c, 5010);
    assert(c.mode == Controls::Normal && !c.muted);

    assert(!c.set(6000, -1) && !c.set(6000, 86401));
    assert(c.set(6000, 86400));
    c.tick(86406000);
    assert(c.mode == Controls::Ring);
    c.tick(86436000);
    assert(c.mode == Controls::Normal && !c.running());

    assert(c.sound(65, 1) && c.volume == 65 && c.muted);
    assert(!c.sound(101, 0) && !c.sound(-1, 0) && !c.sound(50, 2));
    assert(c.volume == 65 && c.muted);
    assert(c.light(30) && !c.light(0) && !c.light(101) && c.brightness == 30);
    c.asleep = true;
    tap(c, 86437000);
    assert(!c.asleep && c.muted);
    c.asleep = true;
    assert(c.dismiss() && !c.asleep);
    assert(c.set(86438000, 5));
    c.asleep = true;
    assert(c.tick(86443000) && !c.asleep && c.mode == Controls::Ring);
}
