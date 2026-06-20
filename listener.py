"""
Windows Listener with AI Smart Assistant
==========================================
Listens for Pico commands over USB serial, monitors the system
in the background, and generates smart AI suggestions on demand.

When Button 3 (AI_SUGGEST) is pressed on the Pico, this script:
  - Checks what app is currently in the foreground
  - Checks if the volume is muted
  - Checks the time of day (night light, break reminders)
  - Checks the battery and charging state
  - Tracks how long the laptop has been running
  - Reads CPU, GPU, RAM, and temperature

Then picks the most relevant tip and sends it back to the LCD.

Required packages:
  pip install pyserial keyboard psutil pycaw comtypes scikit-learn GPUtil

Run as Administrator (needed for the keyboard library):
  python listener.py
"""

# ── Standard library imports ──
# serial lets us talk to the Pico over USB
import serial
# list_ports helps auto-detect which COM port the Pico is on
import serial.tools.list_ports
# subprocess runs system commands like putting the laptop to sleep
import subprocess
# time gives us sleep() and timestamps
import time
# sys lets us exit the script cleanly on errors
import sys
# json reads/writes the history file where snapshots are saved
import json
# os checks if files exist on disk
import os
# datetime gets the current date and time
from datetime import datetime
# ctypes lets us call Windows API functions directly (for active window title)
import ctypes
# wintypes has Windows-specific type definitions used by ctypes
import ctypes.wintypes

# ── Required packages (script won't work without these) ──

# keyboard library sends global hotkeys that work even in fullscreen apps
# unlike pyautogui, keyboard hooks at the OS driver level so Discord sees it
try:
    import keyboard
except ImportError:
    # if keyboard is not installed, show a helpful error and stop
    print("ERROR: pip install keyboard")
    sys.exit(1)

# psutil reads system info like CPU usage, RAM, battery, and temperature
try:
    import psutil
except ImportError:
    # if psutil is not installed, show a helpful error and stop
    print("ERROR: pip install psutil")
    sys.exit(1)

# ── Optional packages (script still works without these) ──

# GPUtil reads NVIDIA GPU stats (usage %, temperature)
# if no NVIDIA card or not installed, we fall back to other methods
try:
    import GPUtil
    # flag so we know GPU monitoring is available
    GPU_AVAILABLE = True
except ImportError:
    # no GPU monitoring - that's okay, we just skip GPU checks
    GPU_AVAILABLE = False

# pycaw lets us check if the system volume is muted or how loud it is
# this is needed for the "YouTube is open but sound is muted" suggestion
try:
    # cast and POINTER are ctypes helpers needed by pycaw internally
    from ctypes import cast, POINTER
    # CLSCTX_ALL tells Windows we want the default audio device
    from comtypes import CLSCTX_ALL
    # AudioUtilities finds the speakers, IAudioEndpointVolume controls volume
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    # flag so we know volume checking is available
    AUDIO_AVAILABLE = True
except ImportError:
    # no volume checking - AI suggestions about muted audio won't work
    AUDIO_AVAILABLE = False
    print("  [INFO] Install pycaw for volume detection: pip install pycaw comtypes")

# scikit-learn gives us machine learning (DecisionTreeClassifier)
# used to learn patterns in system usage and predict anomalies
try:
    from sklearn.tree import DecisionTreeClassifier
    # flag so we know ML is available
    ML_AVAILABLE = True
except ImportError:
    # no ML - threshold-based alerts still work fine
    ML_AVAILABLE = False


# ══════════════════════════════════════════════════════════════
#  CONFIGURATION - change these values to customize behavior
# ══════════════════════════════════════════════════════════════

# COM_PORT is set to None so the script auto-detects the Pico
# change this to something like "COM5" if auto-detect fails
COM_PORT = None

# baud rate must match what the Pico uses (115200 is standard for MicroPython)
BAUD_RATE = 115200

# file where system snapshots are saved for ML training
HISTORY_FILE = "system_history.json"

# how often (in seconds) to check CPU/RAM/battery/temp
MONITOR_INTERVAL = 10

# minimum seconds between sending alerts to the LCD
# prevents the LCD from being spammed with warnings
ALERT_COOLDOWN = 60

# the Discord keybind for screen sharing
# change this if a different shortcut is set in Discord settings
DISCORD_SHARE_HOTKEY = "ctrl+shift+f9"

# how often (in seconds) to auto-send an AI suggestion to the LCD
# the Pico will display each suggestion automatically
AUTO_SUGGEST_INTERVAL = 5

# thresholds that decide when to trigger warnings or critical alerts
THRESHOLDS = {
    "cpu_warn": 80,       # CPU at 80% = warning
    "cpu_crit": 95,       # CPU at 95% = critical
    "ram_warn": 85,       # RAM at 85% = warning
    "ram_crit": 95,       # RAM at 95% = critical
    "battery_warn": 20,   # battery at 20% = warning
    "battery_crit": 10,   # battery at 10% = critical
    "temp_warn": 80,      # CPU temperature 80C = warning
    "temp_crit": 90,      # CPU temperature 90C = CRITICAL (safety!)
    "gaming_cpu": 80,     # CPU >= 80% AND GPU >= 80% = gaming detected
    "gaming_gpu": 80,
}


