# Pico Smart Controller

A Raspberry Pi Pico W-based smart laptop controller with AI assistant. Three physical buttons and a 16x2 LCD let you control Discord screen sharing, put your laptop to sleep, and get real-time AI-powered suggestions — all over a single USB cable.

A background system monitor tracks CPU, RAM, GPU, battery, and temperature using a scikit-learn DecisionTreeClassifier for anomaly detection, with automatic alerts sent to the LCD.

---

## Features

### Button Controls
- **Button 1 (GP27)** — Start/stop Discord screen sharing (sends Ctrl+Shift+F9)
- **Button 2 (GP28)** — Put the laptop to sleep
- **Button 3 (GP26)** — Ask AI for a contextual suggestion on demand

### AI Smart Suggestions (automatic every 5 seconds)
- Spotify/YouTube/Netflix open + volume muted → "Unmute for audio"
- Media open + volume below 10% → "Turn up volume"
- After 10 PM → "Turn on Night Light"
- After 11 PM → "Time to sleep!"
- 2+ hours on laptop → "Take a break!"
- Browser open + RAM above 80% → "Close some tabs!"
- Game detected (or CPU+GPU both above 80%) → "Enable GameMode?"
- Discord open but not in voice → "Join a channel?"
- Battery full + still charging → "Unplug charger"
- Battery below 20% → "Charge soon"
- Battery below 10% → "Plug in NOW!"
- Morning (6–9 AM) → "Have a great day"
- Everything fine → Shows CPU/RAM/Battery summary

### System Monitor & ML Alerts
- Reads CPU, RAM, GPU, battery, and temperature every 10 seconds
- Saves snapshots to `system_history.json` for ML training
- DecisionTreeClassifier (scikit-learn) trains on system history
- **CPU temp ≥ 90°C** → CRITICAL flashing alert (bypasses cooldown)
- **CPU + GPU ≥ 80%** → Gaming Mode notification with loading bar
- **CPU ≥ 95% or RAM ≥ 95%** → CRITICAL alert
- **Battery ≤ 10%** → CRITICAL battery warning
- Normal warnings respect a 60-second cooldown to avoid LCD spam

### LCD Animations
- Screen share: connecting progress bar → "LIVE >>>" → "Broadcasting"
- Sleep: growing "zZz" letters → "Dimming..." → "Good Night!"
- AI: "Thinking..." with animated dots → suggestion display
- Alerts: flashing for critical, loading bar for gaming mode
- 7 custom CGRAM characters: monitor, moon, arrow, checkmark, zzz, signal, brain

---

## Components

| Component | Quantity | Notes |
|-----------|----------|-------|
| Raspberry Pi Pico W | 1 | Must be the **W** version (has USB serial support) |
| 16x2 I2C LCD Module | 1 | With PCF8574 backpack, I2C address **0x27** |
| Push buttons | 3 | Momentary tactile switches |
| Breadboard | 1 | For prototyping connections |
| Jumper wires | ~10 | Male-to-male for breadboard connections |
| USB cable | 1 | Micro-USB to connect Pico to laptop |

---

## Wiring / Pinout

```
Raspberry Pi Pico W
┌──────────────────────┐
│                      │
│  GP0 (SDA) ──────────┼──── LCD SDA
│  GP1 (SCL) ──────────┼──── LCD SCL
│                      │
│  GP26 ───────────────┼──── Button 3 (Ask AI) ──── GND
│  GP27 ───────────────┼──── Button 1 (Screen Share) ── GND
│  GP28 ───────────────┼──── Button 2 (Sleep) ──── GND
│                      │
│  3V3 ────────────────┼──── LCD VCC
│  GND ────────────────┼──── LCD GND
│                      │
│  USB ────────────────┼──── Laptop (serial + power)
│                      │
└──────────────────────┘
```

### LCD Connections
| LCD Pin | Pico Pin | Description |
|---------|----------|-------------|
| VCC | 3V3 (Pin 36) | Power supply |
| GND | GND (Pin 38) | Ground |
| SDA | GP0 (Pin 1) | I2C data line |
| SCL | GP1 (Pin 2) | I2C clock line |

### Button Connections
Each button connects between a GPIO pin and GND. Internal pull-up resistors are enabled in software — no external resistors needed.

| Button | GPIO Pin | Function |
|--------|----------|----------|
| Button 1 | GP27 (Pin 32) | Discord Screen Share |
| Button 2 | GP28 (Pin 34) | Laptop Sleep |
| Button 3 | GP26 (Pin 31) | Ask AI |

---

## Setup

### 1. Flash MicroPython on the Pico W

