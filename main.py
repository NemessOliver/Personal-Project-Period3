"""
Raspberry Pi Pico W - Smart Controller with AI Assistant (OOP)
===============================================================
  - Button 1 (GP27): starts Discord screen sharing
  - Button 2 (GP28): puts the laptop to sleep
  - Button 3 (GP26): ASK AI - smart contextual suggestions
"""

from machine import I2C, Pin, ADC
from lcd_api import LcdApi
from i2c_lcd import I2cLcd
import utime
import sys
import select


class Display:
    CHARS = {
        "monitor": bytearray([0x1F, 0x11, 0x11, 0x11, 0x1F, 0x04, 0x0E, 0x00]),
        "moon":    bytearray([0x00, 0x0E, 0x1C, 0x18, 0x18, 0x1C, 0x0E, 0x00]),
        "arrow":   bytearray([0x00, 0x04, 0x06, 0x1F, 0x1F, 0x06, 0x04, 0x00]),
        "check":   bytearray([0x00, 0x01, 0x03, 0x16, 0x1C, 0x08, 0x00, 0x00]),
        "zzz":     bytearray([0x00, 0x1F, 0x02, 0x04, 0x08, 0x1F, 0x00, 0x00]),
        "signal":  bytearray([0x00, 0x0E, 0x11, 0x04, 0x0A, 0x00, 0x04, 0x00]),
        "brain":   bytearray([0x00, 0x0E, 0x11, 0x15, 0x15, 0x11, 0x0E, 0x00]),
    }
    CHAR_SLOTS = {"monitor":0,"moon":1,"arrow":2,"check":3,"zzz":4,"signal":5,"brain":6}

    def __init__(self, sda_pin=0, scl_pin=1, i2c_addr=0x27, rows=2, cols=16):
        self.rows = rows
        self.cols = cols
        self._i2c = I2C(0, sda=Pin(sda_pin), scl=Pin(scl_pin), freq=400000)
        self._lcd = I2cLcd(self._i2c, i2c_addr, rows, cols)
        for name, slot in self.CHAR_SLOTS.items():
            self._lcd.custom_char(slot, self.CHARS[name])

    def clear(self):
        self._lcd.clear()

    def write_at(self, col, row, text):
        self._lcd.move_to(col, row)
        self._lcd.putstr(text)

    def icon_at(self, col, row, name):
        self._lcd.move_to(col, row)
        self._lcd.putchar(chr(self.CHAR_SLOTS[name]))

    def icon_and_text(self, row, icon_name, text):
        self.icon_at(0, row, icon_name)
        self._lcd.putstr(text)

    @staticmethod
    def pad(text, width=16):
        if len(text) < width:
            text = text + " " * (width - len(text))
        return text[:width]


class Button:
    def __init__(self, pin_number, pull=Pin.PULL_UP):
        self._pin = Pin(pin_number, Pin.IN, pull)
        self._active_low = (pull == Pin.PULL_UP)

    def is_pressed(self):
        return self._pin.value() == 0 if self._active_low else self._pin.value() == 1

    def wait_for_release(self):
        while self.is_pressed():
            utime.sleep_ms(20)
        utime.sleep_ms(50)


class SerialLink:
    def __init__(self):
        self._poll = select.poll()
        self._poll.register(sys.stdin, select.POLLIN)

    def send(self, command):
        sys.stdout.write(command + "\n")

    def receive(self):
        result = self._poll.poll(0)
        if result:
            line = sys.stdin.readline()
            if line:
                return line.strip()
        return None