# ══════════════════════════════════════════════════════════════
#  SMART AI ASSISTANT CLASS
#  This is the brain behind the "Ask AI" button (Button 3)
# ══════════════════════════════════════════════════════════════

class SmartAssistant:
    """
    Generates contextual suggestions when the user presses Button 3.
    Analyzes the current state of the laptop and picks the most
    relevant tip to display on the 16x2 LCD screen.
    """

    def __init__(self):
        # record when the listener started so we can track session length
        self._session_start = time.time()

    def _get_volume_control(self):
        """
        Gets the Windows volume control interface.
        Handles both old pycaw (returns raw IMMDevice) and
        new pycaw 2025+ (wraps it in an AudioDevice object).
        """
        devices = AudioUtilities.GetSpeakers()
        # new pycaw wraps the device in AudioDevice which has a _dev attribute
        # old pycaw returns the raw IMMDevice directly which has Activate
        raw_device = getattr(devices, '_dev', devices)
        interface = raw_device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        return volume

    def get_active_window(self):
        """
        Uses Windows API to get the title of the currently focused window.
        Returns the title in lowercase so we can search for keywords.
        """
        try:
            # GetForegroundWindow returns a handle to whatever window is on top
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            # GetWindowTextLengthW tells us how long the title is
            length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
            # create a buffer (empty string) big enough to hold the title
            buf = ctypes.create_unicode_buffer(length + 1)
            # GetWindowTextW copies the window title into our buffer
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
            # return it lowercase so "YouTube" and "youtube" both match
            return buf.value.lower()
        except Exception:
            # if anything goes wrong, return empty string (no window detected)
            return ""

    def get_all_window_titles(self):
        """
        Scans ALL open windows on the system (not just the foreground one).
        Returns one big lowercase string with all window titles joined together.
        This way we can detect Spotify even when PowerShell is in the foreground.
        """
        # list to collect all window titles
        titles = []
        try:
            # define the callback function type that Windows expects
            # EnumWindows calls this function once for every open window
            WNDENUMPROC = ctypes.WINFUNCTYPE(
                ctypes.c_bool,                    # return type (True = keep going)
                ctypes.POINTER(ctypes.c_int),     # hwnd (window handle)
                ctypes.POINTER(ctypes.c_int)      # lParam (extra data, not used)
            )

            def enum_callback(hwnd, lParam):
                # only check windows that are actually visible on screen
                if ctypes.windll.user32.IsWindowVisible(hwnd):
                    # get the length of this window's title
                    length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        # create a buffer and copy the title into it
                        buf = ctypes.create_unicode_buffer(length + 1)
                        ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
                        # add the lowercase title to our list
                        titles.append(buf.value.lower())
                # return True to keep iterating through windows
                return True

            # call EnumWindows which loops through every window
            ctypes.windll.user32.EnumWindows(WNDENUMPROC(enum_callback), 0)
        except Exception:
            pass
        # join all titles into one big string separated by spaces
        return " ".join(titles)

    def is_muted(self):
        """
        Checks if the system audio is muted using the pycaw library.
        Returns True if muted, False if not, None if we can't check.
        """
        # if pycaw is not installed, we can't check the volume
        if not AUDIO_AVAILABLE:
            return None
        try:
            # use the helper that works with both old and new pycaw
            volume = self._get_volume_control()
            # GetMute() returns 1 if muted, 0 if not
            return volume.GetMute() == 1
        except Exception as e:
            # print the actual error so we can debug it
            print(f"  [AUDIO ERROR] is_muted failed: {e}")
            return None

    def get_volume_level(self):
        """
        Gets the current volume level as a float from 0.0 (silent) to 1.0 (max).
        Returns None if we can't check.
        """
        # if pycaw is not installed, we can't check
        if not AUDIO_AVAILABLE:
            return None
        try:
            # use the helper that works with both old and new pycaw
            volume = self._get_volume_control()
            # GetMasterVolumeLevelScalar returns 0.0 to 1.0
            return volume.GetMasterVolumeLevelScalar()
        except Exception as e:
            # print the actual error so we can debug it
            print(f"  [AUDIO ERROR] get_volume failed: {e}")
            return None

    def get_running_apps(self):
        """
        Gets a set of all running process names on the system.
        Used to detect if specific apps (Discord, games, etc.) are running.
        """
        # use a set so each app name only appears once
        apps = set()
        # iterate over every running process
        for proc in psutil.process_iter(['name']):
            try:
                # add the process name in lowercase
                apps.add(proc.info['name'].lower())
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                # some system processes can't be read - skip them
                pass
        return apps

    def hours_in_use(self):
        """
        Calculates how many hours the listener has been running.
        Used for break reminders (e.g., "take a break after 2 hours").
        """
        # subtract start time from current time, convert seconds to hours
        return (time.time() - self._session_start) / 3600

    def generate_suggestion(self):
        """
        The main AI function - analyzes everything and returns the best tip.
        Returns a tuple: (header, suggestion) where both are short strings
        that fit on the 16-character LCD rows.

        Priority system (lower number = more important):
        1 = Safety critical (battery dying, overheating)
        2 = Important warnings
        3 = Media context (YouTube muted, past bedtime)
        4 = Time-based (night light, break reminder)
        5-6 = App-specific (gaming, Discord, browser tabs)
        7-8 = Nice-to-know (battery full, morning greeting)
        9 = General status (everything is fine)
        """
        # get the current time for time-based suggestions
        now = datetime.now()
        hour = now.hour

        # get the title of the focused window (for app-specific checks)
        window = self.get_active_window()

        # IMPORTANT: also get ALL window titles joined into one string
        # this catches apps like Spotify even when another window is focused
        all_windows = self.get_all_window_titles()

        # check if the volume is muted and what level it's at
        muted = self.is_muted()
        vol = self.get_volume_level()

        # get a list of all running apps
        apps = self.get_running_apps()

        # get the battery status (percent, plugged in or not)
        battery = psutil.sensors_battery()

        # measure CPU usage over 0.5 seconds (shorter than the monitor's 1s)
        cpu = psutil.cpu_percent(interval=0.5)

        # check GPU usage if available
        gpu = 0
        if GPU_AVAILABLE:
            try:
                # get a list of all GPUs
                gpus = GPUtil.getGPUs()
                if gpus:
                    # load is 0.0 to 1.0, multiply by 100 to get percentage
                    gpu = gpus[0].load * 100
            except Exception:
                pass

        # this list stores all possible suggestions as (priority, header, message)
        # lower priority number = more urgent = shown first
        suggestions = []

        # ── PRIORITY 1: BATTERY CHECKS ──
        # only check if there IS a battery and it's NOT plugged in
        if battery and not battery.power_plugged:
            if battery.percent <= 10:
                # battery is critically low - this is the most urgent suggestion
                suggestions.append((1, " BATTERY!", "Plug in NOW:%d%%" % int(battery.percent)))
            elif battery.percent <= 20:
                # battery is getting low - important but not emergency
                suggestions.append((2, " Low Battery", "Charge soon:%d%%" % int(battery.percent)))

        # ── PRIORITY 2: MEDIA + VOLUME CONTEXT ──
        # check if a media app is open (YouTube, Netflix, Spotify, etc.)
        # IMPORTANT: we check THREE sources to make sure we catch it:
        # 1. ALL window titles (not just foreground - catches background Spotify)
        # 2. Running process names (catches Spotify.exe even without a visible title)
        # 3. Foreground window title (catches YouTube in a browser tab)
        media_keywords = ["youtube", "netflix", "spotify", "twitch",
                          "vlc", "video", "music", "prime video", "disney"]
        # check ALL window titles (this is the key fix - not just foreground)
        has_media_window = any(kw in all_windows for kw in media_keywords)
        # also check running process names using substring match
        # "spotify" matches "spotify.exe", "Spotify.exe", etc.
        media_proc_keywords = ["spotify", "vlc", "itunes", "musicbee",
                               "foobar", "aimp", "winamp", "wmplayer"]
        has_media_process = any(
            any(kw in proc_name for kw in media_proc_keywords)
            for proc_name in apps
        )
        # media is detected if found in ANY of the three sources
        has_media = has_media_window or has_media_process
        # debug print so we can see what's happening in the terminal
        if has_media:
            print(f"  [AI] Media detected! Window:{has_media_window} Process:{has_media_process} Muted:{muted} Vol:{vol}")

        # media is open AND the volume is muted - probably not intended
        if has_media and muted:
            suggestions.append((3, " Sound Muted!", "Unmute for audio"))
        # media is open AND volume is very low (below 10%)
        elif has_media and vol is not None and vol < 0.1:
            suggestions.append((3, " Volume Low!", "Turn up volume"))

        # ── PRIORITY 3: TIME-BASED SUGGESTIONS ──
        # after 10 PM or before 6 AM: suggest turning on night light
        if hour >= 22 or hour < 6:
            suggestions.append((4, " Late Night", "Turn on NightLt"))

        # after 11 PM or before 5 AM: even stronger - suggest going to bed
        if hour >= 23 or hour < 5:
            suggestions.append((3, " Past Bedtime!", "Time to sleep!"))

        # between 6 AM and 9 AM: show a friendly morning greeting
        if 6 <= hour < 9:
            suggestions.append((8, " Good Morning!", "Have a great day"))

        # ── PRIORITY 4: BREAK REMINDER ──
        # check how many hours the listener has been running
        hours = self.hours_in_use()
        # 2+ hours without a break - strong suggestion
        if hours >= 2:
            suggestions.append((4, " Long Session", "Take a break!"))
        # 1+ hours - gentle suggestion
        elif hours >= 1:
            suggestions.append((7, " 1hr+ Session", "Stretch a bit!"))

        # ── PRIORITY 5: APP-SPECIFIC SUGGESTIONS ──
        # check if Discord is open (in any window, not just foreground)
        if "discord" in all_windows or "discord.exe" in apps:
            # if not in a voice channel, maybe suggest joining one
            if "voice" not in all_windows and "call" not in all_windows:
                suggestions.append((6, " Discord Open", "Join a channel?"))

        # check if a game is open by looking for common game names
        # uses all_windows so it works even if the game is behind another window
        game_keywords = ["steam", "epic games", "riot", "valorant",
                         "minecraft", "fortnite", "overwatch", "league"]
        has_game = any(kw in all_windows for kw in game_keywords)
        # gaming detected either by app name or by high CPU+GPU together
        if has_game or (cpu > 80 and gpu > 80):
            suggestions.append((5, " Gaming Mode", "Enable GameMode?"))

        # check if browser is open AND RAM usage is high
        # uses all_windows so it catches background browser windows too
        browser_keywords = ["chrome", "firefox", "edge", "opera", "brave"]
        has_browser = any(kw in all_windows for kw in browser_keywords)
        # get current RAM usage percentage
        ram = psutil.virtual_memory().percent
        # browser open + RAM over 80% = probably too many tabs
        if has_browser and ram > 80:
            suggestions.append((5, " RAM High:%d%%" % int(ram), "Close some tabs!"))

        # ── PRIORITY 6: SYSTEM HEALTH ──
        # CPU over 90% is a problem no matter what app is running
        if cpu > 90:
            suggestions.append((2, " CPU High:%d%%" % int(cpu), "Close heavy apps"))

        # battery is full AND still plugged in - can unplug to save battery health
        if battery and battery.power_plugged and battery.percent >= 95:
            suggestions.append((7, " Battery Full", "Unplug charger"))

        # ── PRIORITY 7: FALLBACK ──
        # if no issues were found, show a general "all good" status
        if not suggestions:
            # build a short status string with CPU, RAM, and battery
            bat_str = "%d%%" % int(battery.percent) if battery else "N/A"
            suggestions.append((9, " All Good!", "CPU%d RAM%d B%s" % (int(cpu), int(ram), bat_str)))

        # sort all suggestions by priority (lowest number = most important first)
        suggestions.sort(key=lambda x: x[0])

        # pick the highest priority (first in the sorted list)
        best = suggestions[0]
        # trim to fit the LCD: header max 15 chars, suggestion max 16 chars
        return best[1][:15], best[2][:16]


