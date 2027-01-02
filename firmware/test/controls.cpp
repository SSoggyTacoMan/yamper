// Compile directly with a host C++11 compiler. No Arduino SDK or board required.
#include "controls.h"
#include "provision.h"
#include "release.h"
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

struct TestStore {
    char data[33]{};
    bool writable = false;
    bool isKey(const char *) { return data[0] != 0; }
    size_t putBytes(const char *, const void *value, size_t n) {
        if (!writable || n != sizeof(data)) return 0;
        memcpy(data, value, n);
        return n;
    }
    size_t getBytes(const char *, void *value, size_t n) {
        if (n != sizeof(data)) return 0;
        memcpy(value, data, n);
        return n;
    }
};

void testWipe() {
    TestStore store;
    Wipe wipe;
    const char *ticket = "0123456789abcdef0123456789abcdef";
    assert(!wipe.confirm(store) && !wipe.request("short"));
    assert(wipe.request(ticket) && !wipe.acknowledged(ticket));
    assert(!wipe.confirm(store) && !wipe.acknowledged(ticket));
    store.writable = true;
    assert(wipe.confirm(store));
    Wipe reboot;
    reboot.restore(store);
    assert(reboot.pending && reboot.acknowledged(ticket));
    assert(!reboot.request("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"));
    assert(!reboot.acknowledged("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"));
    store.data[32] = '0';
    Wipe invalid;
    invalid.restore(store);
    assert(!invalid.pending && !invalid.acknowledged(ticket));
}

