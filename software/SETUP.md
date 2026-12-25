# Rebuilding the device

Inventory taken from the Pi on 2026-12-24. These steps have not been tested on a fresh Pi.

## Base system
- Raspberry Pi OS (Debian 13 "trixie"), Python 3.13.5
- Python: Pillow 11.1.0, gpiozero 2.0.1, lgpio 0.2.2.0, rpi-lgpio 0.6, spidev 3.6, numpy 2.2.4
- Programs: mpg123, amixer (alsa-utils), mpv, ffmpeg/ffplay, nmcli (NetworkManager), cloudflared
- Audio HAT driver: https://github.com/waveshare/WM8960-Audio-HAT

## /boot/firmware/config.txt
    dtparam=i2c_arm=on
    dtparam=i2s=on
    dtparam=spi=on
    dtparam=audio=on
    dtoverlay=i2s-mmap
    dtoverlay=wm8960-soundcard

## File layout
The Pi runs as user `rcd_admin`. The contents of `software/` sit flat in `/home/rcd_admin/`.
Two exceptions:
- `software/vendor/LCD_Module_RPI_code/` goes to `/home/rcd_admin/LCD_Module_RPI_code/`
- `software/fonts/Inter.ttf` goes to `/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python/Font/`

Episode audio (about 2.6 GB) is not in the repo. It lives in `/home/rcd_admin/audio/`.

## Services
Copy the `.service` files to `/etc/systemd/system/` and enable them.
- The mirror server binds port 80 and needs
  `sudo setcap 'cap_net_bind_service=+ep' /usr/bin/python3.13`
- Warning: `mach1-mirror-server.service` serves the whole home folder over HTTP to the local network.

## Permissions (not copied: protected on the Pi)
- `/etc/sudoers.d/mach1-podcast-feed`: passwordless `systemctl start|stop|restart mach1-podcast-feed.service` for `rcd_admin`
- `/etc/polkit-1/rules.d/50-rcd-netmanager.rules`: lets `rcd_admin` perform NetworkManager actions (used by `wifi_setup.py`)

## Public podcast feed (secrets, create your own)
- `/etc/cloudflared/token`: your own Cloudflare Tunnel token, with a hostname routed to `localhost:8010`
- `~/.podcast_feed_token`: a random string, mode 600