# ══════════════════════════════════════════════════════════════
#  SYSTEM MONITOR CLASS
#  Reads CPU, RAM, battery, temperature, and GPU stats
# ══════════════════════════════════════════════════════════════

class SystemMonitor:
    """
    Takes a snapshot of the system's current state.
    Tries multiple methods to read temperature and GPU info
    because not every laptop supports every method.
    """

    def snapshot(self):
        """
        Reads all system stats and returns them as a dictionary.
        Uses fallback methods for temperature and GPU if the primary
        method is not available on this machine.
        """
        # measure CPU usage over 1 second (gives accurate reading)
        cpu = psutil.cpu_percent(interval=1)

        # get RAM usage info (total, used, percent, etc.)
        ram = psutil.virtual_memory()

        # get battery info (percent, plugged in, time remaining)
        battery = psutil.sensors_battery()

        # ── CPU TEMPERATURE ──
        # start with -1 which means "not available"
        cpu_temp = -1
        try:
            # psutil.sensors_temperatures() works on Linux but not always on Windows
            temps = psutil.sensors_temperatures()
            if temps:
                # try common sensor names used by different CPUs
                for sn in ["coretemp", "k10temp", "cpu_thermal", "cpu-thermal"]:
                    if sn in temps:
                        # found a matching sensor, grab the first reading
                        cpu_temp = temps[sn][0].current
                        break
                # if none of the known names matched, try the first available sensor
                if cpu_temp == -1 and temps:
                    cpu_temp = temps[list(temps.keys())[0]][0].current
        except (AttributeError, NotImplementedError, OSError):
            # psutil temperature reading not supported on this system
            pass

        # if psutil didn't work, try Windows WMI (Management Instrumentation)
        if cpu_temp == -1:
            try:
                # run a PowerShell command to read temperature from WMI
                r = subprocess.run(
                    ["powershell", "-Command",
                     "(Get-CimInstance MSAcpi_ThermalZoneTemperature "
                     "-Namespace root/wmi).CurrentTemperature"],
                    capture_output=True, text=True, timeout=5)
                if r.returncode == 0 and r.stdout.strip():
                    # WMI returns temp in tenths of Kelvin, convert to Celsius
                    # formula: (raw / 10) - 273.15
                    cpu_temp = (float(r.stdout.strip().split("\n")[0]) / 10.0) - 273.15
            except Exception:
                # PowerShell command failed or timed out
                pass

        # ── GPU STATS ──
        # start with -1 which means "not available"
        gpu_percent = -1
        gpu_temp = -1
        if GPU_AVAILABLE:
            try:
                # GPUtil.getGPUs() returns a list of NVIDIA GPUs
                gpus = GPUtil.getGPUs()
                if gpus:
                    # load is 0.0 to 1.0, multiply by 100 for percentage
                    gpu_percent = gpus[0].load * 100
                    # GPU temperature in Celsius
                    gpu_temp = gpus[0].temperature
            except Exception:
                # GPU reading failed (driver issue, no NVIDIA card, etc.)
                pass

        # build the result dictionary with all the readings
        result = {
            "cpu_percent": cpu,
            "ram_percent": ram.percent,
            "cpu_temp": round(cpu_temp, 1),         # round to 1 decimal
            "gpu_percent": round(gpu_percent, 1),
            "gpu_temp": round(gpu_temp, 1),
            "battery_percent": -1,                  # default: not available
            "battery_plugged": True,                 # default: assume plugged in
            "timestamp": datetime.now().isoformat(), # save when this was taken
        }
        # only update battery fields if a battery exists (desktops don't have one)
        if battery is not None:
            result["battery_percent"] = battery.percent
            result["battery_plugged"] = battery.power_plugged
        return result