1. Hold the **BOOTSEL** button on the Pico and plug it into your laptop via USB
2. It appears as a USB drive — drag the latest [MicroPython UF2 file](https://micropython.org/download/RPI_PICO_W/) onto it
3. The Pico reboots automatically

### 2. Upload Pico Files

Open **Thonny** (set interpreter to MicroPython - Raspberry Pi Pico):

1. Copy these files to the Pico (Save As → Raspberry Pi Pico):
   - `main.py` — main controller code
   - `lcd_api.py` — HD44780 LCD API library
   - `i2c_lcd.py` — I2C LCD driver for PCF8574
2. The Pico runs `main.py` automatically on boot

### 3. Install Python Packages on Laptop

Open PowerShell **as Administrator** and run:

```
pip install pyserial keyboard psutil scikit-learn
pip install pycaw comtypes
pip install GPUtil
```

| Package | Required? | Purpose |
|---------|-----------|---------|
| pyserial | Yes | USB serial communication with Pico |
| keyboard | Yes | Global hotkeys for Discord (needs Admin) |
| psutil | Yes | CPU, RAM, battery, temperature monitoring |
| scikit-learn | Yes | DecisionTreeClassifier for anomaly detection |
| pycaw + comtypes | Recommended | Volume/mute detection for smart suggestions |
| GPUtil | Optional | NVIDIA GPU monitoring |

### 4. Run the Listener

**Important:** Close Thonny first — only one program can use the COM port at a time.

```
cd path\to\your\project
python listener.py
```

Run as **Administrator** (required for the `keyboard` library to send global hotkeys).

The listener auto-detects the Pico's COM port. If it fails, check Device Manager → Ports for the correct COM number and set it manually at the top of `listener.py`:

```python
COM_PORT = "COM3"  # change to your port
```

---

## File Structure

```
├── main.py              # Pico W controller (MicroPython) - runs on the Pico
├── listener.py          # Windows laptop listener (Python) - runs on the laptop
├── lcd_api.py           # HD44780 LCD API library (upload to Pico)
├── i2c_lcd.py           # I2C LCD driver for PCF8574 (upload to Pico)
├── system_history.json  # Auto-generated: ML training data
└── README.md
```

### Files on the Pico (upload via Thonny)
- `main.py`, `lcd_api.py`, `i2c_lcd.py`

### Files on the Laptop
- `listener.py` (run with `python listener.py`)

---

## Configuration

All settings are at the top of `listener.py`:

```python
COM_PORT = None               # Auto-detect (or set manually like "COM3")
BAUD_RATE = 115200            # Must match Pico (don't change)
MONITOR_INTERVAL = 10         # System check interval (seconds)
ALERT_COOLDOWN = 60           # Min seconds between LCD alerts
AUTO_SUGGEST_INTERVAL = 5     # AI suggestion interval (seconds)
DISCORD_SHARE_HOTKEY = "ctrl+shift+f9"  # Change if using a different Discord keybind
```

### Alert Thresholds

```python
THRESHOLDS = {
    "cpu_warn": 80,       # CPU warning at 80%
    "cpu_crit": 95,       # CPU critical at 95%
    "ram_warn": 85,       # RAM warning at 85%
    "ram_crit": 95,       # RAM critical at 95%
    "battery_warn": 20,   # Battery warning at 20%
    "battery_crit": 10,   # Battery critical at 10%
    "temp_warn": 80,      # Temperature warning at 80°C
    "temp_crit": 90,      # Temperature CRITICAL at 90°C
    "gaming_cpu": 80,     # Gaming detection: CPU >= 80%
    "gaming_gpu": 80,     # AND GPU >= 80%
}
```

---

## How It Works

### Communication Flow

```
[Button Press] → Pico sends command (e.g. "SCREEN_SHARE") → USB Serial → Laptop executes action
                                                                          ↓
[LCD Display] ← Pico receives response ← USB Serial ← Laptop sends "AI_TIP:header|suggestion"
```

### AI System

The AI uses two techniques:

1. **Rule-based Smart Suggestions** — The `SmartAssistant` class scans all open windows (using Windows `EnumWindows` API), checks volume/mute state (using `pycaw`), reads battery/time/running processes, and picks the most relevant suggestion using a priority system.

2. **ML Anomaly Detection** — The `AIAnalyzer` class trains a `DecisionTreeClassifier` on system snapshots with 5 features (CPU, RAM, battery, temperature, GPU). Temperature safety checks always override the ML model. No internet or API keys required — everything runs locally.

### OOP Structure

**Pico (main.py):** Display, Button, SerialLink, Animator, PicoController

**Laptop (listener.py):** SmartAssistant, SystemMonitor, SystemHistory, AIAnalyzer

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "Access denied" on COM port | Close Thonny/VS Code — only one program can use the port |
| Pico not detected | Check Device Manager → Ports for the correct COM number |
| Discord screen share not working | Make sure Discord keybind is set to Ctrl+Shift+F9 in Discord Settings → Keybinds |
| Screen share minimises Discord | This is expected — the hotkey is global, no window focusing needed |
| Buttons not responding | Check wiring: each button should connect GPIO pin to GND |
| LCD shows garbage | Check I2C wiring (SDA/SCL) and address (0x27) |
| Volume detection returns None | Install `pycaw` and `comtypes`: `pip install pycaw comtypes` |
| "pip install keyboard" needs admin | Run PowerShell as Administrator |
| listener.py shows `[AUDIO] Test FAILED` | Pycaw 2025+ compatibility — make sure you have the latest `listener.py` |

---

## Technologies

- **MicroPython** — Runs on the Pico W
- **Python 3** — Runs on the Windows laptop
- **I2C Protocol** — Communication between Pico and LCD
- **USB Serial** — Bidirectional communication between Pico and laptop
- **scikit-learn** — DecisionTreeClassifier for anomaly detection
- **psutil** — System monitoring (CPU, RAM, battery, temperature)
- **pycaw** — Windows audio/volume state detection
- **keyboard** — OS-level global hotkey simulation
- **ctypes / EnumWindows** — Scans all open windows for app detection
- **GPUtil** — NVIDIA GPU monitoring
