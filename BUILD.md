# Mach 1: what's actually built

A small Wi-Fi audio player in a wooden case. State as of December 2026.

![The device](docs/build.jpg)

## Hardware
| Part | What's in it |
|---|---|
| Computer | Raspberry Pi Zero 2W |
| Audio | Waveshare WM8960 Audio HAT |
| Speakers | The two small speakers that came with the HAT |
| Screen | Waveshare 2" LCD, 240x320, on a cable |
| Controls | Three rotary encoders: Browse and Volume (turn and click), Back (click only) |
| Power | PiSugar S battery, usually left plugged in |
| Case | Home-built wooden enclosure |

Bluetooth and the headphone jack have never been used. All sound comes from the two speakers.

## Apps
- **Left of the Dial**: internet radio stations
- **Chicago Tape Guy**: concerts from the Aadam Jacobs collection on the Internet Archive
- **Live from the Archive**: the wider Internet Archive Live Music Archive
- **This Is a Pocket Protest**: a podcast archive played from the SD card
- **System Selector** switches between them. **Wi-Fi setup** is under its gear icon.

## Controls
| Action | Result |
|---|---|
| Turn Browse | Scroll. While playing an archive or podcast app, skip track or episode |
| Click Browse | Select. While playing, toggle favorite |
| Hold Browse (Pocket Protest) | Scrub mode |
| Turn Volume | Volume |
| Click Volume | Mute |
| Hold Volume (all but the radio) | Pause |
| Click Back | Go back |
| Hold Back | System Selector |

## Wiring (BCM GPIO numbers)
| Part | Pins |
|---|---|
| Browse encoder | 5, 6, switch 12 |
| Volume encoder | 13, 16, switch 26 |
| Back switch | 24 |
| Screen | SPI0 (CE0), reset 27, data/command 25, backlight 22 |
| Audio HAT | stacked on the header (I2C 2/3, I2S 18-21) |

## Code and setup
- `software/README.md`: which file does what
- `software/SETUP.md`: how to rebuild the Pi
- `README.md`: design history and ideas, much of which was never built