# ══════════════════════════════════════════════════════════════
#  SYSTEM HISTORY CLASS
#  Saves snapshots to a JSON file so the ML model can learn
# ══════════════════════════════════════════════════════════════

class SystemHistory:
    """
    Keeps a record of system snapshots in a JSON file.
    Each snapshot gets a label (NORMAL, WARNING, CRITICAL, GAMING)
    which is used to train the machine learning model.
    """

    def __init__(self, filepath, max_entries=1000):
        # path to the JSON file where history is stored
        self._filepath = filepath
        # maximum number of entries to keep (prevents file from growing forever)
        self._max_entries = max_entries
        # the actual list of snapshots
        self._history = []
        # try to load existing data from the file
        self._load()

    def _load(self):
        """Load previously saved snapshots from the JSON file."""
        # check if the file exists before trying to read it
        if os.path.exists(self._filepath):
            try:
                # open the file and parse the JSON data
                with open(self._filepath, "r") as f:
                    self._history = json.load(f)
                print(f"  [AI] Loaded {len(self._history)} snapshots")
            except (json.JSONDecodeError, IOError):
                # file is corrupted or can't be read, start fresh
                self._history = []

    def _save(self):
        """Save the current history list to the JSON file."""
        with open(self._filepath, "w") as f:
            json.dump(self._history, f)

    def add_snapshot(self, snap):
        """
        Adds a new snapshot to the history and labels it.
        Labels are based on the threshold values defined at the top.
        Returns the label string (NORMAL, WARNING, CRITICAL, or GAMING).
        """
        # extract the values we need for labeling
        cpu = snap["cpu_percent"]
        ram = snap["ram_percent"]
        bat = snap["battery_percent"]
        temp = snap["cpu_temp"]
        gpu = snap["gpu_percent"]

        # start with NORMAL and check if something is wrong
        label = "NORMAL"

        # CRITICAL: temperature, CPU, or RAM is dangerously high
        if temp >= THRESHOLDS["temp_crit"] or cpu >= THRESHOLDS["cpu_crit"] or ram >= THRESHOLDS["ram_crit"]:
            label = "CRITICAL"
        # CRITICAL: battery is about to die (and not plugged in)
        elif 0 <= bat <= THRESHOLDS["battery_crit"]:
            label = "CRITICAL"
        # GAMING: both CPU and GPU are working hard
        elif cpu >= THRESHOLDS["gaming_cpu"] and gpu >= THRESHOLDS["gaming_gpu"]:
            label = "GAMING"
        # WARNING: something is elevated but not dangerous yet
        elif temp >= THRESHOLDS["temp_warn"] or cpu >= THRESHOLDS["cpu_warn"] or ram >= THRESHOLDS["ram_warn"]:
            label = "WARNING"
        # WARNING: battery is getting low
        elif 0 <= bat <= THRESHOLDS["battery_warn"]:
            label = "WARNING"

        # add the snapshot data and its label to the history list
        self._history.append({
            "cpu": cpu, "ram": ram, "battery": bat,
            "temp": temp, "gpu": gpu, "label": label
        })

        # if the list is too long, keep only the most recent entries
        if len(self._history) > self._max_entries:
            self._history = self._history[-self._max_entries:]

        # save the updated history to disk
        self._save()
        return label

    def count(self):
        """Returns how many snapshots are stored."""
        return len(self._history)