int main() {
    testWipe();
    Release release{"YAMPER2", 2, 1024, {}, 70, {}};
    assert(release.valid(1, 1024));
    assert(!release.valid(2, 1024) && !release.valid(0, 1023));
    release.signatureSize = 73;
    assert(!release.valid(1, 1024));
    release.signatureSize = 70;
    release.target[6] = '1';
    assert(!release.valid(1, 1024));

    Schedule agenda;
    assert(agenda.edit(1000, 0, "t5"));
    assert(agenda.edit(1000, 1, "a15"));
    assert(!agenda.edit(6000, 2, "-0"));  // Expiry wins over a late edit.
    assert(agenda.expire(6000));
    assert(!agenda.edit(6100, 2, "-0") && agenda.count == 1);
    assert(!agenda.edit(6100, 3, "-1") && !agenda.edit(6100, 3, "-00"));
    assert(agenda.edit(6100, 3, "-0") && !agenda.running());

    Controls rest;
    uint32_t last = UINT32_MAX - 500;
    rest.rest(last, true);
    rest.rest(last + 60000, false);
    assert(rest.contrast() == 10 && rest.brightness == 80 && !rest.asleep);
    rest.rest(last + 300000, false);
    assert(rest.asleep && rest.dismiss());
    rest.rest(last + 300001, true);
    assert(!rest.asleep && rest.contrast() == 80);
    assert(rest.adjust("idle_dim_seconds", 0) && rest.adjust("idle_sleep_seconds", 0));
    assert(!rest.adjust("idle_dim_seconds", -1) && !rest.adjust("idle_sleep_seconds", 86401));
    rest.rest(last + 800000, false);
    assert(!rest.asleep && !rest.dimmed);
    assert(rest.remote("asleep", 1, last) && rest.asleep);
    assert(!rest.canPrompt());
    assert(rest.remote("asleep", 0, last) && !rest.asleep);
    assert(rest.canPrompt());
    assert(!rest.remote("mic", 1, last) && !rest.remote("follow", 1, last));
    rest.mode = Controls::Erase;
    assert(!rest.canPrompt());
    assert(!rest.remote("hush", 1, last) && !rest.remote("asleep", 1, last));
    assert(rest.mode == Controls::Erase);
    rest.mode = Controls::Ring;
    assert(!rest.canPrompt());
    assert(!rest.remote("asleep", 1, last) && rest.mode == Controls::Ring);
    assert(rest.remote("hush", 1, last) && rest.mode == Controls::Normal);

    // Find rings the same chime and label path until a press or the cap.
    assert(rest.remote("find", 1, 4000) && rest.mode == Controls::Ring);
    assert(rest.ringing.kind == 'f' && !strcmp(rest.ringing.label, "OVER HERE!"));
    assert(rest.rangAt == 4000 && !rest.asleep);
    assert(rest.remote("find", 1, 4100));  // A second call while ringing is fine.
    rest.dial(4200, false, 1, true);
    assert(rest.mode == Controls::Ring);  // The dial cannot snooze a find.
    assert(rest.remote("hush", 1, 4300) && rest.mode == Controls::Normal);
    rest.asleep = true;
    assert(rest.remote("find", 1, 4400) && rest.mode == Controls::Ring && !rest.asleep);
    rest.tick(39000);  // The same 30-second cap as an alert.
    assert(rest.mode == Controls::Normal);
    assert(!rest.remote("pet", 0, 4500));
    assert(rest.remote("pet", 1, 4600) && rest.petAt == 4600);
    assert(rest.remote("cheer", 1, 4650) && rest.cheerAt == 4650);
    assert(!rest.remote("cheer", 0, 4651));
    rest.mode = Controls::Menu;
    assert(!rest.remote("find", 1, 4700) && !rest.remote("pet", 1, 4700));
    assert(!rest.remote("cheer", 1, 4700));
    assert(rest.mode == Controls::Menu);
    rest.mode = Controls::Normal;

    assert(printableSsid("Desk"));
    assert(printableSsid("12345678901234567890123456789012"));
    assert(!printableSsid(""));
    assert(!printableSsid("123456789012345678901234567890123"));
    assert(!printableSsid("Desk\n"));
    assert(!printableSsid("Caf\xc3\xa9"));

    NetworkProfile network{"Desk", "testtest", "bridge.test", "8765",
                           "01234567890123456789012345678901",
                           "-----BEGIN CERTIFICATE-----\nVGVzdA==\n-----END CERTIFICATE-----\n"};
    assert(network.valid());
    network.token[1] = ' ';
    assert(!network.valid());
    network.token[1] = '1';
    strcpy(network.port, "65536");
    assert(!network.valid());
    strcpy(network.port, "65535");
    assert(network.valid());
    network.host[253] = 'x';
    assert(!network.valid());

    Controls labels;
    labels.ringing.kind = 't';
    assert(!strcmp(labels.ringLabel(), "TIME UP!"));
    labels.ringing.kind = 'a';
    assert(!strcmp(labels.ringLabel(), "WAKE UP!"));
    strcpy(labels.ringing.label, "tea");
    assert(!strcmp(labels.ringLabel(), "tea"));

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
    assert(c.mode == Controls::Menu);
    tap(c, 1750);
    assert(c.mode == Controls::SetTime && !c.muted);
    c.dial(1800, false, -1, true);
    assert(c.choice == 55 && c.volume == 55);
    tap(c, 1900);
    assert(c.remaining(1950) == 55 && c.mode == Controls::Normal);
    hold(c, 2000);
    tap(c, 2750);
    assert(c.mode == Controls::Cancel && c.dismiss());
    assert(c.remaining(3950) == 53);
    assert(!c.set(4000, 30));  // Don't overwrite a timer in progress.
    hold(c, 5000);
    tap(c, 5750);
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
    Controls revisions;
    for (int i = 0; i < 300; ++i) assert(revisions.sound(i % 2 ? 50 : 51, 0));
    assert(revisions.soundVersion == 300);
    assert(c.light(30) && !c.light(0) && !c.light(101) && c.brightness == 30);
    c.asleep = true;
    tap(c, 86437000);
    assert(!c.asleep && c.muted);
    c.asleep = true;
    assert(c.dismiss() && !c.asleep);
    assert(c.set(86438000, 5));
    c.asleep = true;
    assert(c.tick(86443000) && !c.asleep && c.mode == Controls::Ring);
    c.dismiss();

    Controls menu;
    hold(menu, 0);
    menu.dial(800, false, 1, true);
    tap(menu, 900);
    menu.dial(1000, false, 1, true);
    tap(menu, 1100);
    assert(menu.talkMode == Speech::Hold && !menu.followUps);
    menu.dial(1200, false, 1, true);
    tap(menu, 1300);
    menu.dial(1400, false, 1, true);
    assert(!menu.followUps);  // Explicit save required.
    tap(menu, 1500);
    assert(menu.followUps);
    reboot.restoreInput(menu.inputSettings());
    assert(reboot.followUps && reboot.talkMode == Speech::Hold);
    menu.dial(1600, false, 1, true);
    tap(menu, 1700);
    menu.dial(1800, false, -1, true);
    tap(menu, 1900);
    assert(menu.brightness == 75);

    // A snapshot crosses millis wrap, contains hex labels and is ordered
    // by deadline. Cancel both timers while retaining the alarm and reminder.
    Controls device;
    char wire[Schedule::wireSize];
    device.encode(start, wire);
    assert(!strcmp(wire, "-"));
    assert(device.parse(start, "r120:746561"));
    assert(device.parse(start, "t3600"));
    assert(device.parse(start, "t15:65676773"));
    assert(device.parse(start, "a60"));
    device.encode(start + 3000, wire);
    assert(!strcmp(wire, "t12:65676773,a57,r117:746561,t3597"));
    assert(!device.drop(16) && !device.drop(0));
    assert(device.drop(9));
    assert(device.count == 2 && device.remaining(start + 5000) == 55);
    assert(!device.parse(start, "r30") && !device.parse(start, "t0"));
    assert(!device.parse(start, "t1:00") && !device.parse(start, "t1:0"));
    assert(!device.parse(start, "r10:ff") && !device.parse(start, "t86401"));
    assert(!device.parse(start, "t12x") && !device.parse(start, "r1:"));
    assert(!device.parse(start, "x12") && !device.parse(start, "t999999999999"));
    const uint32_t epoch = 1800000000;
    auto saved = device.snapshot(start, epoch);
    Controls restored;
    restored.recover(100, epoch + 75, saved);
    assert(restored.tick(100) && restored.ringing.kind == 'a');
    assert(!restored.tick(200));
    restored.dial(250, false, 1, true);  // snooze for five minutes
    assert(restored.mode == Controls::Normal && restored.count == 2);
    assert(restored.tick(45100) && !strcmp(restored.ringing.label, "tea"));
    assert(restored.dismiss());
    assert(restored.tick(300250) && restored.ringing.kind == 'a');
    assert(!restored.running());
    Controls stale;
    stale.recover(100, epoch + 4000, saved);
    assert(!stale.running());
    saved.entries[0].label[Schedule::labelSize] = 'x';
    saved.entries[1].kind = '?';
    stale.recover(100, epoch, saved);
    assert(!stale.running());
    for (int i = 0; i < Schedule::capacity; ++i)
        assert(stale.add(start, 86400, 'r', "123456789012345678901234567890"));
    assert(!stale.add(start, 1));
    stale.encode(start, wire);
    assert(strlen(wire) == Schedule::wireSize - 2);
    assert(stale.drop(255) && !stale.running());

    Controls pairing;
    pairing.mode = Controls::Menu;
    pairing.item = Controls::Pair;
    tap(pairing, 100);
    assert(pairing.mode == Controls::Pairing && !pairing.tick(20000));
    assert(pairing.dismiss());
    pairing.wipeRequested = true;
    pairing.mode = Controls::Menu;
    tap(pairing, 21000);
    assert(pairing.mode == Controls::Erase);
    tap(pairing, 22000);
    assert(!pairing.eraseConfirmed);
    pairing.mode = Controls::Menu;
    tap(pairing, 23000);
    pairing.dial(24000, true, 0, true);
    pairing.dial(26499, true, 0, true);
    assert(!pairing.eraseConfirmed);
    pairing.dial(26500, true, 0, true);
    assert(pairing.eraseConfirmed);
    assert(!pairing.adjust("follow", 1) && !pairing.adjust("mic", 1));
    assert(!pairing.adjust("volume", 105) && !pairing.adjust("muted", 2));
    assert(pairing.adjust("volume", 80) && pairing.volume == 80);
    assert(pairing.adjust("muted", 1) && pairing.muted);
    assert(pairing.adjust("brightness", 20) && pairing.brightness == 20);

    Speech speech;
    speech.begin(0, Speech::Auto, false, false);
    assert(speech.poll(150, false, false) == Speech::Continue);
    assert(speech.poll(6000, false, false) == Speech::Cancel);
    speech.begin(0, Speech::Auto, false, false);
    assert(speech.poll(350, false, false) == Speech::Send);
    speech.begin(0, Speech::Hold, false, false);
    assert(speech.poll(200, false, false) == Speech::Send);
    speech.begin(0, Speech::Auto, true, false);
    assert(speech.poll(175, false, false) == Speech::Cancel);
    speech.begin(0, Speech::Toggle, false, false);
    assert(speech.poll(400, false, false) == Speech::Continue);
    assert(speech.poll(450, true, true) == Speech::Cancel);
    speech.begin(0, Speech::Hold, false, true);
    for (int i = 0; i < Speech::rate; ++i) speech.feed(700);  // DC offset.
    assert(!speech.heard && speech.available() == 0 && !speech.overflowed());
    for (int i = 0; i < 2 * Speech::window; ++i) speech.feed(i % 2 ? 1500 : -1500);
    assert(speech.heard && speech.available() == Speech::capacity);
    for (int i = 0; i < Speech::window; ++i) assert(speech.pop() == 700);
    assert(speech.pop() == -1500);
    for (int i = 0; i < 12 * Speech::window; ++i) speech.feed(0);
    assert(speech.poll(2400, false, false) == Speech::Send);
    speech.clear();
    assert(!speech.available());
    speech.begin(0, Speech::Auto, false, true);
    assert(speech.poll(8000, false, false) == Speech::Cancel);
    speech.begin(0, Speech::Toggle, false, false);
    for (int i = 0; i < Speech::rate * 4; ++i) speech.feed(i % 2 ? 1100 : -1100);
    assert(speech.heard && speech.poll(4000, false, false) == Speech::Continue);
    assert(speech.poll(4010, true, true) == Speech::Send);

    Speech upload;
    upload.begin(0, Speech::Hold, false, false);
    for (int i = 0; i < Speech::capacity; ++i) upload.feed(i + 1);
    assert(!upload.overflowed() && upload.available() == Speech::capacity);
    upload.feed(9999);
    assert(upload.overflowed() && upload.available() == Speech::capacity);
    for (int i = 0; i < Speech::capacity; ++i) assert(upload.pop() == i + 1);
    upload.clear();
    assert(!upload.overflowed() && !upload.available());

    FollowUps follow;
    for (int i = 0; i < FollowUps::limit; ++i) {
        follow.offered = true;
        assert(!follow.ready(0, false));
        follow.idle(100);
        assert(!follow.ready(549, true));
        assert(follow.ready(550, true));
    }
    follow.offered = true;
    follow.idle(100);
    assert(!follow.ready(550, true));
    follow.manual();
    follow.offered = true;
    follow.idle(100);
    assert(!follow.ready(550, false) && !follow.ready(551, true));
}
