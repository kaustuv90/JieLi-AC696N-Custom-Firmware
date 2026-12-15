# JieLi AC696N Custom Firmware

Custom firmware, build kit and flash tool for Bluetooth audio boards built on the JieLi
**AC696N / BR25** chip (256 KB flash).

Everything needed is here: source code, compiler, packing tools, tones, flasher.
Only **Python** has to be installed on the PC.

---

## Highlights

> [!IMPORTANT]
> ### Plug into a PC → flash mode. No buttons, no wires, no programmer.
>
> **Our own feature, built into this firmware.** Normally a JieLi chip only enters UBOOT (flash)
> mode with a special hardware trick at power-on (e.g. a NodeMCU sending a secret USB key).
> With this firmware you just **plug the board's USB into a computer**: the firmware sees the PC
> and **reboots itself into UBOOT mode**, ready for the Flash Tool.
>
> * **Safe:** it only reacts to a real PC (it waits for USB *SOF* packets from a host), so USB
>   chargers, power banks and car adapters **do not** trigger it.
> * **No hardware needed** after the first flash: the NodeMCU programmer is only required once,
>   or to rescue a blank / broken chip.
>
> **To run the firmware again, simply unplug the USB cable.**
> How it works: [Flashing](#flashing-the-firmware) · [Technical details](#technical-reference)

> [!IMPORTANT]
> ### Crystal-clear mSBC tones for every event
>
> **Our own feature.** The factory firmware plays its tones as heavily compressed `.wtg` files
> (G.729 phone-call codec: 8 kHz, 8 kbit/s), which sound muffled. We made the firmware play
> **wideband mSBC** tones instead, and rebuilt every tone with it:
>
> | Event | Tone |
> |---|---|
> | Startup | `power_on.msbc` |
> | Phone connected | `bt_conn.msbc` |
> | Phone disconnected | `bt_dconn.msbc` |
> | Battery low | `low_power.msbc` |
> | Incoming call (ring) | `ring.msbc` |
>
> <sub>Battery-low plays when the battery runs low. Ring never plays: calls stay on the phone.</sub>
>
> | | Factory `.wtg` | **Our mSBC** |
> |---|---|---|
> | Sample rate | 8 kHz | **16 kHz** (twice the audio bandwidth) |
> | Bit rate | 8 kbit/s | **~61 kbit/s** (about 7× more detail) |
> | Codec | G.729 (made for phone calls) | **mSBC** (Bluetooth wideband audio) |
>
> * **Super clear:** crisp highs, no muffled "telephone" sound.
> * **Any sound you like:** `python tools\make_tone.py <event> <your audio file>` converts mp3 / wav /
>   m4a / ogg / flac, trims silence and normalises the volume automatically.
> * **Stable:** uses the decoder that is already in the Bluetooth stack, so it does not break
>   Bluetooth (plain SBC tones do) or crash on connect (WAV tones do).
>
> Details: [Changing tones](#changing-tones)

| | Feature |
|---|---|
| | **One-click Flash Tool**: auto backup before every flash, writes only changed sectors, verifies every byte, reconnects and retries by itself if USB drops |
| | **Fully portable build**: compiler, make, ffmpeg and all tools inside this folder; only Python needed |
| | **Name and volumes in one place** in the source (`CUSTOM_BT_NAME`, `CUSTOM_*_VOL`), checked at compile time |

---

## Contents

1. [Quick start](#quick-start)
2. [The chip at a glance](#the-chip-at-a-glance)
3. [Folder layout](#folder-layout)
4. [Setting up a PC](#setting-up-a-pc)
5. [Before you build](#before-you-build)
6. [Building the firmware](#building-the-firmware)
7. [Flashing the firmware](#flashing-the-firmware)
8. [UBOOT programmer (NodeMCU)](#uboot-programmer-nodemcu)
9. [Supported chips](#supported-chips)
10. [Changing basic settings (name, volume)](#changing-basic-settings)
11. [Battery level](#battery-level)
12. [Changing tones](#changing-tones)
13. [Changing features in the source code](#changing-features-in-the-source-code)
14. [Everything we changed vs. the original firmware](#everything-we-changed-vs-the-original-firmware)
15. [Limits and lessons learned](#limits-and-lessons-learned)
16. [Troubleshooting](#troubleshooting)
17. [Technical reference](#technical-reference)
18. [Credits](#credits)
19. [License](#license)

---

## Quick start

**First time on a new board** (once):

1. Set up the PC: Python 3 and the project folder, see [Setting up a PC](#setting-up-a-pc).
2. Put the module in UBOOT mode with the [UBOOT programmer (NodeMCU)](#uboot-programmer-nodemcu)
   (the factory firmware cannot do it by itself).
3. Run `fw_tool.bat`, choose **4** to back up the factory firmware, copy the file to
   `input\backup.bin`, see [Making `input\backup.bin`](#making-inputbackupbin).
4. Build and flash as below. From then on the module enters UBOOT mode by itself when you plug it into the PC.

**Every time:**

```text
1.  Change what you want      board cfg (name, volumes)  /  tools\make_tone.py (tones)  /  sdk source
2.  Build                     double-click  build_fw.bat              ->  release\fw.bin
3.  Flash                     double-click  fw_tool.bat               ->  menu option 1
4.  Run                       unplug the USB cable from the PC
```

> [!IMPORTANT]
> **Build with the module unplugged** (or at least not in UBOOT mode).
> The JieLi packer inside the build tries to flash any JieLi chip it finds in UBOOT mode.
> The build script stops with a message if that happens.

---

## The chip at a glance

| Item | Value |
|---|---|
| Chip | JieLi **AC696N** (family **BR25**) |
| Flash | **256 KB** SPI NOR (Puya, JEDEC ID `0x854512`) |
| Chip key | `0x0218` (burnt in the chip, images are encrypted with it) |
| SDK | `AC696N_V160`, board `CONFIG_BOARD_AC696X_BTBOX` |
| Audio out | stereo DAC (L/R) → your amplifier |
| Status LED | `PB03`, active high (blinks = waiting for phone, solid = connected) |
| Bluetooth music | A2DP with **SBC** codec |
| Tones | 16 kHz **mSBC** |

---

## Folder layout

```text
custom_fw\
├── README.md                   this guide
├── LICENSE                     MIT license for our own work (third-party parts keep theirs)
├── build_fw.bat                builds release\fw.bin
├── fw_tool.bat                 opens the flash tool (asks for admin rights)
├── build.log                   log of the last build
│
├── release\
│   └── fw.bin                  the firmware to flash (always this name)
│
├── input\                      everything the build packs into the image
│   ├── backup.bin             original factory firmware (full 256 KB dump) - base image
│   └── tones\                 our tones - they replace the factory tones in backup.bin
│       ├── bt_conn.msbc       phone connected
│       ├── bt_dconn.msbc      phone disconnected
│       ├── low_power.msbc     low battery (repeats every minute while low)
│       ├── power_on.msbc      power-on        (a tone with no file here is not in the firmware)
│       └── ring.msbc          incoming call (never plays, calls stay on the phone)
│
├── sdk\                        firmware source code (JieLi AC696N SDK, modified)
├── toolchain\                  compiler (copy of C:\JL) + make
├── tools\                      helper scripts
│   ├── build.py               the builder run by build_fw.bat (checks, progress bar, packing)
│   ├── make_tone.py           turn any audio file into a firmware tone
│   ├── make_custom_fw.py      final packer (new program + tones into one image)
│   ├── jlimg.py               image parser / crypto helpers
│   └── ffmpeg\                ffmpeg.exe (audio conversion for tones)
├── flasher\                    flash tool
│   ├── jl_flasher.py          the menu program (started by fw_tool.bat)
│   ├── ui.py                  logo, colours, boxes and progress bars for the menu
│   ├── uboot_tool\            JieLi UBOOT protocol library (copy of jl-uboot-tool)
│   ├── backups\               automatic flash backups (before every flash)
│   └── flash_log.txt          log of every connect / flash / error
├── installer\                 jl_toolchain_2.5.3.exe (official toolchain installer, spare)
└── docs\                       NodeMCU UBOOT wiring guide (PDF) + trigger sketch
```

---

## Setting up a PC

Only needed once per PC.

1. **Install Python 3** (3.10 or newer) from python.org. Tick *"Add python.exe to PATH"*.
2. **Get the project**: `git clone <repository URL>`, or download the ZIP from the repository page
   and unpack it, or copy the whole folder from another PC.
3. **Install the 3 packages the flash tool needs** (the flash tool also offers to install them
   itself the first time it starts):
   ```bat
   python -m pip install pyyaml tqdm crcmod
   ```
   The firmware builder needs no extra packages.

> [!WARNING]
> **The full folder path must not contain spaces** (the `make` tool breaks on them).
> `C:\custom_fw` is fine; `C:\My Files\custom_fw` is not, and neither is the Desktop when the
> Windows user name has a space (`C:\Users\John Smith\Desktop\...`). The builder checks this.

Nothing else is needed: no JieLi install, no MinGW. The compiler is in `toolchain\`.
(If `C:\JL` happens to be installed it is simply not used.)

---

## Before you build

A fresh copy of this project (for example from `git clone`) has everything needed to build,
**except one file that has to come from your own board**: `input\backup.bin`.

| Needed | Where it comes from |
|---|---|
| Python 3 (+ `pyyaml tqdm crcmod` for the flash tool) | install once, see [Setting up a PC](#setting-up-a-pc) |
| JieLi compiler | included: `toolchain\JL` (the original installer is in `installer\`, not needed) |
| `make` | included: `toolchain\make` |
| ffmpeg | included: `tools\ffmpeg` (only used by `make_tone.py` to convert tones) |
| **`input\backup.bin`** | **you make it**: a full flash dump of your board's original firmware (steps below) |

### Making `input\backup.bin`

1. Get the module into UBOOT mode. The factory firmware does not have the PC auto-UBOOT feature,
   so the first time you need the [UBOOT programmer (NodeMCU)](#uboot-programmer-nodemcu).
2. Run `fw_tool.bat` and choose **4. Back up the module's flash to a file**.
   The dump is saved as `flasher\backups\backup_<date>_<time>.bin` (for example
   `backup_20261214_201154.bin`, 256 KB).
3. Copy that file into the `input\` folder and rename it to exactly **`backup.bin`**.
   Use the `backup_...` file you just made, not a `before_flash_...` file: those are saved
   automatically before every flash and may already hold custom firmware.

> [!IMPORTANT]
> **Make the dump before flashing any custom firmware**, so it holds the factory firmware.
> The build takes the chip key, the boot header, the factory settings file (`cfg_tool.bin`) and
> the board's Bluetooth address from it. Keep a safe copy: it is also how you restore the
> original firmware (Flash Tool option 3).

> [!CAUTION]
> `input\backup.bin`, `flasher\backups\` and `release\` contain your board's Bluetooth address
> and pairing data. They are in `.gitignore`; never publish them. Do not flash one board's image
> onto another board.

### Will it work with my board?

* The packer (`tools\make_custom_fw.py`) reads the chip key, where the resources start and end,
  the settings area and the Bluetooth info area from your `backup.bin`, and prints what it found.
  It works for **BR25 chips** (AC696N family) with a standard JieLi image (a tone folder followed by
  `cfg_tool.bin`). If your dump does not fit, it stops with an error and writes no file.
* The board settings in `board_ac696x_btbox_cfg.h` were made for one board. Before building for
  another board, check at least: the status LED pin (`STATUS_LED_PIN`, PB03), and the
  [battery settings](#battery-level), which assume a 3S Li-ion pack feeding VBAT through an
  unregulated 12 V to 5 V module. If your board runs from a fixed 5 V, set `TCFG_SYS_LVD_EN` to `0`.

If `input\backup.bin` is missing, `build_fw.bat` stops and prints these steps.

---

## Building the firmware

1. Unplug the module from the PC.
2. Double-click **`build_fw.bat`**.
3. It checks your inputs, compiles with a progress bar (about 30 s to 2 minutes), checks the result and packs the image. On success it ends with:
   ```text
   ┌─── BUILD OK ─────────────────────────────────────┐
   │  Firmware    release\fw.bin                      │
   │  Size        256 KB image                        │
   │  Flash free  2,048 bytes                         │
   │  Time        36 s                                │
   └──────────────────────────────────────────────────┘
   ```
   If something is wrong it stops with a red message saying what to do. The window stays open until you press a key. The full compiler output is in `build.log`.
4. The new firmware is **`release\fw.bin`** (the old one is deleted at the start of every build).

### What the build does

| Step | Tool | Result |
|---|---|---|
| 1. Compile the source | `toolchain\make` + `toolchain\JL` clang | `sdk\cpu\br25\tools\app.bin` |
| 2. JieLi packer | `sdk\cpu\br25\tools\download.bat` (run by make) | `jl_isd.bin` (new program) |
| 3. Safety check | `tools\build.py` | stops if a module in UBOOT mode is connected, if a build tool could not run, or if the packer failed or touched a connected chip |
| 4. Final image | `tools\make_custom_fw.py` | new program + resources, `.msbc` tones swapped in, tones without a file removed, everything encrypted with the chip's key, CRCs checked. Nothing is fixed to one factory firmware: the chip key, where the resources start and end, the settings (VM) area and its minimum size and the Bluetooth info area are all read from your `backup.bin` (it prints what it found). |

### If the build fails

The builder stops at the first problem with a red message. The full compiler output is in `build.log`.

| Message | Meaning / fix |
|---|---|
| `Python not found` | Install Python 3 and tick *"Add python.exe to PATH"* (see [Setting up a PC](#setting-up-a-pc)). |
| `The project folder path contains spaces.` | Move the folder to a path without spaces, for example `C:\custom_fw`. |
| `Compiler not found` | The `toolchain` folder was not copied. Get a complete copy of the project. |
| `input\backup.bin is missing.` | Make it first, see [Making `input\backup.bin`](#making-inputbackupbin). |
| `input\tones\ is missing` | The tone folder was deleted or renamed. Restore `input\tones\`. |
| `A JieLi chip in UBOOT mode is connected to this PC.` | Unplug the module (or take it out of UBOOT mode), then build again. |
| `A build tool could not be run` | A JieLi helper program did not start. Make sure the `sdk` folder is complete. |
| `The SDK build failed.` | Compile error. The first error lines are shown; see `build.log` for all. |
| `static assertion failed: CUSTOM_...` (in the errors) | A setting in the board cfg is out of range (see [settings](#changing-basic-settings)). |
| `The JieLi packer reported an error, or its output is stale.` | Usually a module in UBOOT mode was connected during the build. Unplug it, build again. |
| `Packing failed.` with `program + tones too big: N bytes over` | Program + tones don't fit in the flash. Make tones shorter or remove one (see [Tones](#changing-tones)). |
| `Packing failed.` with another message | A tone file is broken, or `backup.bin` is not a full dump of a BR25 chip. The message says which. |

---

## Flashing the firmware

### 1. Get the module into UBOOT (flash) mode

**Normal way (our firmware): just plug the module into the PC by USB.**
The custom firmware sees a real PC (it waits for USB SOF packets from a host, so chargers do not
trigger it) and reboots itself into UBOOT mode. While it is connected to the PC it keeps going
back to UBOOT mode, so **unplug it to run the firmware**.

**Fallback (blank module, crashed firmware, or the original factory firmware):**
the original firmware does not have the auto-switch. Use the NodeMCU method:

Full wiring, parts, sketch and steps: **[UBOOT programmer (NodeMCU)](#uboot-programmer-nodemcu)**.
It powers the chip and clocks the USB key `0x16EF` into D+/D- at power-on, which makes the boot
ROM start in UBOOT mode.

### 2. Run the flash tool

Double-click **`fw_tool.bat`** and accept the admin prompt (Windows needs admin rights for
raw USB-disk commands).

```text
  JieLi Flash Tool  ·  AC696N (BR25)

  ┌── Status ──────────────────────────────────────────────┐
  │  Module    ✔ connected: BR25, key 0x0218               │
  │  Firmware  ✔ release\fw.bin  (built 15 Dec 12:45)      │
  ├────────────────────────────────────────────────────────┤
  │  1  Flash my firmware            release\fw.bin        │
  │  2  Flash another file...                              │
  │  3  Restore ORIGINAL firmware    input\backup.bin      │
  │  4  Back up the module's flash                         │
  │  5  Check module against a file                        │
  │  6  Module info                                        │
  │  7  Restart module               run firmware          │
  │  8  Check a firmware file        no module             │
  │  9  Advanced tools                                     │
  │  0  Exit                                               │
  └────────────────────────────────────────────────────────┘
```

| Option | What it does |
|---|---|
| **1** | Flashes `release\fw.bin`. Normal choice after a build. |
| **2** | Flashes any other `.bin` (pick from a list or type a path). |
| **3** | Puts the **factory firmware** back (`input\backup.bin`). The factory firmware has no PC auto-UBOOT, you will need the NodeMCU method to flash again. |
| **4** | Saves the whole 256 KB flash to `flasher\backups\backup_<date>_<time>.bin`. These are never deleted automatically. |
| **5** | Compares the module's flash with a file, byte by byte. |
| **6** | Chip, chip key, flash ID / size, loader info. |
| **7** | Leaves UBOOT and starts the firmware (if the cable stays in, our firmware goes back to UBOOT - unplug instead). |
| **8** | Checks a `.bin` without flashing: size, boot header CRC, and that it decrypts with the chip key (of the connected module, or else the key your `input\backup.bin` uses). |
| **9** | Advanced menu, see below. |

### What a flash does (options 1–3)

1. **Checks the file** first (size ≤ flash, valid boot header, decrypts with *this* chip's key). A wrong image is refused before anything is written.
2. **Backs up** the current flash to `flasher\backups\before_flash_<date>_<time>.bin`. Only the **5 newest** of these automatic copies are kept (older ones and exact duplicates are deleted). Backups you make with option 4 (`backup_<date>_<time>.bin`) are **never deleted**. The number is `KEEP_AUTO_BACKUPS` at the top of `flasher\jl_flasher.py`.
3. **Writes only the 4 KB sectors that changed** (erase + write).
4. **Verifies** by reading everything back; a bad sector is rewritten once.
5. If the USB connection drops in the middle, it **reconnects and repeats the flash automatically** (safe, because the final verify checks every byte).

> [!TIP]
> If a flash ever goes wrong: plug in again (UBOOT still works, it lives in the chip's ROM) and use
> option 2 with the newest file from `flasher\backups\`, or option 3 for the factory firmware.

### Advanced menu (option 9)

| # | Function | Original jl-uboot-tool command |
|---|---|---|
| 1 | Read flash region to file | `read` |
| 2 | Write file to flash address | `write` |
| 3 | Erase flash region | `erase` |
| 4 | Erase whole chip (type `ERASE`) | `erasechip` |
| 5 | Hex dump flash | `dump` |
| 6 | Read RAM to file | `memread` |
| 7 | Write file to RAM | `memwrite` |
| 8 | Hex dump RAM | `memdump` |
| 9 | Jump to RAM address | `memjump` |
| 10 | Reset with code | `reset <arg>` |
| 11 | Burn chip key **permanent**, needs `yes i do` | `burnchipkey` |
| 12 | CRC16 of a flash region | – |
| 13 | Loader version / mask-ROM ID / flash ID / status | – |
| 14 | List JieLi USB devices | `jldevfind` |
| 15 | Run code in RAM | `jlrunner` |
| 16 | Original UBOOT shell (type commands) | `jluboottool` |

> [!CAUTION]
> **Never burn a chip key on a chip that already has one.** It already has `0x0218`. A chip key is one-time
> memory: a wrong key makes every firmware unbootable, forever.

Everything the tool does is logged in `flasher\flash_log.txt`.

---

## UBOOT programmer (NodeMCU)

A small hardware helper that forces the chip into UBOOT mode **without any firmware help**.
Needed when the module is blank, the firmware is broken, or it runs the factory firmware
(which has no "plug into PC = UBOOT" feature).

> Source: `docs\AC6969A2_NodeMCU_UBOOT_Wiring_Guide-v2.pdf` (verified working setup)
> · Sketch: `docs\BR25_UBOOT\BR25_UBOOT.ino`

### How it works

1. The NodeMCU switches the module's **ground** off and on through a BSS138 MOSFET (a clean power-on).
2. Right at power-on it pulls **D+** high and clocks the 16-bit **USB key `0x16EF`** into the chip over
   D+ (clock) and D- (data).
3. The boot ROM answers by pulling **both D+ and D- low** = key accepted → it stays in **UBOOT mode**.
4. The NodeMCU releases the lines; the PC's USB now sees the chip as a JieLi UBOOT device.

### Parts

| Qty | Part | Used for |
|---|---|---|
| 1 | NodeMCU 1.0 (ESP-12E, ESP8266, 3.3 V logic) | the programmer |
| 1 | BSS138 N-channel MOSFET (SOT-23) | low-side switch for the module's ground |
| 2 | 1 kΩ resistor | MOSFET gate series resistor · D+ pull-up |
| 1 | 15 kΩ resistor | gate pull-down (MOSFET off at idle) |
| 1 | old USB cable (cut open) | D+ / D- / GND to the PC |

### Wiring diagram

```text
  NodeMCU ESP-12E                                                JieLi AC6969A2 (BR25, SOP-16)
 ┌────────────────┐                                             ┌──────────────────────────┐
 │ VIN (5V)       ├──────────────── +5 V ──────────────────────►│ VBAT / 5V IN             │
 │                │                            BSS138           │                          │
 │ D3  (GPIO0)    ├──[ 1 kΩ ]──┬────────────► G (pin 1)         │                          │
 │                │          [15 kΩ]            D (pin 3) ─────►│ Pin 9  : GND (switched)  │
 │                │            │        ┌──── S (pin 2)         │                          │
 │ D7  (GPIO13)   ├──[ 1 kΩ ]──┼────────┼──────────────┬───────►│ Pin 12 : USBDP (D+)      │
 │ D2  (GPIO4)    ├────────────┼────────┼──────────────┤        │                          │
 │ D1  (GPIO5)    ├────────────┼────────┼──────────┬───┼───────►│ Pin 11 : USBDM (D-)      │
 │ GND            ├────────────┴────────┘          │   │        └──────────────────────────┘
 └───────┬────────┘                                │   │
         │  common ground bus                      │   │        PC USB cable
         │  (NodeMCU GND + BSS138 source + PC GND) │   │       ┌──────────────────────────┐
         └─────────────────────────────────────────┼───┼───────┤ Black : GND              │
                                                   │   └───────┤ Green : D+  (USBDP)      │
                                                   └───────────┤ White : D-  (USBDM)      │
                                                               │ Red   : +5 V  NOT USED │
                                                               └──────────────────────────┘
```

### Pin-by-pin wiring table

| From | Code macro | Part in between | To | Function |
|---|---|---|---|---|
| NodeMCU `VIN` | – | direct wire (5 V) | JieLi `VBAT / 5V` | continuous 5 V supply |
| NodeMCU `D3` (GPIO0) | `POWER_CTL` | **1 kΩ** in series | BSS138 pin 1 (Gate) | switches the module ground on/off |
| BSS138 pin 1 (Gate) | – | **15 kΩ** to GND | NodeMCU `GND` | pull-down, keeps it off at idle |
| BSS138 pin 2 (Source) | – | direct wire | NodeMCU `GND` | MOSFET ground reference |
| BSS138 pin 3 (Drain) | – | direct wire | JieLi pin 9 (GND) | switched module ground |
| NodeMCU `D7` (GPIO13) | `EXT_PULLUP` | **1 kΩ** in series | JieLi pin 12 (USBDP) | strong external D+ pull-up |
| NodeMCU `D2` (GPIO4) | `JL_CLK` | direct wire (D+) | JieLi pin 12 (USBDP) | `0x16EF` clock + USB D+ |
| NodeMCU `D1` (GPIO5) | `JL_DAT` | direct wire (D-) | JieLi pin 11 (USBDM) | `0x16EF` data + USB D- |
| PC USB **green** | – | direct wire (D+) | JieLi pin 12 (USBDP) | USB full-speed D+ |
| PC USB **white** | – | direct wire (D-) | JieLi pin 11 (USBDM) | USB full-speed D- |
| PC USB **black** | – | direct wire | NodeMCU `GND` | PC ground reference |
| PC USB **red** (+5 V) | – | **do not connect** | tape it off | prevents 5 V back-feed |

### BSS138 pinout (SOT-23, top view, marking up)

```text
                 pin 3  DRAIN  → JieLi GND (pin 9)
                   ┌─┐
               ┌───┴─┴───┐
               │ BSS138  │   (marking facing you)
               └─┬─┬─┬─┬─┘
                 └─┘ └─┘
   pin 1  GATE ──┘     └── pin 2  SOURCE → NodeMCU GND
   (D3 via 1 kΩ, 15 kΩ to GND)
```

### Wiring rules

> [!WARNING]
> * **Keep the PC USB red wire (+5 V) disconnected.** NodeMCU `VIN` already powers the module;
>   connecting the PC's 5 V too back-feeds the USB port.
> * **PC USB black (GND) goes to NodeMCU GND**, never straight to JieLi pin 9, or it bypasses the
>   BSS138 power switch.
> * **Keep D+/D- wires short (< 12 cm)** for clean 12 Mbit/s full-speed USB.
> * **Disconnect the speaker / amplifier while flashing** to avoid current spikes through the BSS138.

### Trigger sketch (`docs\BR25_UBOOT\BR25_UBOOT.ino`)

Flash it to the NodeMCU with the Arduino IDE (board: **NodeMCU 1.0 (ESP-12E Module)**).
It power-cycles the module via `POWER_CTL`, turns on `EXT_PULLUP`, sends `0x16EF` until D+ and D-
are both pulled low (acknowledged), then releases `EXT_PULLUP`.

```cpp
#define POWER_CTL      D3  // Power switch (1k resistor -> BSS138 Gate + 15k to GND)
#define EXT_PULLUP     D7  // An external strong pullup resistor (1k) on D+ (USBDP)
#define JL_CLK         D2  // goes to USBDP (Pin 12 / D+)
#define JL_DAT         D1  // goes to USBDM (Pin 11 / D-)

bool send_usbkey() {
  pinMode(JL_CLK, OUTPUT);
  pinMode(JL_DAT, OUTPUT);

  // Send the USB key 0x16EF (0001 0110 1110 1111)
  for (uint16_t mask = 0x8000; mask; mask >>= 1) {
    digitalWrite(JL_DAT, (mask & 0x16EF) ? HIGH : LOW);
    digitalWrite(JL_CLK, LOW);
    delayMicroseconds(10);
    digitalWrite(JL_CLK, HIGH);
    delayMicroseconds(10);
  }

  pinMode(JL_CLK, INPUT);
  pinMode(JL_DAT, INPUT);

  // wait a bit for the levels to stabilize
  delayMicroseconds(100);

  // Check if both D- and D+ were tied low
  return (digitalRead(JL_DAT) == LOW) && (digitalRead(JL_CLK) == LOW);
}

void setup() {
  pinMode(POWER_CTL, OUTPUT);
  digitalWrite(POWER_CTL, LOW);
  delay(1000);
  pinMode(JL_CLK, INPUT);
  pinMode(JL_DAT, INPUT);
  digitalWrite(POWER_CTL, HIGH);

  pinMode(EXT_PULLUP, INPUT);

  // Apply power to the chip and enable the pullup
  pinMode(EXT_PULLUP, OUTPUT);
  digitalWrite(EXT_PULLUP, HIGH);

  // Send the key until an acknowledge is received
  while (!send_usbkey());

  // Disable the pullup
  pinMode(EXT_PULLUP, INPUT);
}

void loop() {
  delay(1000);
}
```

### Using it

1. Wire everything as above (speaker/amplifier disconnected, USB red wire taped off).
2. Power the NodeMCU (or press its RST button): the sketch runs once and puts the chip in UBOOT mode.
3. Plug the cut USB cable into the PC.
4. Open **`fw_tool.bat`** → it should show `Module: connected: BR25, key 0x0218` → flash as usual.
5. To try again, press RST on the NodeMCU (it re-runs the power cycle + key).

### Manual method from the guide (before the Flash Tool existed)

For reference: this is how the module was backed up and flashed by hand with *jl-uboot-tool*.
The **Flash Tool now does all of this automatically** (options 1–4), so you normally don't need it.

| Step | Command / action |
|---|---|
| 1. USB driver (Zadig) | Zadig → *Options* → *List All Devices* → select `BR25` → install **WinUSB** driver |
| 2. Dump 256 KB backup | `python jluboottool.py` → at the `=>JL:` prompt: `read 0x0 0x40000 backup.bin` |
| 3. Decrypt image (key `0x0218`) | `python recrypt.py backup.bin full_decrypted.bin 0x0218 -1 0x1000 0x3FF00` |
| 4. Key offsets in flash | tone archive `0x0003862E` (16,320 B) · `cfg_tool.bin` (BT name) `0x0003C60E` (897 B) |
| 5. Re-encrypt & flash | `python recrypt.py full_modified_dec.bin modified.bin -1 0x0218 0x1000 0x3FF00` → at `=>JL:`: `write 0x0 modified.bin` |

> [!NOTE]
> * The offsets in step 4 are for the **factory** firmware. Our firmware moves things (see
>   [Technical reference](#technical-reference)).
> * `jluboottool.py` is in `flasher\uboot_tool\` (Flash Tool → 9 → 16 opens its shell).
>   `recrypt.py` is no longer part of `custom_fw`; the build does the encryption itself.
> * The Flash Tool works with the USB driver already set up on this PC. Only use Zadig on a new
>   PC if the module does not show up.

<sub>Programmer target: JieLi AC6969A2 (BR25 / AC696N series, 256 KB SPI NOR flash ID `0x854512`, chip key `0x0218`) · Programmer: NodeMCU ESP-12E</sub>

---

## Supported chips

The flasher uses the JieLi UBOOT protocol from *jl-uboot-tool* (bundled in `flasher\uboot_tool`).

| Status | Chips |
|---|---|
| **Tested** | **BR25 – AC696N** |
| Supported by the protocol library, with USB loader | BR17 (AC690N), BR20 (AC691N), BR21 (AC692N), BR22 (AC693N), BR23 (AC635N, AC695N), BR25 (AC636N, AC608N), BR28 (AC701N), BR30 (AC697N, AD697N, JL697N, AC897N), BR34 (AC638N, AD698N), BD19 (AC632N), BD29 (AC630N), BC51 (AC461N), BT15 (AC460N), CD03 (AC410N), DV12 (AC520N), DV15 (AC521N), DV16 (AC540N, AC560N), SH54 (AD14N, AD104N), UC03 (AD16N), WL80 (AC790N), WL82 (AC791N) |
| Known, no USB loader bundled | SH55 (AD15N, AD105N), BR36 (AC700N, JL700N) |

> [!NOTE]
> The **firmware** in this folder is only for the AC696N with 256 KB flash and chip key `0x0218`.
> Flashing it to anything else is refused by the image check (wrong key) or will not work.

---

## Changing basic settings

The Bluetooth name and the volumes are **written in the source code** and compiled into the firmware.
They are at the top of the board settings file:

`sdk\apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h`

```c
#define CUSTOM_BT_NAME             "BT5.3-Audio"           /* Bluetooth name, 1..31 characters      */
#define CUSTOM_MAX_VOL             30      /* volume steps, 1..30 (the DAC scale ends at 30)        */
#define CUSTOM_MUSIC_VOL           30      /* music volume at every power-on, 0..CUSTOM_MAX_VOL         */
#define CUSTOM_TONE_VOL            15      /* power-on / connect / disconnect tone volume, 1..CUSTOM_MAX_VOL */
```

Change the value, save, then **build** and **flash**. A wrong value (name too long, volume out of
range) stops the build with a clear `static assertion failed: ...` message in `build.log`.

| Setting | Factory firmware | Now | Range | Notes |
|---|---|---|---|---|
| `CUSTOM_BT_NAME` | `BT5.3-Audio` | `BT5.3-Audio` | 1–31 characters | name shown on the phone |
| `CUSTOM_MAX_VOL` | 31 (works as 30) | 30 | 1–30 | volume steps; the phone's volume bar is mapped onto these |
| `CUSTOM_MUSIC_VOL` | 25 | **30** | 0–max | **every** power-on starts here (saved volume is ignored on purpose) |
| `CUSTOM_TONE_VOL` | 25 | **15** | 1–max | power-on / connect / disconnect tones |
| `CUSTOM_BT_CLASS` | headset | **`0x240414`** (loudspeaker) | Bluetooth Class of Device | device type / icon shown on the phone (`0x240418` headphones, `0x240404` headset) |

How it works: `sdk\apps\soundbox\common\user_cfg_new.c` copies `CUSTOM_BT_NAME` into the Bluetooth
name and uses the `CUSTOM_*` volumes instead of reading them from the factory `cfg_tool.bin`
(which is still inside the image, untouched, for the radio/audio values that were never changed).
> [!NOTE]
> After a name change the phone may still show the old name until you *forget* the device on the
> phone and pair again.

---

## Battery level

The board runs from a **3S Li-ion pack (with BMS)** through a **B1205S** 12 V → 5 V module into the
chip's **VBAT** pin. The B1205S is not regulated, so its output follows the pack voltage
(VBAT ≈ pack × 5/12), and the chip works out the pack level from its own VBAT.

| Pack | Per cell | VBAT (approx.) | What happens |
|---|---|---|---|
| 12.6 V | 4.20 V | 5.25 V | 100 % on the phone |
| 11.1 V | 3.70 V | 4.6 V | ~32 % |
| **10.2 V** | 3.40 V | 4.25 V | **low-battery tone**, repeats every minute |
| **9.3 V** | 3.10 V | 3.9 V | powers off to protect the pack (power-cycle after charging) |

* **On the phone:** the battery icon next to the Bluetooth device (iPhone and most Android phones),
  updated every minute. Phones only accept this through the hands-free profile (HFP), so HFP is on,
  but `CUSTOM_CALLS_STAY_ON_PHONE` refuses call audio: calls stay on the phone and nothing rings on
  the speaker.
* **Percent** uses a Li-ion discharge curve (`bat_curve` in `board_ac696x_btbox.c`), not a straight line.
* **No LED** signals are used for the battery.

Settings (in the board cfg, pack voltages in 10 mV units):

| Setting | Value | Meaning |
|---|---|---|
| `CUSTOM_BAT_RATIO_X1000` | 424 | VBAT ÷ pack voltage × 1000 (measured: 4.71 V ÷ 11.11 V) |
| `CUSTOM_BAT_WARN_PACK` | 1020 | low-battery tone at 10.2 V |
| `CUSTOM_BAT_OFF_PACK` | 930 | power off at 9.3 V |

> [!TIP]
> **Calibrating:** measure the pack and VBAT with a meter at the same time (quiet, no music) and set
> `CUSTOM_BAT_RATIO_X1000 = VBAT ÷ pack × 1000`. Example: 4.90 V ÷ 11.80 V → 415.

> [!NOTE]
> The B1205S output also sags with load, so during loud music the level can read a little low and
> the warning can come slightly early. Readings are averaged, and the tone needs several low readings in a row.

---

## Changing tones

### The tones in the firmware

| Tone | When it plays | File | Length |
|---|---|---|---|
| `power_on` | at power-on, ~0.5 s after start (silent DAC warm-up first, see below) | `tones\power_on.msbc` | 3712 B · 0.48 s |
| `bt_conn` | phone connected | `tones\bt_conn.msbc` | 4872 B · 0.63 s |
| `bt_dconn` | phone disconnected | `tones\bt_dconn.msbc` | 5104 B · 0.66 s |
| `low_power` | low battery (pack ≤ 10.2 V), repeats every minute | `tones\low_power.msbc` | 6844 B · 0.89 s |
| `ring` | incoming call – **never plays** (calls stay on the phone). Factory ring, silence trimmed to 1.0 s | `tones\ring.msbc` | 8062 B · 1.04 s |

Total tones: about **36.3 KB**. To hear exactly what the module plays, make the tone with `--preview`.

### Replace a tone

Use **`tools\make_tone.py`** with any audio file (wav, mp3, m4a, ogg, flac…):

```bat
python tools\make_tone.py power_on  "C:\sounds\my_startup.mp3"
python tools\make_tone.py bt_conn   "C:\sounds\ding.wav"
python tools\make_tone.py bt_dconn  "C:\sounds\dong.wav"  --gain -3  --preview dong_test.wav
```

It converts to 16 kHz mono, cuts silence at the start and end, adds a short fade-out,
normalises the loudness, encodes **mSBC**, writes `input\tones\<name>.msbc` and prints the size. Then **build** and **flash**.

| Option | Effect |
|---|---|
| `--gain -3` | 3 dB quieter than normalised (use `+` / `-` dB) |
| `--no-normalize` | keep the file's own loudness |
| `--trim-db -35` | stricter silence cut (default -50 dB). Use it when a quiet noisy tail is left on; the factory ring needed `-35` |
| `--preview out.wav` | also save a WAV of exactly what the module will play (to listen before flashing) |

The **tone volume** setting (see [settings](#changing-basic-settings)) changes how loud all tones play.

### Remove a tone / put one back

| To | Do |
|---|---|
| **remove** a tone from the firmware | delete (or move out) its `.msbc` file from `input\tones\` |
| add a tone back | make it again with `make_tone.py` |

### Size budget

* **Flash is tight**: about 2 KB is left for longer or extra tones (the build checks it).
* mSBC uses ~7.7 KB per second of sound.
* `ring` never plays (calls stay on the phone). Deleting `ring.msbc` frees about 8 KB.
* If the tones are too big the build stops with `tones too big`. Nothing bad is flashed.

> [!WARNING]
> **Tones must be mSBC.** Use `make_tone.py`, don't hand-make files.
> * **SBC** tones make the module **invisible to Bluetooth**.
> * **WAV** tones **crash the module when a phone connects** (the WAV decoder shares RAM with the BT code).
> * **MP3** support does not fit in the flash (+30.5 KB).
>
> `make_custom_fw.py` only accepts `.msbc` files with 58-byte frames (57-byte mSBC frame + 1 pad byte, sync byte `0xAD`).

### Power-on "thump" fix

The DAC jumps to its bias voltage the first time audio reaches it, which made a thump that mixed
into the power-on tone. `sdk\apps\soundbox\task_manager\power_on\power_on.c` therefore starts the
power-on tone at volume 0 right at boot (the thump happens on its own), stops it after **200 ms**
(`POWERON_WARMUP_MS`), waits **300 ms** for the output to settle (`POWERON_TONE_AFTER_WARMUP_MS`)
and then plays the real tone. **The startup tone is heard about 0.5 s after the firmware starts.**

---

## Changing features in the source code

Most switches are in **one file**:
`sdk\apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h`

| Switch | Now | Meaning |
|---|---|---|
| `CUSTOM_PC_ENTER_UBOOT` | `1` | plug into PC → reboot into UBOOT. `0` = off (saves ~1.9 KB) |
| `TCFG_BT_SUPPORT_AAC` | `0` | AAC music codec – **doesn't fit** (+45.7 KB) |
| `TCFG_DEC_WAV_ENABLE` | `DISABLE` | WAV tones – crash on connect, keep off |
| `TCFG_DEC_MP3_ENABLE` | `DISABLE` | MP3 tones – doesn't fit |
| `USER_SUPPORT_PROFILE_HFP` | `1` | needed so the phone shows the battery level (with `CUSTOM_CALLS_STAY_ON_PHONE` calls still stay on the phone) |
| `CUSTOM_CALLS_STAY_ON_PHONE` | `1` | refuse call audio: nothing rings or plays on the speaker during calls |
| `TCFG_SYS_LVD_EN` | `1` | battery voltage check: phone battery level, low-battery tone, power-off when empty (see [battery](#battery-level)) |
| `TCFG_EQ_ENABLE` | `0` | equaliser – off (the original had none) |
| `TCFG_USER_TWS_ENABLE` | `0` | TWS (two speakers paired) – off |
| `TCFG_APP_MUSIC_EN / LINEIN / FM / PC` | `0` | other modes – off, Bluetooth only |
| `TCFG_IOKEY_ENABLE / TCFG_ADKEY_ENABLE` | disabled | no buttons on the module |
| `TCFG_AUDIO_DAC_LDO_VOLT` | `DACVDD_LDO_2_90V` | DAC supply voltage |
| `TCFG_AUDIO_DAC_CONNECT_MODE` | `DAC_OUTPUT_LR` | stereo L/R output |

Other places:

| What | File |
|---|---|
| LED pin and blink speed (`STATUS_LED_PIN`, `STATUS_LED_PERIOD_MS`) | `sdk\apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c` (end of file) |
| Power-on tone delay / DAC warm-up | `sdk\apps\soundbox\task_manager\power_on\power_on.c` |
| Volume handling (start volume from cfg, ignore saved volume) | `sdk\apps\soundbox\common\user_cfg_new.c` |
| PC detected → UBOOT | `sdk\apps\soundbox\task_manager\app_common.c` (`DEVICE_EVENT_FROM_OTG`) |
| Debug log output (off to save space) | `sdk\apps\soundbox\include\app_config.h` (`CONFIG_DEBUG_ENABLE`) |
| Selected board | `sdk\apps\soundbox\board\br25\board_config.h` (`CONFIG_BOARD_AC696X_BTBOX`) |

> [!TIP]
> Change **one thing per test build**, flash, test, keep what works. Every `.bin` you flashed
> is also in `flasher\backups\` (as the "before" image of the next flash).

---

## Everything we changed vs. the original firmware

### Behaviour
* **Music volume 30** at every power-on (factory 25).
* **Tone volume 15** (factory 25), tones no longer follow the music volume.
* All tones re-made as clean **16 kHz mSBC** (factory: low-quality `.wtg`).
* `ring` tone kept: the factory ring converted to mSBC, its silent tail trimmed (1.0 s of sound).
* **No power-on thump** mixed into the startup tone (silent DAC warm-up).
* **Plug into PC = UBOOT mode** (no NodeMCU needed any more).
* Status **LED on PB03** as in the factory firmware (blink = not connected, solid = connected).
* Battery level shown on the phone, low-battery tone, auto power-off when empty (3S Li-ion pack).
* Calls stay on the phone (HFP is on only for the battery level).
* Shows up on the phone as a **speaker**, not headphones (`CUSTOM_BT_CLASS`). Forget and re-pair to see the new icon.
* Wake-up pin `PA06` and unused pins `PB00` / `PC03` handled as in the factory firmware.

### Source files changed
| File | Change |
|---|---|
| `board\br25\board_config.h` | board = `AC696X_BTBOX` |
| `board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h` | `CUSTOM_*` name/volumes, feature switches (table above), PC→UBOOT |
| `board\br25\board_ac696x_btbox\board_ac696x_btbox.c` | status LED, wake-up pin |
| `include\app_config.h` | debug log off |
| `app_main.c` | don't drive PB00 / PC03 |
| `task_manager\bt\bt.c` | optional "calls stay on phone" handling (`CUSTOM_CALLS_STAY_ON_PHONE`) |
| `common\user_cfg_new.c` | Bluetooth name + volumes from `CUSTOM_*` (compiled in), start volume fixed |
| `task_manager\power_on\power_on.c` | DAC warm-up + delayed power-on tone |
| `task_manager\app_common.c` | PC detected → `go_mask_usb_updata()` (UBOOT) |
| `sdk\Makefile`, `cpu\br25\tools\download.c` | compiler path from the build script (portable) |

(all paths under `sdk\apps\soundbox\` unless shown otherwise)

### Build kit
* Builds to one fixed file `release\fw.bin`.
* Portable: compiler in `toolchain\`, tones/settings/base image in `input\`.
* Own flash tool with auto backup, diff-write, verify and auto-reconnect.

---

## Limits and lessons learned

| Topic | Result |
|---|---|
| **Flash size** | 256 KB, **almost full** (~2 KB free; the settings area must stay at least 0x2E00, the factory size). Code runs directly from flash (XIP), so it can't be compressed further; the build already uses `-Oz`, LTO and compressed UBOOT. |
| **AAC** | Decoder exists in the SDK but needs +45.7 KB → doesn't fit. |
| **aptX / LDAC** | Not in this SDK (only empty wrappers). |
| **OTA updates (phone app)** | Impossible: needs ~410 KB (dual bank) or a 197 KB OTA loader. JieLi itself sets 256 KB chips to UART update only. |
| **Phone app (EQ etc.)** | Would need BLE (~15–25 KB) or SPP (~3–6 KB) + EQ code; JieLi's RCSP app protocol is 40 KB+. Only very small custom control could fit. |
| **SBC tones** | Bluetooth disappears. Never use. |
| **WAV tones** | Crash when a phone connects. Never use. |
| **MP3 tones** | +30.5 KB, doesn't fit. |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Flash tool: *not connected* | Plug the module into the PC, wait 2–3 s, press Enter in the menu. Check Device Manager for a JieLi USB disk. If our firmware isn't on it, use the NodeMCU method. |
| Flash tool: *USB connection dropped* | It reconnects and retries by itself. If not, replug and choose the option again. |
| Flash tool closes immediately / no admin prompt | Right-click `fw_tool.bat` → *Run as administrator*. |
| `ModuleNotFoundError: yaml / tqdm / crcmod` | `pip install pyyaml tqdm crcmod` |
| Module stays in UBOOT after flashing | Expected while connected to a PC - unplug the USB cable. |
| No sound / module dead after flash | Flash tool option 3 (factory firmware) or the newest `flasher\backups\before_flash_*.bin` via option 2. |
| Build: `STOP: packer error` | Unplug the module and build again. |
| Build: `tones too big` | Shorter tones, or delete `input\tones\low_power.msbc`. |
| Name change not visible on phone | Forget the device on the phone, pair again. |

---

## Technical reference

<details>
<summary><b>Flash image layout (256 KB)</b></summary>

| Address | Content |
|---|---|
| `0x00000` | boot header (encrypted with key `0xFFFF`), flash size field `0x3FF00` |
| `0x01000` | app header + file table (encrypted with chip key `0x0218`) |
| … | `app.bin` (program, runs from flash), then resources: `tone` directory, `cfg_tool.bin` |
| after resources | **VM** area (settings storage). Must be ≥ `0x2E00` bytes, ends at `0x3FD00` |
| `0x3FD00` | BTIF (Bluetooth info: MAC address, copied from the original) |

Current build: resources `0x34DE2–0x3C710`, VM `0x3C800`, size `0x3500`.
</details>

<details>
<summary><b>cfg_tool.bin format (factory settings file inside the image, for reference)</b></summary>

```text
u32  total length (file size - 4)
then entries:
  u8   crc      low byte of CRC16-CCITT (XModem, poly 0x1021, init 0) of the data
  u24  header   (little endian) id = bits 0-11, length = bits 12-23
  data[length]
```

| ID | Length | Content |
|---|---|---|
| `0x065` | 660 | Bluetooth names: 20 × (flag + 32 bytes); first name is used |
| `0x066` | 6 | Bluetooth MAC (all `FF` = not set here) |
| `0x067` | 32 | BLE name (BLE not used) |
| `0x20C` | 4 | audio: `[01, max volume, music volume, tone volume]` |
| `0x3FF` | 14 | version string `soundbox-1.0.0` |
</details>

<details>
<summary><b>Tone format</b></summary>

* Tone directory (JLFS) inside the resources, entries `<name>.wtg` / `index.idx`.
* Our tones: 16 kHz mono **mSBC**: 57-byte frames (sync `0xAD`, 7.5 ms each) + 1 pad byte = 58 bytes per frame.
* The firmware's decoder list tries `msbc` before `sbc`.
* Current tone directory size `0x6D80`.
</details>

<details>
<summary><b>PC → UBOOT mechanism</b></summary>

* `TCFG_OTG_MODE = OTG_SLAVE_MODE` makes the USB OTG driver detect a host. It only reports a PC after it sees USB **SOF** packets, so chargers and floating data lines don't trigger it.
* `app_common.c`, event `DEVICE_EVENT_FROM_OTG` with `'s'` (slave) + `DEVICE_EVENT_IN` → `go_mask_usb_updata()`.
* That function (in RAM code) sets the boot-state flag `nvram_set_boot_state(2)` and resets; the boot ROM then starts in UBOOT mode.
</details>

<details>
<summary><b>Flash tool internals</b></summary>

* `flasher\jl_flasher.py` drives `flasher\uboot_tool` (jl-uboot-tool): Windows SCSI pass-through to the JieLi USB disk.
* BR25: in UBOOT 1.00 the tool uploads the BR25 loader to RAM `0x12000` (MengLi crypt, argument `0x0001`), then talks to it (`JL_LoaderV2`).
* Flash size is read from the JEDEC ID (`0x854512` → 2^18 = 256 KB).
* The connection is pinged (chip-key read) before each action; a dead handle is reopened.
</details>

---

## Credits

This project stands on the work of these open-source projects and their authors. Thank you!

### Bundled in this folder

| Project | Author / maintainer | License | What we use it for | Where |
|---|---|---|---|---|
| [**jl-uboot-tool**](https://github.com/kagaimiq/jl-uboot-tool) | Andrey Grigoryev ([kagaimiq](https://github.com/kagaimiq)) | MIT | the whole JieLi UBOOT protocol: device detection, BR25 loader, flash read/write/erase, chip key; our Flash Tool is built on top of it | `flasher\uboot_tool\` |
| [**jl-misctools**](https://github.com/kagaimiq/jl-misctools) | Andrey Grigoryev ([kagaimiq](https://github.com/kagaimiq)) | MIT | firmware unpacking, JieLi cipher / CRC code (`jltech`), image re-encryption; the basis of our image tools | ideas + code in `tools\` |
| [**FFmpeg**](https://ffmpeg.org) (build by [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)) | the FFmpeg developers | GPL v3 (this build) | mSBC encoding of tones, audio conversion, G.729 (`.wtg`) decoding | `tools\ffmpeg\` (license: `ffmpeg.exe.LICENSE`) |
| [**GNU Make**](https://www.gnu.org/software/make/) (MinGW-w64 build) | Free Software Foundation | GPL v3 | runs the SDK build | `toolchain\make\` |
| [**LLVM / Clang**](https://llvm.org) | LLVM project | Apache 2.0 with LLVM exception | base of JieLi's `pi32` compiler (JieLi's own fork) | `toolchain\JL\pi32\` |
| [**Python**](https://www.python.org) | Python Software Foundation | PSF License | all scripts: build packer, Flash Tool, tone maker | must be installed |
| [**PyYAML**](https://pyyaml.org) | Kirill Simonov, Ingy döt Net | MIT | chip / loader database of the Flash Tool | `pip install pyyaml` |
| [**tqdm**](https://github.com/tqdm/tqdm) | tqdm developers | MPL 2.0 / MIT | progress bars in the Flash Tool | `pip install tqdm` |
| [**crcmod**](https://pypi.org/project/crcmod/) | Ray Buvel | MIT | CRC routines used by the UBOOT protocol code | `pip install crcmod` |

### Used while developing (not bundled)

| Project | Author / maintainer | License | What it was used for |
|---|---|---|---|
| [**jielie**](https://github.com/kagaimiq/jielie) | Andrey Grigoryev ([kagaimiq](https://github.com/kagaimiq)) | – | documentation of JieLi chips, boot ROM and USB key |
| [**ITU-T G.729**](https://www.itu.int/rec/T-REC-G.729) reference implementation | ITU-T | ITU-T software license | decoding / encoding the factory `.wtg` (G.729) tones |
| [**bcg729**](https://github.com/BelledonneCommunications/bcg729) | Belledonne Communications | GPL v3 | alternative G.729 encoder for `.wtg` experiments |
| [**ESP8266 Arduino core**](https://github.com/esp8266/Arduino) + [**Arduino IDE**](https://www.arduino.cc) | ESP8266 community, Arduino | LGPL 2.1 / GPL | building the NodeMCU UBOOT trigger sketch |
| [**Zadig**](https://zadig.akeo.ie) / libwdi | Pete Batard (Akeo) | GPL v3 | USB driver setup in the original manual flashing method |

### Vendor components (not open source)

| Component | From | Used for |
|---|---|---|
| AC696N SDK `AC696N_V160` | Zhuhai JieLi Technology | firmware source code base (`sdk\`) |
| JieLi toolchain 2.5.3 (`pi32` compiler, `isd_download` packer, loaders) | Zhuhai JieLi Technology | compiling and packing (`toolchain\JL\`, `sdk\cpu\br25\tools\`) |

> Licenses above are listed as published by each project; see each project's page for the full terms.
> All trademarks belong to their owners.

---

## License

The original work in this repository (build scripts, Flash Tool, helper tools, documentation and the
`custom:` changes in the SDK) is released under the **[MIT License](LICENSE)**.

Third-party components keep their own licenses: jl-uboot-tool (MIT), FFmpeg (GPL v3), GNU Make
(GPL v3), and the JieLi SDK and toolchain (proprietary, © Zhuhai JieLi Technology).
See [`LICENSE`](LICENSE) and [Credits](#credits) for details.

---

<sub>Chip: JieLi AC696N (BR25) · Flash: 256 KB</sub>