# ══════════════════════════════════════════════════════════════
#  AI ANALYZER CLASS
#  Uses machine learning to detect anomalies + threshold rules
# ══════════════════════════════════════════════════════════════

class AIAnalyzer:
    """
    Analyzes system snapshots using both threshold-based rules
    and a scikit-learn DecisionTreeClassifier.
    Temperature checks always run because they are safety-critical.
    """

    def __init__(self, history):
        # keep a reference to the history so we can access training data
        self._history = history
        # the ML model starts as None until we have enough data to train
        self._model = None
        # track the last alert level to detect changes (e.g., OK -> WARN)
        self._last_label = "NORMAL"

    def train(self):
        """
        Train the decision tree model on the collected system snapshots.
        Needs at least 10 data points and 2 different labels to work.
        Returns True if training succeeded, False otherwise.
        """
        # if scikit-learn is not installed, can't train
        if not ML_AVAILABLE:
            return False

        # get the raw list of snapshots from the history object
        data = self._history._history

        # need at least 10 snapshots to train a useful model
        if len(data) < 10:
            return False

        # build the feature matrix: each row is [cpu, ram, battery, temp, gpu]
        X = [[d["cpu"], d["ram"], d.get("battery", -1),
              d.get("temp", -1), d.get("gpu", -1)] for d in data]
        # the labels are what we want the model to predict
        y = [d["label"] for d in data]

        # need at least 2 different labels (e.g., NORMAL and WARNING)
        # otherwise the model has nothing to learn
        if len(set(y)) < 2:
            return False

        # create a decision tree with max depth 4 (keeps it simple)
        # random_state=42 makes the training reproducible
        self._model = DecisionTreeClassifier(max_depth=4, random_state=42)
        # fit() trains the model on the data
        self._model.fit(X, y)
        return True

    def analyze(self, snap):
        """
        Analyzes a system snapshot and returns the alert level and message.
        Returns a tuple: (level, message) where level is one of:
        "OK", "WARN", "CRIT", "GAME"

        Temperature checks always run first because overheating is dangerous.
        """
        # extract the values from the snapshot
        cpu = snap["cpu_percent"]
        ram = snap["ram_percent"]
        bat = snap["battery_percent"]
        temp = snap["cpu_temp"]
        gpu = snap["gpu_percent"]
        plugged = snap["battery_plugged"]

        # ── TEMPERATURE IS ALWAYS CHECKED FIRST (safety-critical) ──
        # 90C or above = CRITICAL - the CPU could thermal throttle or shut down
        if temp >= THRESHOLDS["temp_crit"]:
            return "CRIT", "CPU TEMP:%dC!!" % int(temp)
        # 80C or above = WARNING - getting hot, should be monitored
        if temp >= THRESHOLDS["temp_warn"]:
            return "WARN", "CPU Temp:%dC" % int(temp)

        # ── GAMING DETECTION ──
        # both CPU and GPU above 80% = probably gaming
        if cpu >= THRESHOLDS["gaming_cpu"] and gpu >= THRESHOLDS["gaming_gpu"]:
            return "GAME", "Game Mode? C%dG%d" % (int(cpu), int(gpu))

        # ── CPU/RAM CRITICAL ──
        if cpu >= THRESHOLDS["cpu_crit"]:
            return "CRIT", "CPU Critical:%d%%" % int(cpu)
        if ram >= THRESHOLDS["ram_crit"]:
            return "CRIT", "RAM Critical:%d%%" % int(ram)

        # ── BATTERY CRITICAL (only if not plugged in) ──
        if 0 <= bat <= THRESHOLDS["battery_crit"] and not plugged:
            return "CRIT", "Battery:%d%% LOW!" % int(bat)

        # ── WARNING LEVEL ──
        if cpu >= THRESHOLDS["cpu_warn"]:
            return "WARN", "CPU High:%d%%" % int(cpu)
        if ram >= THRESHOLDS["ram_warn"]:
            return "WARN", "RAM High:%d%%" % int(ram)
        if 0 <= bat <= THRESHOLDS["battery_warn"] and not plugged:
            return "WARN", "Battery Low:%d%%" % int(bat)

        # ── EVERYTHING IS FINE ──
        return "OK", "C%d R%d" % (int(cpu), int(ram))

    def state_changed(self, new_level):
        """
        Checks if the alert level changed since last time.
        For example, going from OK to WARN, or WARN to OK.
        Returns True if the level is different, False if same.
        """
        # map each level to a number so we can compare them
        level_map = {"OK": 0, "WARN": 1, "GAME": 2, "CRIT": 3}
        # check if the new level number is different from the old one
        changed = level_map.get(self._last_label, 0) != level_map.get(new_level, 0)
        # update the stored label for next comparison
        self._last_label = new_level
        return changed