class Animator:
    def __init__(self, display):
        self._display = display

    def screen_share(self):
        d = self._display
        d.clear()
        d.icon_and_text(0, "signal", " Sharing...")
        d.write_at(0, 1, "  Connecting    ")
        utime.sleep(0.5)
        for frame in [" [| .  .  . ]  "," [.  | .  . ]  "," [.  .  | . ]  "," [.  .  .  |]  "]:
            d.write_at(0, 1, frame)
            utime.sleep(0.3)
        for i in range(3):
            d.clear()
            d.icon_and_text(0, "signal", " Screen Share")
            d.write_at(0, 1, d.pad("  LIVE " + ">" * (i+1)))
            utime.sleep(0.4)
        d.clear()
        d.icon_and_text(0, "check", " Share Active!")
        d.icon_and_text(1, "monitor", " Broadcasting  ")
        utime.sleep(2)

    def sleep_mode(self):
        d = self._display
        d.clear()
        d.icon_and_text(0, "moon", " Sleep Mode   ")
        d.write_at(0, 1, "  Preparing...  ")
        utime.sleep(0.6)
        for i in range(1, 5):
            d.write_at(0, 1, d.pad(" " + "z"*i + " " + "Z"*max(0,i-1)))
            utime.sleep(0.4)
        for dots in ["...    ","....   ",".....  "]:
            d.write_at(0, 1, d.pad("  Dimming" + dots))
            utime.sleep(0.35)
        d.clear()
        d.icon_at(0, 0, "moon")
        d.icon_at(1, 0, "zzz")
        d.write_at(2, 0, " Good Night! ")
        d.write_at(0, 1, "  Sleeping...   ")
        utime.sleep(2)
        d.write_at(0, 1, "                ")
        utime.sleep(0.3)
        d.write_at(0, 0, "                ")
        utime.sleep(0.5)

    def ai_thinking(self):
        d = self._display
        d.clear()
        d.icon_and_text(0, "brain", " AI Thinking..")
        for i in range(4):
            d.write_at(0, 1, d.pad("  Analyzing" + "." * (i+1)))
            utime.sleep(0.4)

    def show_ai_suggestion(self, line1, line2):
        # shows a suggestion on the LCD (used by button press - 5 seconds)
        d = self._display
        d.clear()
        d.icon_at(0, 0, "brain")
        d.write_at(1, 0, d.pad(line1, 15))
        d.write_at(0, 1, d.pad(line2))
        utime.sleep(5)

    def show_auto_suggestion(self, line1, line2):
        # shows a suggestion on the LCD (auto mode - no blocking sleep)
        # the display stays until the next suggestion arrives
        d = self._display
        d.clear()
        d.icon_at(0, 0, "brain")
        d.write_at(1, 0, d.pad(line1, 15))
        d.write_at(0, 1, d.pad(line2))

    def show_alert(self, level, message):
        d = self._display
        if level == "CRIT":
            for _ in range(3):
                d.clear()
                d.write_at(0, 0, "!! AI  ALERT  !!")
                d.write_at(0, 1, d.pad(message))
                utime.sleep(0.5)
                d.clear()
                utime.sleep(0.3)
            d.clear()
            d.write_at(0, 0, "!! AI  ALERT  !!")
            d.write_at(0, 1, d.pad(message))
            utime.sleep(3)
        elif level == "GAME":
            d.clear()
            d.write_at(0, 0, ">> GAMING MODE<<")
            d.write_at(0, 1, d.pad(message))
            utime.sleep(1)
            for i in range(1, 9):
                d.write_at(0, 1, d.pad("  [" + "#"*i + "."*(8-i) + "]"))
                utime.sleep(0.25)
            d.clear()
            d.icon_and_text(0, "monitor", " Heavy Load! ")
            d.write_at(0, 1, "Turn on GameMode")
            utime.sleep(4)
        elif level == "WARN":
            d.clear()
            d.icon_and_text(0, "arrow", " AI Warning:  ")
            d.write_at(0, 1, d.pad(message))
            utime.sleep(4)
        else:
            d.clear()
            d.icon_and_text(0, "check", " System OK    ")
            d.write_at(0, 1, d.pad(message))
            utime.sleep(3)


