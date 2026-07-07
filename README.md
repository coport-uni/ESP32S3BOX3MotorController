# Motor Controller

ESP32-S3-BOX-3 based controller for MKS SERVO57D closed-loop stepper motors.
An LVGL touch UI on the device captures jog input, and a PC-side bridge
script drives the motors over CAN through USB2CAN adapters.

## System architecture (Bridge mode)

```
┌──────────────────────┐   USB    ┌──────────────────────┐  USB2CAN  ┌──────────────┐
│  ESP32-S3-BOX-3      │ Serial   │  PC                  │ Adapter   │  MKS SERVO57D│
│                      │ 115200   │                      │  ×3       │              │
│  • LVGL touch UI     │ ───────► │  bridge.py           │ ────────► │  Z_A         │
│  • Button events     │          │  ├─ mks_motor.py     │           │  Z_B         │
│  • CMD:Z+/Z-/X+/...  │          │  └─ Serial reader    │           │  X (SERIAL_X)│
└──────────────────────┘          └──────────────────────┘           └──────────────┘

The bridge picks adapters by FTDI chip serial — only X needs an explicit
serial (`SERIAL_X` in [bridge.py](bridge.py)); the two Z adapters drive
paired motors and are assigned automatically from whatever's left.
```

- **ESP32 firmware** ([main/](main/)): Handles display output and touch
  input, and emits ASCII commands like `CMD:Z+\n`, `CMD:X-\n` over USB
  serial. **It does not speak CAN.**
- **PC bridge** ([bridge.py](bridge.py), [mks_motor.py](mks_motor.py)):
  Reads serial lines and sends CAN frames to each motor through its
  dedicated USB2CAN adapter.

## Per-environment file map

Quick reference of which file/command to use on each host. Detailed steps
follow in the sections below.