# ══════════════════════════════════════════════════════════════
#  HELPER FUNCTIONS
# ══════════════════════════════════════════════════════════════

def find_pico_port():
    """
    Auto-detect which COM port the Pico W is connected to.
    Looks for the Pico's USB vendor ID (2e8a) or keywords in the port description.
    Returns the port name (like "COM5") or None if not found.
    """
    # get a list of all available serial ports
    ports = serial.tools.list_ports.comports()
    for port in ports:
        # get the description and hardware ID in lowercase for matching
        desc = (port.description or "").lower()
        hwid = (port.hwid or "").lower()
        # "2e8a" is the Raspberry Pi Foundation's USB vendor ID
        if "2e8a" in hwid or "pico" in desc or "usb serial" in desc:
            print(f"  Found Pico on {port.device}")
            return port.device
    # if no Pico found but there are other ports, try the first one
    if ports:
        return ports[0].device
    # no serial ports at all
    return None


def send_alert(ser, level, message):
    """
    Sends an alert message to the Pico over serial.
    The Pico reads the prefix (ALERT_OK, ALERT_WARN, etc.) to know
    what kind of animation to show on the LCD.
    """
    # map the alert level to the serial command prefix
    prefix_map = {
        "OK": "ALERT_OK:",
        "WARN": "ALERT_WARN:",
        "CRIT": "ALERT_CRIT:",
        "GAME": "ALERT_GAME:",
    }
    # build the full message string
    full_msg = prefix_map.get(level, "ALERT_OK:") + message
    # send it over serial with a newline at the end
    ser.write((full_msg + "\n").encode("utf-8"))
    # print to terminal so we can see what was sent
    print(f"  [AI] -> LCD: {full_msg}")