class PicoController:
    def __init__(self):
        self._display = Display(sda_pin=0, scl_pin=1)
        self._btn_share = Button(pin_number=27)
        self._btn_sleep = Button(pin_number=28)
        self._btn_ai = Button(pin_number=26)
        self._serial = SerialLink()
        self._animator = Animator(self._display)
        # tracks when the last auto-suggestion was shown on the LCD
        self._auto_tip_time = 0
        # flag: True when an auto-suggestion is currently on screen
        self._showing_auto_tip = False

    def show_menu(self):
        self._display.clear()
        self._display.icon_at(0, 0, "monitor")
        self._display.write_at(1, 0, "B1:Share")
        self._display.icon_at(10, 0, "moon")
        self._display.write_at(11, 0, "B2:Zz")
        self._display.icon_and_text(1, "brain", " B3: Ask AI    ")

    def splash_screen(self):
        self._display.clear()
        self._display.icon_and_text(0, "arrow", " Pico Control ")
        self._display.icon_and_text(1, "brain", " AI Assistant  ")
        utime.sleep(1.5)

    def _handle_screen_share(self):
        self._btn_share.wait_for_release()
        self._serial.send("SCREEN_SHARE")
        self._animator.screen_share()
        self.show_menu()

    def _handle_sleep(self):
        self._btn_sleep.wait_for_release()
        self._serial.send("SLEEP")
        self._animator.sleep_mode()
        self.show_menu()

    def _handle_ai(self):
        self._btn_ai.wait_for_release()
        self._serial.send("AI_SUGGEST")
        self._animator.ai_thinking()
        for _ in range(50):
            msg = self._serial.receive()
            if msg and msg.startswith("AI_TIP:"):
                content = msg[7:]
                if "|" in content:
                    parts = content.split("|", 1)
                    self._animator.show_ai_suggestion(parts[0], parts[1])
                else:
                    self._animator.show_ai_suggestion(" Suggestion:", content)
                self.show_menu()
                return
            utime.sleep_ms(100)
        self._display.clear()
        self._display.icon_and_text(0, "arrow", " No Response  ")
        self._display.write_at(0, 1, " Check listener ")
        utime.sleep(2)
        self.show_menu()

    def _check_for_messages(self):
        # reads one message from serial and handles it
        # handles both system alerts AND auto AI suggestions
        msg = self._serial.receive()
        if msg is None:
            return
        # ── AUTO AI SUGGESTION (sent every 5 seconds by listener) ──
        if msg.startswith("AI_TIP:"):
            # parse the suggestion: format is "AI_TIP:header|suggestion"
            content = msg[7:]
            if "|" in content:
                parts = content.split("|", 1)
                # show it without blocking (no sleep - keeps buttons responsive)
                self._animator.show_auto_suggestion(parts[0], parts[1])
            else:
                self._animator.show_auto_suggestion(" Suggestion:", content)
            # record the time so we know when to switch back to the menu
            self._auto_tip_time = utime.ticks_ms()
            self._showing_auto_tip = True
        # ── SYSTEM ALERTS (critical, gaming, warning, ok) ──
        elif msg.startswith("ALERT_CRIT:"):
            self._animator.show_alert("CRIT", msg[11:])
            self.show_menu()
        elif msg.startswith("ALERT_GAME:"):
            self._animator.show_alert("GAME", msg[11:])
            self.show_menu()
        elif msg.startswith("ALERT_WARN:"):
            self._animator.show_alert("WARN", msg[11:])
            self.show_menu()
        elif msg.startswith("ALERT_OK:"):
            self._animator.show_alert("OK", msg[9:])
            self.show_menu()

    def run(self):
        self.splash_screen()
        self.show_menu()
        while True:
            # buttons are always checked first (highest priority)
            if self._btn_share.is_pressed():
                self._showing_auto_tip = False
                self._handle_screen_share()
            elif self._btn_sleep.is_pressed():
                self._showing_auto_tip = False
                self._handle_sleep()
            elif self._btn_ai.is_pressed():
                self._showing_auto_tip = False
                self._handle_ai()

            # always check for incoming messages (auto suggestions + alerts)
            # this runs every loop cycle so suggestions display in real time
            self._check_for_messages()

            # if an auto suggestion is on screen, switch back to menu after 3 sec
            # this gives 3s of suggestion + 2s of menu before the next tip arrives
            if self._showing_auto_tip:
                elapsed = utime.ticks_diff(utime.ticks_ms(), self._auto_tip_time)
                if elapsed > 3000:
                    self.show_menu()
                    self._showing_auto_tip = False

            utime.sleep_ms(50)


if __name__ == "__main__":
    controller = PicoController()
    controller.run()
