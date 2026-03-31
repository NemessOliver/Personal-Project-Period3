"""
Raspberry Pi Pico W - Discord & Sleep Controller
==================================================
Hardware:
  - LCD 16x2 via I2C (SDA=GP0, SCL=GP1, addr 0x27)
  - Button 1 (Screen Share) on GP27
  - Button 2 (Sleep Mode)  on GP28

Communicates with Windows laptop over USB serial.
Sends "SCREEN_SHARE\n" or "SLEEP\n" commands.
"""

from machine import I2C, Pin, ADC
from lcd_api import LcdApi
from i2c_lcd import I2cLcd
import utime
import sys

# ── LCD Setup ────────────────────────────────────────────────
I2C_ADDR   = 0x27
NROWS      = 2
NCOLUMNS   = 16

i2c = I2C(0, sda=Pin(0), scl=Pin(1), freq=400000)
lcd = I2cLcd(i2c, I2C_ADDR, NROWS, NCOLUMNS)

# ── Custom Characters (8 pixels tall) ────────────────────────
# Screen/monitor icon
CHAR_MONITOR = bytearray([0x1F, 0x11, 0x11, 0x11, 0x1F, 0x04, 0x0E, 0x00])
# Moon/sleep icon
CHAR_MOON    = bytearray([0x00, 0x0E, 0x1C, 0x18, 0x18, 0x1C, 0x0E, 0x00])
# Arrow right
CHAR_ARROW   = bytearray([0x00, 0x04, 0x06, 0x1F, 0x1F, 0x06, 0x04, 0x00])
# Check mark
CHAR_CHECK   = bytearray([0x00, 0x01, 0x03, 0x16, 0x1C, 0x08, 0x00, 0x00])
# Zzz sleep animation frame
CHAR_ZZZ     = bytearray([0x00, 0x1F, 0x02, 0x04, 0x08, 0x1F, 0x00, 0x00])
# Signal/broadcast icon
CHAR_SIGNAL  = bytearray([0x00, 0x0E, 0x11, 0x04, 0x0A, 0x00, 0x04, 0x00])

lcd.custom_char(0, CHAR_MONITOR)
lcd.custom_char(1, CHAR_MOON)
lcd.custom_char(2, CHAR_ARROW)
lcd.custom_char(3, CHAR_CHECK)
lcd.custom_char(4, CHAR_ZZZ)
lcd.custom_char(5, CHAR_SIGNAL)

# ── Buttons Setup (active LOW with internal pull-up) ─────────
btn_share = Pin(27, Pin.IN, Pin.PULL_UP)
btn_sleep = Pin(28, Pin.IN, Pin.PULL_UP)

def pad(text, width=16):
    """Pad a string with spaces to fill the LCD row (MicroPython has no ljust)."""
    if len(text) < width:
        text = text + " " * (width - len(text))
    return text[:width]


def wait_for_release(btn):
    """Block until the button is released, with debounce delay."""
    while btn.value() == 0:
        utime.sleep_ms(20)
    utime.sleep_ms(50)  # extra settle time after release


def send_command(cmd):
    """Send a command string to the Windows listener over USB serial."""
    sys.stdout.write(cmd + "\n")


def show_menu():
    """Display the main menu on the LCD."""
    lcd.clear()
    lcd.move_to(0, 0)
    lcd.putchar(chr(0))          # monitor icon
    lcd.putstr(" B1:ScreenShare")
    lcd.move_to(0, 1)
    lcd.putchar(chr(1))          # moon icon
    lcd.putstr(" B2:Sleep Mode ")


def animation_screen_share():
    """Animation when screen share button is pressed."""
    lcd.clear()

    # Frame 1: Initiating
    lcd.move_to(0, 0)
    lcd.putchar(chr(5))          # signal icon
    lcd.putstr(" Sharing...")
    lcd.move_to(0, 1)
    lcd.putstr("  Connecting    ")
    utime.sleep(0.5)

    # Frame 2-4: Broadcasting animation
    frames = [" [| .  .  . ]  ", " [.  | .  . ]  ", " [.  .  | . ]  ", " [.  .  .  |]  "]
    for frame in frames:
        lcd.move_to(0, 1)
        lcd.putstr(frame)
        utime.sleep(0.3)

    # Frame 5: Signal radiating
    for i in range(3):
        lcd.clear()
        lcd.move_to(0, 0)
        lcd.putchar(chr(5))
        lcd.putstr(" Screen Share")
        lcd.move_to(0, 1)
        dots = ">" * (i + 1)
        lcd.putstr(pad("  LIVE " + dots))
        utime.sleep(0.4)

    # Final: Success
    lcd.clear()
    lcd.move_to(0, 0)
    lcd.putchar(chr(3))          # check mark
    lcd.putstr(" Share Active!")
    lcd.move_to(0, 1)
    lcd.putchar(chr(0))          # monitor
    lcd.putstr(" Broadcasting  ")
    utime.sleep(2)


def animation_sleep():
    """Animation when sleep button is pressed."""
    lcd.clear()

    # Frame 1: Preparing
    lcd.move_to(0, 0)
    lcd.putchar(chr(1))          # moon
    lcd.putstr(" Sleep Mode   ")
    lcd.move_to(0, 1)
    lcd.putstr("  Preparing...  ")
    utime.sleep(0.6)

    # Frame 2-4: Zzz growing animation
    for i in range(1, 5):
        lcd.move_to(0, 1)
        z_text = " " + "z" * i + " " + "Z" * max(0, i - 1)
        lcd.putstr(pad(z_text))
        utime.sleep(0.4)

    # Frame 5: Dimming effect
    msgs = ["  Dimming...    ", "  Dimming....   ", "  Dimming.....  "]
    for msg in msgs:
        lcd.move_to(0, 1)
        lcd.putstr(msg)
        utime.sleep(0.35)

    # Final: Goodnight
    lcd.clear()
    lcd.move_to(0, 0)
    lcd.putchar(chr(1))          # moon
    lcd.putchar(chr(4))          # zzz
    lcd.putstr(" Good Night! ")
    lcd.move_to(0, 1)
    lcd.putstr("  Sleeping...   ")
    utime.sleep(2)

    # Fade out: clear display row by row
    lcd.move_to(0, 1)
    lcd.putstr("                ")
    utime.sleep(0.3)
    lcd.move_to(0, 0)
    lcd.putstr("                ")
    utime.sleep(0.5)


# ── Startup Splash ───────────────────────────────────────────
lcd.clear()
lcd.move_to(0, 0)
lcd.putchar(chr(2))              # arrow
lcd.putstr(" Pico Control ")
lcd.move_to(0, 1)
lcd.putstr("  Starting...   ")
utime.sleep(1.5)

show_menu()

# ── Main Loop ────────────────────────────────────────────────
while True:
    if btn_share.value() == 0:
        wait_for_release(btn_share)      # wait until finger lifts
        send_command("SCREEN_SHARE")
        animation_screen_share()
        show_menu()

    elif btn_sleep.value() == 0:
        wait_for_release(btn_sleep)      # wait until finger lifts
        send_command("SLEEP")
        animation_sleep()
        show_menu()

    utime.sleep_ms(50)