# ══════════════════════════════════════════════════════════════
#  MAIN FUNCTION - ties everything together
# ══════════════════════════════════════════════════════════════

def main():
    """
    The main loop that:
    1. Connects to the Pico over USB serial
    2. Listens for button press commands
    3. Runs system monitoring in the background
    4. Handles AI suggestions when Button 3 is pressed
    """
    # use the global COM_PORT so we can change it from auto-detected value
    global COM_PORT

    # print a nice header in the terminal
    print("=" * 55)
    print("  Pico Controller + AI Smart Assistant")
    print("=" * 55)

    # create all the objects we need
    monitor = SystemMonitor()                # reads system stats
    history = SystemHistory(HISTORY_FILE)    # saves stats to JSON
    analyzer = AIAnalyzer(history)           # ML analysis
    assistant = SmartAssistant()             # AI suggestion generator

    # if we already have enough data, train the ML model right away
    if history.count() >= 10:
        analyzer.train()

    # ── TEST AUDIO AT STARTUP ──
    # try reading volume right now so we see any errors immediately
    print(f"\n  [AUDIO] AUDIO_AVAILABLE = {AUDIO_AVAILABLE}")
    if AUDIO_AVAILABLE:
        try:
            # use the same method the SmartAssistant will use
            vol_ctrl = assistant._get_volume_control()
            muted = vol_ctrl.GetMute()
            level = vol_ctrl.GetMasterVolumeLevelScalar()
            print(f"  [AUDIO] Test OK! Muted={muted} Volume={level:.0%}")
        except Exception as e:
            print(f"  [AUDIO] Test FAILED: {e}")
    else:
        print("  [AUDIO] pycaw not loaded - volume detection disabled")

    # auto-detect the Pico's COM port if not manually set
    if COM_PORT is None:
        print("\nAuto-detecting Pico W...")
        COM_PORT = find_pico_port()
        if not COM_PORT:
            print("ERROR: No Pico found. Check USB connection.")
            sys.exit(1)

    # try to connect to the Pico
    print(f"\nConnecting to {COM_PORT}...")
    try:
        # open the serial port with the configured baud rate
        # timeout=1 means readline() waits max 1 second for data
        ser = serial.Serial(COM_PORT, BAUD_RATE, timeout=1)
        print("Connected!\n")

        # show what each button does
        print("  B1 (GP27) -> Screen Share")
        print("  B2 (GP28) -> Sleep")
        print("  B3 (GP26) -> Ask AI")
        print(f"  Monitor   -> every {MONITOR_INTERVAL}s")
        print("-" * 55)

        # track when we last ran the monitor and sent an alert
        last_monitor = time.time()
        last_alert = 0
        # track when we last sent an auto-suggestion to the LCD
        last_auto_suggest = time.time()
        # count how many snapshots we've taken (for periodic ML retraining)
        snap_count = 0

        # ── MAIN LOOP ──
        # runs forever until Ctrl+C is pressed
        while True:

            # ── CHECK FOR INCOMING SERIAL DATA ──
            # in_waiting tells us how many bytes are in the receive buffer
            if ser.in_waiting > 0:
                # read one line of text from the Pico
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                # skip empty lines
                if not line:
                    continue

                # print the received command with a timestamp
                ts = time.strftime("%H:%M:%S")
                print(f"\n[{ts}] Received: {line}")

                # ── BUTTON 1: SCREEN SHARE ──
                if line == "SCREEN_SHARE":
                    print("  [ACTION] Screen share hotkey...")
                    # send the global hotkey that Discord listens for
                    keyboard.send(DISCORD_SHARE_HOTKEY)
                    print("  [DONE]")

                # ── BUTTON 2: SLEEP ──
                elif line == "SLEEP":
                    print("  [ACTION] Sleep in 2s...")
                    # wait 2 seconds so the user can see the LCD animation
                    time.sleep(2)
                    # Windows command to put the laptop to sleep
                    # SetSuspendState: 0=sleep(not hibernate), 1=force, 0=no wake events
                    subprocess.run(
                        ["rundll32.exe", "powrprof.dll,SetSuspendState", "0", "1", "0"],
                        shell=False
                    )

                # ── BUTTON 3: ASK AI ──
                elif line == "AI_SUGGEST":
                    print("  [AI] Analyzing context...")
                    # call the SmartAssistant to analyze and pick a suggestion
                    header, suggestion = assistant.generate_suggestion()
                    print(f"  [AI] Suggestion: {header} | {suggestion}")
                    # build the response in the format the Pico expects
                    # format: AI_TIP:header|suggestion
                    msg = f"AI_TIP:{header}|{suggestion}"
                    # send it back to the Pico over serial
                    ser.write((msg + "\n").encode("utf-8"))
                    print(f"  [AI] -> LCD: {msg}")

            # ── AUTO AI SUGGESTIONS (every 5 seconds) ──
            # automatically send a smart suggestion to the LCD
            now = time.time()
            if now - last_auto_suggest >= AUTO_SUGGEST_INTERVAL:
                # reset the timer
                last_auto_suggest = now
                # generate a suggestion based on current laptop context
                header, suggestion = assistant.generate_suggestion()
                # build the message in the format the Pico expects
                msg = f"AI_TIP:{header}|{suggestion}"
                # send it to the Pico over serial
                ser.write((msg + "\n").encode("utf-8"))
                print(f"  [AUTO] -> LCD: {msg}")

            # ── PERIODIC SYSTEM MONITORING ──
            # check if enough time has passed since the last monitor cycle
            if now - last_monitor >= MONITOR_INTERVAL:
                # reset the timer
                last_monitor = now

                # take a snapshot of CPU, RAM, battery, temp, GPU
                snap = monitor.snapshot()
                snap_count += 1

                # save the snapshot and get its label (NORMAL/WARNING/etc.)
                label = history.add_snapshot(snap)

                # build readable strings for the terminal output
                bat_s = f"{snap['battery_percent']}%" if snap['battery_percent'] >= 0 else "N/A"
                temp_s = f"{snap['cpu_temp']}C" if snap['cpu_temp'] >= 0 else "N/A"
                gpu_s = f"{snap['gpu_percent']}%" if snap['gpu_percent'] >= 0 else "N/A"
                # print the snapshot to the terminal
                print(f"  [MON] CPU:{snap['cpu_percent']}% RAM:{snap['ram_percent']}% "
                      f"T:{temp_s} GPU:{gpu_s} Bat:{bat_s} -> {label}")

                # retrain the ML model every 50 snapshots
                if snap_count % 50 == 0:
                    analyzer.train()

                # analyze the snapshot and get the alert level
                level, message = analyzer.analyze(snap)
                # check if the level changed since last time
                changed = analyzer.state_changed(level)
                # check if enough time passed since the last alert
                cooldown = (now - last_alert) >= ALERT_COOLDOWN

                # ── DECIDE WHETHER TO SEND AN ALERT TO THE LCD ──

                # CRITICAL alerts always go through immediately (safety first)
                if level == "CRIT":
                    send_alert(ser, level, message)
                    last_alert = now

                # GAME and WARN alerts only go through if:
                # - the level just changed (new problem), OR
                # - the cooldown timer expired (reminder)
                elif level in ("GAME", "WARN") and (changed or cooldown):
                    send_alert(ser, level, message)
                    last_alert = now

                # OK alerts only go through if the level just changed
                # (we don't spam "all good" messages every 10 seconds)
                elif level == "OK" and changed:
                    send_alert(ser, "OK", message)
                    last_alert = now

            # small delay to prevent the loop from using 100% CPU
            time.sleep(0.05)

    except serial.SerialException as e:
        # serial port error (disconnected, permission denied, etc.)
        print(f"\nSerial error: {e}")
        print("  Make sure no other program (Thonny, VS Code) is using the port.")
        sys.exit(1)
    except KeyboardInterrupt:
        # user pressed Ctrl+C to stop the script
        print("\nStopped. Goodbye!")
        ser.close()


# ── ENTRY POINT ──
# this runs when the script is executed directly (not imported)
if __name__ == "__main__":
    main()