| Concern | Windows (PowerShell) | Linux / Docker (bash) |
|---------|----------------------|------------------------|
| One-time build env install | ESP-IDF Windows installer | [setup_docker.sh](setup_docker.sh) |
| Per-terminal IDF activation | `$env:IDF_PATH` set by installer | `source <IDF_DIR>/export.sh` |
| Firmware build / flash | `idf.py -p COM<N> flash monitor` | `idf.py -p /dev/ttyACM0 flash monitor` |
| List USB2CAN ports | `python CAN2USBAdapterDeviceRecognition.py` (D2XX) | `pyftdi` one-liner — see "Verify USB2CAN" below |
| Run PC bridge | `launch_bridge.bat` (double-click) | `python3 bridge.py` (after `pip install -r requirements.txt`) |
| FTDI driver / permission fix | Zadig → **libusbK** per adapter — see ["Windows: one-time USB2CAN driver setup"](#windows-one-time-usb2can-driver-setup-zadig--libusb) | host udev rule — see [SETUP_UBUNTU.md](SETUP_UBUNTU.md) |

## Build / Flash

The project runs on both Windows and Linux. Pick the section that matches your
host.

### Windows (PowerShell)

```powershell
idf.py set-target esp32s3            # one-time after build/ is deleted
idf.py build
idf.py -p COM<N> flash monitor       # flash + serial (Ctrl+] to exit)
idf.py menuconfig                    # adjust BSP / LVGL / framework options
```

### Linux / Docker

In each new terminal, activate ESP-IDF first:

```bash
source /root/.espressif/v6.0.1/esp-idf/export.sh   # or your IDF install path
```

Then build / flash from the project root:

```bash
idf.py set-target esp32s3
idf.py build
idf.py -p /dev/ttyACM0 flash monitor
```

For first-time Linux/Docker setup of the firmware build environment, see
[setup_docker.sh](setup_docker.sh). Host-side notes (udev rule, etc.) are
collected in [SETUP_UBUNTU.md](SETUP_UBUNTU.md).

In bridge mode the firmware has no project-specific menuconfig options —
jog speed, acceleration, motor port mapping, and direction inversion all
live at the top of [bridge.py](bridge.py) on the PC side.

## Running the PC bridge

> The bridge shares the COM port with `idf.py monitor`. Close the monitor
> before launching the bridge.

### Windows: one-time USB2CAN driver setup (Zadig + libusb)

> **Windows only — skip this section on Linux / Docker.** On Linux the
> pyftdi/libusb backend is already in place (`pip install -e ".[bridge]"`
> pulls `pyftdi`, which uses the system `libusb-1.0`), so there is **no
> Zadig / libusbK / D2XX** step. The only thing in pyftdi's way is the
> kernel `ftdi_sio` driver, which `release_ftdi_sio()` detaches at bridge
> startup (`prepare_usb_nodes()` rebuilds the stale `/dev/bus/usb` nodes).
> If `Ftdi.list_devices()` returns **0** on Linux it means **no adapter is
> plugged in** (or `ftdi_sio`/stale nodes) — *not* a missing backend; see
> the Linux/Docker troubleshooting entry below.

`bridge.py` / `mks_motor.py` talk to the USB2CAN adapters through
**pyftdi**, which is a **libusb**-based library. Windows binds the FTDI
D2XX / VCP (COM-port) driver to these adapters by default, and libusb
**cannot open** a device held by that driver — you'll get
`libusb_open ... NOT_SUPPORTED` (or `No backend available` when the
libusb DLL itself is missing). Fix it once per adapter:

1. **Install the libusb backend** (in addition to the bridge deps):
   ```powershell
   pip install -r requirements.txt   # pyserial + pyftdi
   pip install libusb                 # ships libusb-1.0.dll for pyftdi
   ```
   If pyftdi still reports `No backend available`, make sure
   `libusb-1.0.dll` is on `PATH` (the `libusb` package bundles it under
   its own package directory).
2. **Swap the driver with [Zadig](https://zadig.akeo.ie/)** (run as
   administrator):
   - **Options → List All Devices**
   - select each USB2CAN adapter (USB ID **`0403 6001`**)
   - choose **`libusbK`**, then **Replace Driver**
     (⚠️ **WinUSB does *not* work** with these adapters — it installs but
     every transfer fails with `NOT_SUPPORTED`)
   - unplug/replug the adapter so it re-enumerates

   Repeat for **every** adapter (each Z and X). A newly plugged adapter
   needs this once.

> **Do not** run Zadig on the ESP32-S3-BOX-3 — it's a CDC device, not
> `0403 6001`. Only replace the driver on the USB2CAN adapters.

Trade-off: once an adapter is on libusbK it is **no longer a COM port**,
so the D2XX-based `CAN2USBAdapterDeviceRecognition.py` and the NTREX
USB2CAN UI utility can't see it. Read serials with the `pyftdi` one-liner
(below), and do any adapter bitrate/filter configuration in the UI
utility **before** switching to libusbK.

### First-time setup: identify the X adapter serial

USB2CAN adapter (FTDI FT232R family, VID:PID `0403:6001`) enumeration order
**changes between runs** depending on plug order and which USB hub they sit
behind. To survive that, the bridge picks adapters by **FTDI chip serial
number**, not by enumeration index — so once you record the X adapter's
serial in `SERIAL_X`, the mapping is stable across reboots.

To find which serial belongs to the X adapter (one-time per hardware
swap), disconnect everything except the X adapter and run:

**Windows** — `CAN2USBAdapterDeviceRecognition.py` uses D2XX, which only
sees the adapter **before** it's switched to libusbK (see "Windows:
one-time USB2CAN driver setup"). Run it before the driver swap:
```powershell
python CAN2USBAdapterDeviceRecognition.py
```
Already on libusbK? Use the `pyftdi` one-liner shown under Linux below —
it works identically on Windows.

**Linux / Docker** ([CAN2USBAdapterDeviceRecognition.py](CAN2USBAdapterDeviceRecognition.py)
uses the proprietary D2XX library which is unreliable inside containers —
use this `pyftdi` one-liner instead):
```bash
python3 -c "
from pyftdi.ftdi import Ftdi
for i,(u,_) in enumerate(Ftdi.list_devices()):
    print(f'index={i}  serial={u.sn}')
"
```

With only the X adapter plugged in you should see exactly one entry, e.g.:

```
index=0  serial=NTAMU6TO
```

Set `SERIAL_X` in [bridge.py](bridge.py) to that string. Z adapters don't
need to be identified — `bridge.py` opens whichever two FTDI adapters
remain and uses them as the paired Z motors. If you ever physically
relabel the X adapter, repeat this step.

> **Caveat — "the remaining two = Z" only holds with one gantry per host.**
> `MKSMotor.open_xz()` names X by serial and grabs *whichever two other
> FTDI adapters are present* as Z. That is correct only when the host has
> **exactly this gantry's three adapters** on it. If a single machine ever
> drives **more than one** XZ gantry (e.g. this driver reused for several
> cells on one NUC), `Ftdi.list_devices()` returns *all* gantries' adapters
> and "the remaining two" can pick up **another gantry's Z**. In that case,
> either run **one gantry per host**, or identify **all three** adapters by
> serial (X + both Z) so each gantry opens only its own — don't rely on the
> leftover-two shortcut.

**Single-adapter bring-up.** To exercise one freshly-assembled motor on its
own (no X, no paired Z), open a single adapter with
`MKSMotor.open(serial=…)` instead of `open_xz()` — see
[`claude_test/test_single_z.py`](claude_test/test_single_z.py), which jogs /
moves / homes one motor a command at a time with auto-homing off.

### Launch

**Windows:**

```powershell
python bridge.py
```

Or, for one-click launch from the desktop, double-click
[launch_bridge.bat](launch_bridge.bat). The script `cd`s to its own folder
and runs `python bridge.py`, so it works even from a desktop shortcut.

To put it on the desktop: right-click [launch_bridge.bat](launch_bridge.bat)
→ **Create shortcut** → drag the resulting `.lnk` to the desktop.

**Linux / Docker:**

One-time per Python env (conda env or venv), install the bridge deps:

```bash
pip install -r requirements.txt   # pyserial + pyftdi
```

Then every run:

```bash
python3 bridge.py
```

`bridge.py` (and `CVMeasure.py`) call `prepare_usb_nodes()` and
`release_ftdi_sio()` at startup, so each run automatically:

1. Rebuilds stale device nodes from sysfs — `/dev/bus/usb/<bus>/<dev>`
   (FTDI adapters) and `/dev/ttyACM*` (ESP32 CDC serial) — because the
   container's `/dev` is its own tmpfs and doesn't receive host USB
   hotplug events.
2. Detaches `ftdi_sio` from every FTDI interface so `pyftdi` can
   enumerate cleanly (the host kernel auto-binds `ftdi_sio` to FTDI
   devices on every USB enumeration).

A host-level udev rule on the NUC can eliminate step 2 permanently —
see [SETUP_UBUNTU.md](SETUP_UBUNTU.md) for the rule. Without it the
in-process detach above keeps things working.

#### Before launching (every time)

- **Close any serial monitor** holding `/dev/ttyACM0` (or COM<N> on Windows)
  — it shares the port with the bridge.
- **Plug in all three USB2CAN adapters and the ESP32-S3-BOX-3** before
  starting. Missing X surfaces as `RuntimeError: X adapter (serial=...)
  not connected`; missing Z adapter surfaces as `Need 2 Z adapters`.
- **Verify `SERIAL_X`** in [bridge.py](bridge.py) matches the physical
  X adapter (only needed when hardware changes — see the previous
  section).

The Windows `.bat` ends with `pause`, so error messages stay on screen until
you press a key. The Linux `.sh` runs in the current terminal; output stays
visible.

Defaults (edit at the top of [bridge.py](bridge.py) if needed):

| Setting | Default | Description |
|---------|---------|-------------|
| `ESP32_PORT` | `/dev/ttyACM0` (Linux) / `COM6` (Windows) | ESP32 USB serial port |
| `ESP32_BAUD` | `115200` | Serial baud rate |
| `SERIAL_X` | `'NTAMU6TO'` | FTDI chip serial of the X-axis adapter; Z adapters are auto-assigned from whatever remains |
| `JOG_SPEED_RPM` | `200` | Jog speed (10–3000) |
| `JOG_ACCEL` | `0` | Jog acceleration (0–255) |
| `Z_INVERT` / `X_INVERT` | `False` | Flip the physical rotation direction |
| `HOMING_ENABLED` | `True` | Run `home_all()` on startup. Set False when bringing up new wiring so a wrong direction won't slam the mechanism into an end-stop |
| `HOME_DIR_Z` / `HOME_DIR_X` | `0x00` / `0x00` | Direction byte sent to MKS `0x90`. Picks which limit switch (the one in this direction of travel) becomes the origin. Both axes home off the `0x00`-end limit on this rig |

## Folder layout

```
motor_controller/
├── main/                  ESP32 firmware sources
│   ├── main.c             app_main: display → motor_cmd → UI
│   ├── ui.c / ui.h        LVGL touch UI
│   └── motor_cmd.c / .h   Button event → ASCII command on USB serial
├── bridge.py              PC-side serial→CAN bridge
├── mks_motor.py           MKS SERVO57D CAN protocol wrapper (pyftdi-based)
├── CAN2USBAdapterDeviceRecognition.py
│                          USB2CAN adapter port-number probe (Windows / D2XX)
├── launch_bridge.bat      Windows: double-click launcher for bridge.py
├── requirements.txt       Python deps for the bridge (pyserial + pyftdi);
│                          `pip install -r requirements.txt` once per env
├── setup_docker.sh        Linux: minimal ESP-IDF setup inside a build container
├── SETUP_UBUNTU.md        Linux host setup notes (udev rule, dialout)
├── sdkconfig.defaults     BOX-3 hardware defaults (PSRAM, flash, fonts)
├── idf_component.yml      ESP-IDF component dependencies (BSP)
├── CLAUDE.md              Working notes for Claude Code
└── ToDo.md                Task log
```

## Hardware

- **MCU board**: ESP32-S3-BOX-3 (320×240 LCD, capacitive touch)
- **Motors**: MKS SERVO57D × 3 (2× Z, 1× X)
- **CAN interface**: One USB2CAN adapter per motor on the PC side
- **CAN bus speed**: 500 Kbps (MKS factory default)
- **Termination**: 120 Ω at each end of the CAN bus (motor end + USB2CAN
  end). Powered-off CAN_H↔CAN_L should read ≈ 60 Ω.

## Serial command protocol

One ASCII line per command, terminated with `\n` (ESP32 → PC).

| Command | Meaning |
|---------|---------|
| `CMD:Z+` / `CMD:Z-` | Start Z-axis jog in positive/negative direction (Z_A + Z_B in parallel) |
| `CMD:Z0` | Stop Z axis |
| `CMD:X+` / `CMD:X-` | Start X-axis jog |
| `CMD:X0` | Stop X axis |
| `CMD:HOME` | Home all axes (uses `HOME_DIR_Z` / `HOME_DIR_X` per axis) |

Any other line from the ESP32 is silently ignored by `bridge.py`.

## Troubleshooting

### General
- **Flash fails / device not detected**: Check that the USB-C cable
  carries data lines. The BOX-3 needs the USB-C **data** port.
- **`bridge.py` can't open the serial port**: `idf.py monitor` may still
  be holding the same port.
- **Button press moves the wrong axis**: the X adapter's serial doesn't
  match `SERIAL_X`. Re-run the helper from "First-time setup: identify
  the X adapter serial" and update `SERIAL_X` in `bridge.py`.
- **Motor turns the wrong way**: toggle `Z_INVERT` / `X_INVERT` in
  `bridge.py` (or fix the wiring once and leave the flag False).
- **Homing moves toward the wrong end**: flip `HOME_DIR_Z` or
  `HOME_DIR_X` between `0x00` and `0x01`.
- **First opposite-direction jog after hitting an end-stop is ignored**:
  fixed in `mks_motor.py` — `jog()` queries IO state (0x34) and pre-sends
  an absorbed F6 when a limit is closed. If you still see this, the
  active-low limit interpretation may be inverted for your wiring; check
  the comment in `_is_at_limit()`.
- **No CAN response**: Check the bus termination (with all devices
  powered off, CAN_H↔CAN_L should measure ≈ 60 Ω).
- **`[SETUP] FAILED` / `No response for 0x82`**: MKS firmware occasionally
  drops the first command after a fresh CAN connection. `setup()` retries
  each command 3 times; persistent failure usually means motor power,
  wiring, or termination — not software.

### Windows specific
- **`ValueError: No backend available`**: pyftdi can't find the libusb
  DLL. `pip install libusb` and make sure `libusb-1.0.dll` is on `PATH`
  (see "Windows: one-time USB2CAN driver setup").
- **`NotImplementedError: Operation not supported or unimplemented on
  this platform` / `libusb_open ... NOT_SUPPORTED`**: the adapter is
  still on the FTDI D2XX/VCP (or WinUSB) driver. Switch it to **libusbK**
  with Zadig — WinUSB is *not* sufficient for these adapters.

### Linux / Docker specific
- **`ModuleNotFoundError: No module named 'serial'` / `pyftdi`**: the
  active Python env doesn't have the deps yet. Activate your conda env
  / venv and run `pip install -r requirements.txt` once.
- **`usb.core.USBError: [Errno 19] No such device`** during
  `MKSMotor.open`: container `/dev/bus/usb/<bus>/<dev>` is stale.
  `bridge.py` and `CVMeasure.py` rebuild these at startup via
  `prepare_usb_nodes()` — if you wrote your own driver script, call
  that helper from `mks_motor.py` too.
- **`The device has no langid`**: same root cause as above (stale
  `/dev/bus/usb` nodes) — `libusb_get_string` can't talk to a device
  whose node doesn't exist anymore.
- **`ftdi.open` fails after enumeration succeeds**: `ftdi_sio` rebound
  to the adapter between unbind and open. `release_ftdi_sio()` runs
  at script startup, but a host-level udev rule (see
  [SETUP_UBUNTU.md](SETUP_UBUNTU.md)) is the permanent fix.
- **`Ftdi.list_devices()` returns 0 on Linux** (or `RuntimeError: X
  adapter ... not connected`): this is **not** a driver/backend problem —
  libusb is used directly on Linux (no Zadig). It means **no `0403:6001`
  adapter is actually on the bus**, or `ftdi_sio` is still bound / the
  `/dev/bus/usb` nodes are stale. Check with `lsusb | grep 0403`; if the
  adapter is physically present, `prepare_usb_nodes()` + `release_ftdi_sio()`
  (run at bridge startup) rebuild the nodes and detach the driver. The
  libusb backend itself is fine as long as `pyftdi` imports.
