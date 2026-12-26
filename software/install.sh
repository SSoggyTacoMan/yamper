#!/usr/bin/env bash
# Sets up everything Yamper needs on Raspberry Pi OS Lite (64-bit).
#
#   ~/yamper/software/install.sh               everything
#   ~/yamper/software/install.sh --no-pisugar  without the battery software
#
# It is safe to run again: it only changes what is different, and never touches your
# software/.env. Run it again after an update that says so.
set -euo pipefail

ROOT="${YAMPER_INSTALL_ROOT:-}" # only for the tests
SOFTWARE="$(cd "$(dirname "$0")" && pwd)"
EXPECTED="/home/pi/yamper/software"
PISUGAR=yes

for option in "$@"; do
  case "$option" in
    --no-pisugar) PISUGAR=no ;;
    *) sed -n '2,9s/^# \{0,1\}//p' "$0"; exit 2 ;;
  esac
done

say() { printf '\n== %s\n' "$*"; }
fail() { printf 'STOP: %s\n' "$*" >&2; exit 1; }

# Copy a system file as root, but only when it changed.
install_file() { # source target mode
  if ! sudo cmp -s "$1" "$ROOT$2"; then
    sudo install -D -o root -g root -m "$3" "$1" "$ROOT$2"
    echo "installed $2"
  fi
}

[ "$(id -un)" = pi ] || fail "run this as the user pi, without sudo. The service runs as pi."
[ -n "$ROOT" ] || [ "$SOFTWARE" = "$EXPECTED" ] || fail "Yamper must be in $EXPECTED, not $SOFTWARE."

say "Programs"
sudo apt-get update
sudo apt-get install -y \
  python3-venv python3-dev build-essential libopenblas-dev libasound2-dev portaudio19-dev \
  alsa-utils i2c-tools ffmpeg flac espeak-ng dnsmasq-base netcat-openbsd curl wget git

say "Screens and sound"
sudo raspi-config nonint do_i2c 0
CONFIG="$ROOT/boot/firmware/config.txt"
[ -f "$CONFIG" ] || fail "$CONFIG is missing. Is this Raspberry Pi OS Bookworm or newer?"
add_overlay() { # what line
  if ! grep -qxF "$2" "$CONFIG"; then
    # [all] first: the file can end inside a section for another model.
    printf '\n[all]\n# Yamper: %s\n%s\n' "$1" "$2" | sudo tee -a "$CONFIG" >/dev/null
    echo "added $2"
  fi
}
add_overlay "INMP441 microphone and MAX98357A amplifier" "dtoverlay=googlevoicehat-soundcard"
# The kernel counts the clicks of the dial. Key code 256 (BTN_0) means nothing to Linux itself.
add_overlay "turning the dial" "dtoverlay=rotary-encoder,pin_a=5,pin_b=6,relative_axis=1"
add_overlay "pressing the dial" "dtoverlay=gpio-key,gpio=13,active_low=1,gpio_pull=up,keycode=256"
install_file "$SOFTWARE/alsa/asound.conf" /etc/asound.conf 0644
sudo usermod -aG audio,gpio,i2c,input pi

say "Python packages (takes about 10 minutes the first time)"
[ -x "$SOFTWARE/.venv/bin/python3" ] || python3 -m venv "$SOFTWARE/.venv"
"$SOFTWARE/.venv/bin/python3" -m pip install --quiet \
  -r "$SOFTWARE/requirements.txt" -r "$SOFTWARE/requirements-hw.txt"

if [ ! -f "$SOFTWARE/.env" ]; then
  cp "$SOFTWARE/.env.example" "$SOFTWARE/.env"
  echo "made software/.env; connect a brain on the website, or add a key there"
fi
chmod 600 "$SOFTWARE/.env"

say "Permissions and autostart"
sudo visudo -cqf "$SOFTWARE/systemd/yamper-shutdown.sudoers" || fail "the sudoers file is broken"
install_file "$SOFTWARE/systemd/yamper-shutdown.sudoers" /etc/sudoers.d/yamper-shutdown 0440
install_file "$SOFTWARE/polkit/50-yamper-networkmanager.rules" \
  /etc/polkit-1/rules.d/50-yamper-networkmanager.rules 0644
install_file "$SOFTWARE/dnsmasq/yamper-setup.conf" \
  /etc/NetworkManager/dnsmasq-shared.d/yamper-setup.conf 0644
install_file "$SOFTWARE/systemd/yamper.service" /etc/systemd/system/yamper.service 0644
install_file "$SOFTWARE/systemd/yamper-journal.conf" /etc/systemd/journald.conf.d/yamper.conf 0644
sudo systemctl daemon-reload
sudo systemctl restart systemd-journald
sudo systemctl enable yamper

ask_pisugar() { echo "$1" | nc -q 1 127.0.0.1 8423; }

if [ "$PISUGAR" = yes ]; then
  say "Battery"
  if ! command -v pisugar-server >/dev/null; then
    script="$(mktemp)"
    wget -qO "$script" https://cdn.pisugar.com/release/pisugar-power-manager.sh
    sudo bash "$script" --non-interactive --model 'PiSugar 3'
    rm -f "$script"
  fi
  # The battery service runs as root, and by default anyone on the network may tell it
  # which commands to run. Yamper only needs it on this device.
  sudo sed -i.bak 's/0\.0\.0\.0:/127.0.0.1:/g' "$ROOT/etc/default/pisugar-server"
  sudo systemctl restart pisugar-server
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    ask_pisugar "get model" >/dev/null 2>&1 && break
    sleep 1
  done
  # Without this the power button on the back cuts the power while Linux is writing.
  ask_pisugar "set_soft_poweroff_shell shutdown -h now" || fail "the battery service does not answer"
  ask_pisugar "set_soft_poweroff true"
  # A safety net below Yamper's own 5 percent, for when Yamper is not running.
  ask_pisugar "set_safe_shutdown_level 3"
  ask_pisugar "set_safe_shutdown_delay 30"
fi

say "Done"
echo "Restart with: sudo reboot"
echo "Then check everything with: cd $SOFTWARE && .venv/bin/python3 tools/self_test.py"
