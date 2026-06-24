# test_single_z.py
# Interactive bring-up probe for a SINGLE freshly-assembled Z-axis motor.
#
# Unlike bridge.py this opens exactly one USB2CAN adapter (no X, no paired
# Z partner) so a new Z assembly can be exercised on its own. Auto-homing
# is OFF by default: on unverified wiring a home pass can slam the carriage
# into the wrong end-stop, so jog direction and limit switches are checked
# by hand first, one command at a time.
#
# Run (on the host that has the adapter — the NUC / Docker, or Windows):
#   python claude_test/test_single_z.py
#
# Commands at the prompt:
#   +        jog in the user-facing "+" direction
#   -        jog in the user-facing "-" direction
#   0 / s    stop (soft ramp)
#   io       read the limit-switch / IO port state
#   m <mm>   absolute move to <mm> (e.g. "m 50")
#   h        run homing (only after jog direction is confirmed safe!)
#   q        stop and quit

import os
import sys

# mks_motor.py lives in the project root, one level up from claude_test/.
# Add it to the path so this probe runs whether invoked from the root or
# from inside claude_test/.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mks_motor import MKSMotor, prepare_usb_nodes, release_ftdi_sio

# ── Configuration ─────────────────────────────────────────────────────────
# Leave SERIAL = None to grab the only connected adapter (index 0). Set it
# to an explicit FTDI serial if more than one adapter is plugged in.
SERIAL = None

JOG_SPEED_RPM = 120   # keep slow for first power-up; 10~3000
JOG_ACCEL     = 0     # 0~255

# Direction flag applied to jog, matching bridge.py's Z_INVERT. Flip this
# if "+" drives the carriage the wrong way during the first jog test.
Z_INVERT = False

# F5 absolute-move sign flip. The production Z uses True because its limit
# wires were physically swapped. A brand-new assembly may not be swapped
# yet — confirm with a small "m" move and flip if it goes the wrong way.
Z_COORD_INVERT = True

# Homing direction byte (matches bridge.py HOME_DIR_Z). Only used by "h".
HOME_DIR_Z = 0x00

# Absolute-move speed / accel as a percentage of the motor maximums.
MOVE_SPEED_PCT = 10
MOVE_ACCEL_PCT = 0
# ─────────────────────────────────────────────────────────────────────────


def open_motor():
    """Open the single Z adapter and put it in SR_vFOC mode.

    Returns:
        A ready MKSMotor, or None if setup did not complete.
    """
    # These node/driver fixups are Linux/Docker-only; skip on Windows.
    if sys.platform.startswith("linux"):
        print("Refreshing USB device nodes (FTDI)...")
        prepare_usb_nodes()
        print("Releasing ftdi_sio from FTDI adapters...")
        release_ftdi_sio()

    print("Opening single Z motor...")
    motor = MKSMotor.open(serial=SERIAL, coord_invert=Z_COORD_INVERT)

    print("Setting up motor (SR_vFOC mode)...")
    if not motor.setup():
        print("[WARN] setup did not confirm — check CAN wiring, power, 500k.")

    # Arm the limit switches so jog/move stop at the end-stops even though
    # we are not homing. Same composite 0x90 command home() would send.
    motor.enable_endstops(direction=HOME_DIR_Z)
    print("Endstops armed (no homing). Ready.\n")
    return motor


def print_help():
    print(
        "Commands: '+' jog+ | '-' jog- | '0'/'s' stop | 'io' read limits | "
        "'m <mm>' move | 'h' home | 'q' quit"
    )


def handle(motor, line):
    """Dispatch one prompt line to the motor.

    Args:
        motor: The MKSMotor under test.
        line: Raw user input.

    Returns:
        False to request quit, True to keep looping.
    """
    cmd = line.strip().lower()
    if cmd in ("q", "quit", "exit"):
        return False

    if cmd == "+":
        MKSMotor.jog_start([motor], True, Z_INVERT, JOG_SPEED_RPM, JOG_ACCEL)
    elif cmd == "-":
        MKSMotor.jog_start([motor], False, Z_INVERT, JOG_SPEED_RPM, JOG_ACCEL)
    elif cmd in ("0", "s", "stop", ""):
        MKSMotor.jog_stop([motor], JOG_ACCEL)
    elif cmd == "io":
        at_limit = motor._is_at_limit()
        print(f"  at_limit={at_limit} (a closed switch reads as at-limit)")
    elif cmd == "h":
        print("Homing - confirm the carriage can reach the home switch "
              "safely first.")
        motor.home(direction=HOME_DIR_Z)
    elif cmd.startswith("m"):
        parts = cmd.split()
        if len(parts) != 2:
            print("  usage: m <mm>   e.g. 'm 50'")
        else:
            try:
                mm = int(parts[1])
            except ValueError:
                print(f"  bad distance: {parts[1]!r}")
            else:
                motor.move_to(mm, MOVE_SPEED_PCT, MOVE_ACCEL_PCT)
    else:
        print(f"  unknown command: {cmd!r}")
        print_help()
    return True


def main():
    """Run the interactive single-Z bring-up loop."""
    motor = open_motor()
    print_help()
    try:
        while True:
            try:
                line = input("z> ")
            except EOFError:
                break
            try:
                if not handle(motor, line):
                    break
            except ConnectionError as e:
                # A single motor has no paired partner to protect, but a
                # comms drop still means the command did not land — stop
                # and let the user re-check wiring.
                print(f"[CAN] {e}")
                try:
                    motor.emergency_stop()
                except ConnectionError:
                    print("[CAN] stop also failed - CUT POWER and check the bus.")
    except KeyboardInterrupt:
        pass
    finally:
        print("\nStopping motor...")
        try:
            MKSMotor.jog_stop([motor], JOG_ACCEL)
        except ConnectionError:
            pass
        motor.close()
        print("Done.")


if __name__ == "__main__":
    main()
