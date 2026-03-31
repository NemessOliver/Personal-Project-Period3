"""
Windows Listener Script - Receives commands from Pico W over USB serial
========================================================================
Install dependencies:
    pip install pyserial pyautogui

Usage:
    1. Plug in the Pico W via USB
    2. Find its COM port (Device Manager > Ports)
    3. Run:  python listener.py
       (or edit COM_PORT below if auto-detect doesn't work)

IMPORTANT - Discord Screen Share Setup:
    Before using Button 1, set a custom keybind in Discord:
    Discord > Settings > Keybinds > Add a Keybind
      - Action: "Toggle Screen Share"
      - Keybind: Ctrl+Shift+F9  (or whatever you prefer)
    Then update DISCORD_SHARE_HOTKEY below to match.
"""

import serial
import serial.tools.list_ports
import subprocess
import time
import sys

try:
    import keyboard
except ImportError:
    print("ERROR: keyboard not installed. Run: pip install keyboard")
    sys.exit(1)

# ── Configuration ────────────────────────────────────────────
COM_PORT = None                # Set to e.g. "COM5" to skip auto-detect
BAUD_RATE = 115200

# Discord screen share keybind - must match what you set in Discord settings
# Default suggestion: Ctrl+Shift+F9
DISCORD_SHARE_HOTKEY = ["ctrl", "shift", "F9"]


def find_pico_port():
    """Auto-detect the Pico W serial port."""
    ports = serial.tools.list_ports.comports()
    for port in ports:
        desc = (port.description or "").lower()
        hwid = (port.hwid or "").lower()
        # Pico typically shows as "USB Serial Device" or has Raspberry Pi VID
        if "2e8a" in hwid or "pico" in desc or "usb serial" in desc:
            print(f"  Found Pico on {port.device} ({port.description})")
            return port.device
    # If nothing specific found, list all available ports
    if ports:
        print("  Could not auto-detect Pico. Available ports:")
        for p in ports:
            print(f"    {p.device} - {p.description}")
        print(f"  Trying first port: {ports[0].device}")
        return ports[0].device
    return None


def focus_discord():
    """Bring Discord window to the foreground using Windows API."""
    import ctypes
    import ctypes.wintypes

    user32 = ctypes.windll.user32
    EnumWindows = user32.EnumWindows
    GetWindowTextW = user32.GetWindowTextW
    IsWindowVisible = user32.IsWindowVisible
    ShowWindow = user32.ShowWindow
    SetForegroundWindow = user32.SetForegroundWindow

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
    found_hwnd = [None]

    def enum_callback(hwnd, lParam):
        if IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                GetWindowTextW(hwnd, buf, length + 1)
                if "discord" in buf.value.lower():
                    found_hwnd[0] = hwnd
                    return False  # stop enumerating
        return True

    EnumWindows(WNDENUMPROC(enum_callback), 0)

    if found_hwnd[0]:
        SW_RESTORE = 9
        ShowWindow(found_hwnd[0], SW_RESTORE)
        SetForegroundWindow(found_hwnd[0])
        time.sleep(0.7)
        return True
    return False


def do_screen_share():
    """
    Trigger Discord screen share via keyboard shortcut.

    Discord keybinds are GLOBAL - they work regardless of which window
    is focused. No need to bring Discord to the foreground.
    You MUST set a matching keybind in Discord Settings > Keybinds.
    """
    print("  [ACTION] Triggering Discord screen share...")
    keyboard.send("ctrl+shift+f9")
    print("  [DONE] Screen share hotkey sent!")


def do_sleep():
    """Put the Windows laptop into sleep mode."""
    print("  [ACTION] Putting laptop to sleep in 2 seconds...")
    time.sleep(2)  # Small delay so user sees the LCD animation
    # rundll32 approach for sleep (0 = sleep not hibernate, 1 = force, 0 = no wake events)
    subprocess.run(
        ["rundll32.exe", "powrprof.dll,SetSuspendState", "0", "1", "0"],
        shell=False
    )
    print("  [DONE] Sleep command sent.")


def main():
    global COM_PORT

    print("=" * 50)
    print("  Pico W Controller - Windows Listener")
    print("=" * 50)

    # Find serial port
    if COM_PORT is None:
        print("\nAuto-detecting Pico W...")
        COM_PORT = find_pico_port()
        if COM_PORT is None:
            print("ERROR: No serial ports found. Is the Pico plugged in?")
            sys.exit(1)

    print(f"\nConnecting to {COM_PORT} at {BAUD_RATE} baud...")

    try:
        ser = serial.Serial(COM_PORT, BAUD_RATE, timeout=1)
        print(f"Connected! Listening for commands...\n")
        print("  Button 1 (GP27) -> Discord Screen Share")
        print("  Button 2 (GP28) -> Laptop Sleep")
        print("  Press Ctrl+C to stop\n")
        print("-" * 50)

        while True:
            if ser.in_waiting > 0:
                line = ser.readline().decode("utf-8", errors="ignore").strip()

                if not line:
                    continue

                timestamp = time.strftime("%H:%M:%S")
                print(f"\n[{timestamp}] Received: {line}")

                if line == "SCREEN_SHARE":
                    do_screen_share()
                elif line == "SLEEP":
                    do_sleep()
                else:
                    print(f"  [UNKNOWN] Ignoring: {line}")

            time.sleep(0.05)

    except serial.SerialException as e:
        print(f"\nSerial error: {e}")
        print("Check that the Pico is plugged in and no other program is using the port.")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n\nStopped by user. Goodbye!")
        ser.close()


if __name__ == "__main__":
    main()