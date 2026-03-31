"""Implements a HD44780 character LCD connected via PCF8574 on I2C."""

from lcd_api import LcdApi
from machine import I2C
import time

DEFAULT_I2C_ADDR = 0x27

MASK_RS = 0x01
MASK_RW = 0x02
MASK_E = 0x04
SHIFT_BACKLIGHT = 3
SHIFT_DATA = 4


class I2cLcd(LcdApi):
    """Implements a HD44780 character LCD connected via PCF8574 on I2C."""

    def __init__(self, i2c, i2c_addr, num_lines, num_columns):
        self.i2c = i2c
        self.i2c_addr = i2c_addr
        self.i2c.writeto(self.i2c_addr, bytearray([0]))
        time.sleep_ms(20)
        # Send reset 3 times
        self.hal_write_init_nibble(self.LCD_FUNCTION_RESET)
        time.sleep_ms(5)
        self.hal_write_init_nibble(self.LCD_FUNCTION_RESET)
        time.sleep_ms(1)
        self.hal_write_init_nibble(self.LCD_FUNCTION_RESET)
        time.sleep_ms(1)
        # Put LCD into 4-bit mode
        self.hal_write_init_nibble(self.LCD_FUNCTION)
        time.sleep_ms(1)
        LcdApi.__init__(self, num_lines, num_columns)
        cmd = self.LCD_FUNCTION
        if num_lines > 1:
            cmd |= self.LCD_FUNCTION_2LINES
        self.hal_write_command(cmd)

    def hal_write_init_nibble(self, nibble):
        """Writes an initialization nibble to the LCD."""
        byte = ((nibble >> 4) & 0x0f) << SHIFT_DATA
        self.i2c.writeto(self.i2c_addr, bytearray([byte | MASK_E]))
        self.i2c.writeto(self.i2c_addr, bytearray([byte]))

    def hal_backlight_on(self):
        """Allows the hal layer to turn the backlight on."""
        self.i2c.writeto(self.i2c_addr, bytearray([1 << SHIFT_BACKLIGHT]))

    def hal_backlight_off(self):
        """Allows the hal layer to turn the backlight off."""
        self.i2c.writeto(self.i2c_addr, bytearray([0]))

    def hal_write_command(self, cmd):
        """Write a command to the LCD."""
        self.hal_write_byte(cmd, 0)

    def hal_write_data(self, data):
        """Write data to the LCD."""
        self.hal_write_byte(data, MASK_RS)

    def hal_write_byte(self, byte, rs):
        """Write a byte to the LCD in 4-bit mode."""
        if self.backlight:
            bl = 1 << SHIFT_BACKLIGHT
        else:
            bl = 0
        # High nibble
        high = (((byte >> 4) & 0x0f) << SHIFT_DATA) | bl | rs
        # Low nibble
        low = ((byte & 0x0f) << SHIFT_DATA) | bl | rs
        # Write high nibble
        self.i2c.writeto(self.i2c_addr, bytearray([high | MASK_E]))
        self.i2c.writeto(self.i2c_addr, bytearray([high]))
        # Write low nibble
        self.i2c.writeto(self.i2c_addr, bytearray([low | MASK_E]))
        self.i2c.writeto(self.i2c_addr, bytearray([low]))
        if byte <= 3:
            time.sleep_ms(5)