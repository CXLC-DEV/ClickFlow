import ctypes
import json
import os
import random
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from pynput import keyboard, mouse
from PIL import Image, ImageTk
from winotify import Notification, audio


class AutoClickerApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("ClickFlow")
        self.root.resizable(False, False)
        self.root.option_add("*Font", ("Segoe UI", 9))
        # Default window size
        self.root.geometry("512x318")

        self.settings_path = Path(__file__).with_name("settings.json")
        self.settings = self._load_settings()

        self.running = False
        self.worker_thread: threading.Thread | None = None
        self.awaiting_key_binding = False
        self.bound_key: keyboard.Key | keyboard.KeyCode | None = self._deserialize_key(
            self.settings.get("target_key")
        )

        # Cursor mode: current (dynamic) or fixed (picked)
        self.var_cursor_mode = tk.StringVar(value="current")

        self.mouse_controller = mouse.Controller()
        self.keyboard_controller = keyboard.Controller()

        # Icons
        self.icon_record: ImageTk.PhotoImage | tk.PhotoImage | None = None
        self.icon_play: ImageTk.PhotoImage | tk.PhotoImage | None = None
        self.icon_stop: ImageTk.PhotoImage | tk.PhotoImage | None = None

        # Recorder UI buttons (set when recorder window opens)
        self.play_btn: tk.Button | None = None
        self.record_btn: tk.Button | None = None

        # Start/stop hotkey state
        self.start_stop_key: keyboard.Key | keyboard.KeyCode = keyboard.Key.f6
        self.start_button_text = tk.StringVar(value="Start (F6)")
        self.stop_button_text = tk.StringVar(value="Stop (F6)")
        self.hotkey_capture_active = False
        self._pending_hotkey: keyboard.Key | keyboard.KeyCode | None = None
        self.hotkey_window: tk.Toplevel | None = None
        self._hotkey_label_var: tk.StringVar | None = None

        # Recorder state
        self.recorder_window: tk.Toplevel | None = None
        self.record_events: list[dict] = []
        self.recorder_running = False
        self.recorder_start_time = 0.0
        self.recorder_record_text = tk.StringVar(value="Record")
        self._mouse_record_listener: mouse.Listener | None = None
        self._keyboard_record_listener: keyboard.Listener | None = None
        self.playback_thread: threading.Thread | None = None
        self.playback_stop = threading.Event()
        self.playback_speed = 1.0
        self.speed_window: tk.Toplevel | None = None
        self.repeat_window: tk.Toplevel | None = None
        self.repeat_mode = "count"  # "count" or "until"
        self.repeat_count = 1
        self.repeat_interval_enabled = False
        self.repeat_interval_seconds = 0.0
        self.record_options_window: tk.Toplevel | None = None
        self.record_clicks = True
        self.record_moves = True
        self.record_delay = True
        self._record_state = False
        self._playback_state = False
        self.minimize_on_playback = False
        self.minimize_on_record = False
        self.display_balloon_tip = True
        self.on_playback_complete = "Idle"
        self.hotkey_play = "<ctrl>+1"
        self.hotkey_record = "<ctrl>+3"
        self.hotkeys_window: tk.Toplevel | None = None
        self.view_window: tk.Toplevel | None = None
        self.other_window: tk.Toplevel | None = None

        # State for pick-location selection mode
        self.selection_active = False
        self._pick_tooltip: tk.Toplevel | None = None
        self._pick_listener: mouse.Listener | None = None
        self._pick_follow_job: str | None = None

        self._build_ui()

        self._apply_loaded_settings()
        self._sync_mode_state()

        self.hotkey_listener = keyboard.Listener(on_press=self._on_global_key_press)
        self.hotkey_listener.daemon = True
        self.hotkey_listener.start()

        self.global_hotkeys: keyboard.GlobalHotKeys | None = None
        self._apply_global_hotkeys()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._load_icons()

    def _build_ui(self) -> None:
        padding = {"padx": 3, "pady": 1}
        self.root.configure(bg="#f0f0f0")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        # Scrollable container
        scroll_container = tk.Frame(self.root, bg="#f0f0f0")
        scroll_container.grid(row=0, column=0, sticky="nsew")
        scroll_container.columnconfigure(0, weight=1)
        scroll_container.rowconfigure(0, weight=1)

        canvas = tk.Canvas(scroll_container, bg="#f0f0f0", highlightthickness=0)
        vscroll = tk.Scrollbar(scroll_container, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vscroll.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        vscroll.grid(row=0, column=1, sticky="ns")

        self.content = tk.Frame(canvas, bg="#f0f0f0")
        canvas.create_window((0, 0), window=self.content, anchor="nw")

        def _on_frame_configure(event: tk.Event) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))

        self.content.bind("<Configure>", _on_frame_configure)

        def _on_mousewheel(event: tk.Event) -> None:
            canvas.yview_scroll(-int(event.delta / 120), "units")

        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        self.var_mode = tk.StringVar(value=self.settings.get("mode", "mouse"))

        # Click interval
        interval_frame = tk.LabelFrame(self.content, text="Click interval", bg="#f0f0f0")
        interval_frame.grid(row=0, column=0, sticky="ew", padx=padding["padx"], pady=(0, padding["pady"]))
        for i in range(8):
            interval_frame.columnconfigure(i, weight=1)

        self.var_hours = tk.StringVar(value=str(self.settings.get("hours", 0)))
        self.var_minutes = tk.StringVar(value=str(self.settings.get("minutes", 0)))
        self.var_seconds = tk.StringVar(value=str(self.settings.get("seconds", 0)))
        self.var_milliseconds = tk.StringVar(value=str(self.settings.get("milliseconds", 100)))

        tk.Entry(interval_frame, textvariable=self.var_hours, width=4, justify="center", bg="white").grid(row=2, column=0, padx=(0, 4), pady=1)
        tk.Label(interval_frame, text="hours", bg="#f0f0f0").grid(row=2, column=1, sticky="w")
        tk.Entry(interval_frame, textvariable=self.var_minutes, width=4, justify="center", bg="white").grid(row=2, column=2, padx=(6, 4), pady=1)
        tk.Label(interval_frame, text="mins", bg="#f0f0f0").grid(row=2, column=3, sticky="w")
        tk.Entry(interval_frame, textvariable=self.var_seconds, width=4, justify="center", bg="white").grid(row=2, column=4, padx=(6, 4), pady=1)
        tk.Label(interval_frame, text="secs", bg="#f0f0f0").grid(row=2, column=5, sticky="w")
        tk.Entry(interval_frame, textvariable=self.var_milliseconds, width=6, justify="center", bg="white").grid(row=2, column=6, padx=(6, 4), pady=1)
        tk.Label(interval_frame, text="milliseconds", bg="#f0f0f0").grid(row=2, column=7, sticky="w")

        # Random offset row inside interval
        self.var_random_enabled = tk.BooleanVar(value=self.settings.get("random_enabled", False))
        self.var_random_range_ms = tk.StringVar(value=str(self.settings.get("random_range_ms", 50)))
        self.topmost_var = tk.BooleanVar(value=bool(self.settings.get("topmost", True)))
        tk.Button(interval_frame, text="?", width=2, command=self._show_interval_info).grid(row=3, column=0, sticky="w", padx=(2, 4), pady=(1, 1))
        tk.Checkbutton(
            interval_frame,
            text="Random offset",
            variable=self.var_random_enabled,
            bg="#f0f0f0",
        ).grid(row=3, column=1, columnspan=1, sticky="w", pady=(2, 2))
        tk.Entry(interval_frame, textvariable=self.var_random_range_ms, width=6, justify="center", bg="white").grid(row=3, column=2, padx=(6, 4), pady=1)
        tk.Label(interval_frame, text="milliseconds", bg="#f0f0f0").grid(row=3, column=3, sticky="w")
        tk.Checkbutton(interval_frame, text="Always on Top", variable=self.topmost_var, bg="#f0f0f0", command=self._on_topmost_toggle).grid(row=3, column=7, sticky="e", padx=(4, 4), pady=(1, 1))
        self.root.attributes("-topmost", self.topmost_var.get())

        # Middle section frames
        middle_frame = tk.Frame(self.content, bg="#f0f0f0")
        middle_frame.grid(row=1, column=0, sticky="ew", **padding)
        middle_frame.columnconfigure(0, weight=1)
        middle_frame.columnconfigure(1, weight=1)

        # Click options (left)
        click_options = tk.LabelFrame(middle_frame, text="Click options", bg="#f0f0f0")
        click_options.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        click_options.columnconfigure(0, weight=1)
        click_options.columnconfigure(1, weight=1)

        tk.Label(click_options, text="Mouse button:", bg="#f0f0f0").grid(row=0, column=0, sticky="w", padx=4, pady=(2, 1))
        self.var_click_button = tk.StringVar(value=self.settings.get("click_button", "Left"))
        self.opt_click_button = tk.OptionMenu(click_options, self.var_click_button, "Left", "Right", "Middle")
        self.opt_click_button.configure(width=9)
        self.opt_click_button.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 4))

        tk.Label(click_options, text="Click type:", bg="#f0f0f0").grid(row=0, column=1, sticky="w", padx=4, pady=(2, 1))
        self.var_click_type = tk.StringVar(value=self.settings.get("click_type", "Single"))
        self.opt_click_type = tk.OptionMenu(click_options, self.var_click_type, "Single", "Double")
        self.opt_click_type.configure(width=9)
        self.opt_click_type.grid(row=1, column=1, sticky="ew", padx=4, pady=(0, 4))

        # Click repeat (right)
        click_repeat = tk.LabelFrame(middle_frame, text="Click repeat", bg="#f0f0f0")
        click_repeat.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        click_repeat.columnconfigure(0, weight=1)

        self.var_repeat_mode = tk.StringVar(value="until")
        self.var_repeat_times = tk.StringVar(value="1")
        tk.Radiobutton(click_repeat, text="Repeat", variable=self.var_repeat_mode, value="count", bg="#f0f0f0", anchor="w").grid(row=0, column=0, sticky="w", padx=6, pady=(2, 1))
        tk.Entry(click_repeat, textvariable=self.var_repeat_times, width=4, justify="center", bg="white").grid(row=0, column=1, sticky="w", padx=(0, 3), pady=(2, 1))
        tk.Label(click_repeat, text="times", bg="#f0f0f0").grid(row=0, column=2, sticky="w", padx=(0, 6))
        tk.Radiobutton(click_repeat, text="Repeat until stopped", variable=self.var_repeat_mode, value="until", bg="#f0f0f0", anchor="w").grid(row=1, column=0, columnspan=3, sticky="w", padx=6, pady=(2, 4))

        # Cursor position
        cursor_frame = tk.LabelFrame(self.content, text="Cursor position", bg="#f0f0f0")
        cursor_frame.grid(row=2, column=0, sticky="ew", padx=padding["padx"], pady=(padding["pady"], 1))
        for i in range(6):
            cursor_frame.columnconfigure(i, weight=0)
        cursor_frame.columnconfigure(5, weight=1)

        tk.Radiobutton(cursor_frame, text="Current location", variable=self.var_cursor_mode, value="current", bg="#f0f0f0").grid(row=0, column=0, sticky="w", padx=6, pady=(2, 2))
        tk.Radiobutton(cursor_frame, variable=self.var_cursor_mode, value="fixed", bg="#f0f0f0").grid(row=0, column=1, sticky="w", padx=(6, 2), pady=(2, 2))
        tk.Button(cursor_frame, text="Pick location", command=self._start_pick_location, width=10).grid(row=0, column=2, sticky="w", padx=(0, 6), pady=(2, 2))
        tk.Label(cursor_frame, text="X", bg="#f0f0f0").grid(row=0, column=3, sticky="e", padx=(4, 2))
        self.var_pos_x = tk.StringVar(value="0")
        tk.Entry(cursor_frame, textvariable=self.var_pos_x, width=7, justify="center", bg="white").grid(row=0, column=4, sticky="w", padx=(2, 4), pady=(2, 2))
        tk.Label(cursor_frame, text="Y", bg="#f0f0f0").grid(row=0, column=5, sticky="e", padx=(4, 2))
        self.var_pos_y = tk.StringVar(value="0")
        tk.Entry(cursor_frame, textvariable=self.var_pos_y, width=7, justify="center", bg="white").grid(row=0, column=6, sticky="w", padx=(2, 4), pady=(2, 2))

        # Mode selection kept for functionality (beneath cursor position)
        mode_frame = tk.LabelFrame(self.content, text="Mode", bg="#f0f0f0")
        mode_frame.grid(row=3, column=0, sticky="ew", **padding)
        mode_frame.columnconfigure(0, weight=1)
        mode_frame.columnconfigure(1, weight=1)
        tk.Radiobutton(mode_frame, text="Mouse Mode", variable=self.var_mode, value="mouse", bg="#f0f0f0", command=self._on_mode_change).grid(row=0, column=0, padx=6, pady=2, sticky="w")
        tk.Radiobutton(mode_frame, text="Keyboard Mode", variable=self.var_mode, value="keyboard", bg="#f0f0f0", command=self._on_mode_change).grid(row=0, column=1, padx=6, pady=2, sticky="w")

        # Keyboard options
        self.keyboard_frame = tk.LabelFrame(self.content, text="Keyboard Options", bg="#f0f0f0")
        self.keyboard_frame.grid(row=4, column=0, sticky="ew", padx=padding["padx"], pady=(padding["pady"], 1))
        self._keyboard_frame_grid = self.keyboard_frame.grid_info()
        self.keyboard_frame.columnconfigure(1, weight=1)

        self.var_target_key_label = tk.StringVar(value=self._format_key(self.bound_key))
        tk.Label(self.keyboard_frame, text="Target Key:", bg="#f0f0f0").grid(row=0, column=0, sticky="w", padx=(6, 4), pady=1)
        tk.Label(self.keyboard_frame, textvariable=self.var_target_key_label, bg="#f0f0f0").grid(row=0, column=1, sticky="w", pady=1)
        self.btn_bind_key = tk.Button(self.keyboard_frame, text="Bind Key", command=self._start_binding_key, width=10)
        self.btn_bind_key.grid(row=1, column=0, columnspan=2, pady=(3, 3), padx=6, sticky="w")

        # Controls buttons at bottom
        button_frame = tk.Frame(self.content, bg="#f0f0f0")
        button_frame.grid(row=5, column=0, sticky="ew", **padding)
        for i in range(2):
            button_frame.columnconfigure(i, weight=1)

        tk.Button(button_frame, textvariable=self.start_button_text, width=20, command=self.start).grid(row=0, column=0, padx=(0, 6), pady=2, sticky="ew")
        tk.Button(button_frame, textvariable=self.stop_button_text, width=20, command=self.stop).grid(row=0, column=1, padx=(6, 0), pady=2, sticky="ew")
        tk.Button(button_frame, text="Hotkey setting", command=self._open_hotkey_setting).grid(row=1, column=0, padx=(0, 6), pady=2, sticky="ew")
        tk.Button(button_frame, text="Record & Playback", command=self._open_recorder_window).grid(row=1, column=1, padx=(6, 0), pady=2, sticky="ew")

        self.status_label = tk.Label(self.content, text="Ready", anchor="w", bg="#f0f0f0")
        self.status_label.grid(row=6, column=0, sticky="ew", padx=10, pady=(0, 2))

        # No size tracking; window is fixed-size

    def _apply_loaded_settings(self) -> None:
        # Nothing additional for now; placeholders kept for extensibility.
        pass

    def _on_global_key_press(self, key: keyboard.Key | keyboard.KeyCode) -> None:
        if self.awaiting_key_binding or self.hotkey_capture_active:
            return
        if key == self.start_stop_key:
            self.root.after(0, self._toggle_running)

    def _toggle_running(self) -> None:
        if self.running:
            self.stop()
        else:
            self.start()

    def start(self) -> None:
        if self.running:
            return

        interval_seconds = self._compute_interval_seconds()
        if interval_seconds is None:
            messagebox.showerror("Invalid Interval", "Please enter a valid interval greater than zero.")
            return

        if self.var_mode.get() == "keyboard" and self.bound_key is None:
            messagebox.showwarning("No Key Bound", "Bind a target key before starting keyboard mode.")
            return

        self.running = True
        self.status_label.config(text="Running")

        params = self._snapshot_params(interval_seconds)
        self.worker_thread = threading.Thread(target=self._run_worker, args=(params,), daemon=True)
        self.worker_thread.start()

    def stop(self) -> None:
        if not self.running:
            return
        self.running = False
        self.status_label.config(text="Stopped")

    def _run_worker(self, params: dict) -> None:
        base_interval = params["interval"]
        jitter = params["jitter"] if params["random_enabled"] else 0.0
        button = params["mouse_button"]
        click_count = params["click_count"]
        key_to_press = params["bound_key"]

        while self.running:
            mode = self.var_mode.get()
            if mode == "mouse":
                if self.var_cursor_mode.get() == "fixed":
                    try:
                        x = int(float(self.var_pos_x.get()))
                        y = int(float(self.var_pos_y.get()))
                        self.mouse_controller.position = (x, y)
                    except Exception:
                        pass
                self.mouse_controller.click(button, click_count)
            elif key_to_press is not None:
                self.keyboard_controller.press(key_to_press)
                self.keyboard_controller.release(key_to_press)

            sleep_time = base_interval + (random.uniform(0, jitter) if jitter > 0 else 0)
            time.sleep(max(0.001, sleep_time))

    def _compute_interval_seconds(self) -> float | None:
        try:
            hours = float(self.var_hours.get() or 0)
            minutes = float(self.var_minutes.get() or 0)
            seconds = float(self.var_seconds.get() or 0)
            milliseconds = float(self.var_milliseconds.get() or 0)
        except ValueError:
            return None

        total_seconds = hours * 3600 + minutes * 60 + seconds + milliseconds / 1000.0
        if total_seconds <= 0:
            return None
        return total_seconds

    def _snapshot_params(self, interval_seconds: float) -> dict:
        random_enabled = bool(self.var_random_enabled.get())
        try:
            jitter_ms = float(self.var_random_range_ms.get())
        except ValueError:
            jitter_ms = 0.0

        jitter = max(0.0, jitter_ms / 1000.0)

        button_map = {
            "Left": mouse.Button.left,
            "Right": mouse.Button.right,
            "Middle": mouse.Button.middle,
        }
        click_button = button_map.get(self.var_click_button.get(), mouse.Button.left)

        click_type = self.var_click_type.get()
        click_count = 2 if click_type.lower() == "double" else 1

        return {
            "interval": interval_seconds,
            "random_enabled": random_enabled,
            "jitter": jitter,
            "mode": self.var_mode.get(),
            "mouse_button": click_button,
            "click_count": click_count,
            "bound_key": self.bound_key,
        }

    def _on_mode_change(self) -> None:
        self._sync_mode_state()

    def _sync_mode_state(self) -> None:
        mode = self.var_mode.get()
        mouse_state = "normal" if mode == "mouse" else "disabled"
        keyboard_state = "normal" if mode == "keyboard" else "disabled"

        for widget in (self.opt_click_button, self.opt_click_type):
            widget.configure(state=mouse_state)
        self.btn_bind_key.configure(state=keyboard_state)

        self._toggle_keyboard_frame(mode)

    def _on_topmost_toggle(self) -> None:
        # Update window topmost attribute from checkbox state.
        self.root.attributes("-topmost", self.topmost_var.get())

    def _set_start_stop_key(self, key: keyboard.Key | keyboard.KeyCode) -> None:
        label = self._format_key(key)
        self.start_stop_key = key
        self.start_button_text.set(f"Start ({label})")
        self.stop_button_text.set(f"Stop ({label})")
        if self._hotkey_label_var is not None:
            self._hotkey_label_var.set(label)

    def _open_hotkey_setting(self) -> None:
        if self.hotkey_window is not None and tk.Toplevel.winfo_exists(self.hotkey_window):
            self.hotkey_window.lift()
            return

        self._pending_hotkey = None
        self.hotkey_window = tk.Toplevel(self.root)
        self.hotkey_window.title("Hotkey Setting")
        self.hotkey_window.resizable(False, False)
        self.hotkey_window.transient(self.root)
        self.hotkey_window.grab_set()
        self.hotkey_window.focus_set()

        container = tk.Frame(self.hotkey_window, bg="#f0f0f0")
        container.pack(padx=10, pady=10, fill="both", expand=True)

        self._hotkey_label_var = tk.StringVar(value=self._format_key(self.start_stop_key))

        tk.Button(container, text="Start / Stop", width=10, command=self._begin_hotkey_capture).grid(row=0, column=0, padx=(0, 8), pady=(0, 8))
        tk.Label(container, textvariable=self._hotkey_label_var, width=10, relief="groove", bg="white").grid(row=0, column=1, padx=(0, 0), pady=(0, 8))

        btn_frame = tk.Frame(container, bg="#f0f0f0")
        btn_frame.grid(row=1, column=0, columnspan=2, pady=(2, 0))
        tk.Button(btn_frame, text="Ok", width=8, command=self._confirm_hotkey).grid(row=0, column=0, padx=(0, 6))
        tk.Button(btn_frame, text="Cancel", width=8, command=self._cancel_hotkey).grid(row=0, column=1, padx=(6, 0))

    def _begin_hotkey_capture(self) -> None:
        if self.hotkey_capture_active:
            return
        self.hotkey_capture_active = True
        if self._hotkey_label_var is not None:
            self._hotkey_label_var.set("Press key...")

        def on_press(key: keyboard.Key | keyboard.KeyCode):
            self._pending_hotkey = key
            if self._hotkey_label_var is not None:
                self._hotkey_label_var.set(self._format_key(key))
            self.hotkey_capture_active = False
            return False

        listener = keyboard.Listener(on_press=on_press)
        listener.start()

    def _confirm_hotkey(self) -> None:
        if self._pending_hotkey is not None:
            self._set_start_stop_key(self._pending_hotkey)
        self._close_hotkey_window()

    def _cancel_hotkey(self) -> None:
        self._close_hotkey_window()

    def _close_hotkey_window(self) -> None:
        if self.hotkey_window is not None:
            try:
                self.hotkey_window.grab_release()
                self.hotkey_window.destroy()
            except Exception:
                pass
        self.hotkey_window = None
        self._hotkey_label_var = None
        self._pending_hotkey = None
        self.hotkey_capture_active = False

        # Stop recording if still active when modal closes (safety)
        if self.recorder_running:
            self.stop_record()

    def _open_recorder_window(self) -> None:
        if self.recorder_window is not None and tk.Toplevel.winfo_exists(self.recorder_window):
            self.recorder_window.lift()
            return

        self.root.withdraw()
        self.recorder_window = tk.Toplevel(self.root)
        self.recorder_window.title("Recorder")
        self.recorder_window.geometry("300x100")
        self.recorder_window.resizable(False, False)
        self.recorder_window.protocol("WM_DELETE_WINDOW", self._close_recorder_window)

        menu_bar = tk.Menu(self.recorder_window)
        options_menu = tk.Menu(menu_bar, tearoff=0)
        playback_menu = tk.Menu(options_menu, tearoff=0)
        playback_menu.add_command(label="Speed", command=self._open_speed_window)
        playback_menu.add_command(label="Repeat", command=self._open_repeat_window)
        options_menu.add_cascade(label="Playback", menu=playback_menu)
        recording_menu = tk.Menu(options_menu, tearoff=0)
        recording_menu.add_command(label="Options", command=self._open_record_options_window)
        options_menu.add_cascade(label="Recording", menu=recording_menu)
        settings_menu = tk.Menu(options_menu, tearoff=0)
        settings_menu.add_command(label="Hotkeys", command=self._open_hotkeys_setting_window)
        settings_menu.add_command(label="View", command=self._open_view_setting_window)
        settings_menu.add_command(label="Other", command=self._open_other_setting_window)
        options_menu.add_cascade(label="Settings", menu=settings_menu)
        menu_bar.add_cascade(label="Options", menu=options_menu)
        self.recorder_window.config(menu=menu_bar)

        container = tk.Frame(self.recorder_window, bg="#f0f0f0")
        container.pack(fill="both", expand=True, padx=10, pady=10)

        button_row = tk.Frame(container, bg="#f0f0f0")
        button_row.pack(pady=(5, 6))

        self.play_btn = tk.Button(
            button_row,
            image=self.icon_play,
            command=self.start_playback,
            width=40,
            height=40,
            relief="raised",
            bg="#f0f0f0",
        )
        self.play_btn.pack(side="left", padx=6)

        self.record_btn = tk.Button(
            button_row,
            image=self.icon_record,
            command=self.start_record,
            width=40,
            height=40,
            relief="raised",
            bg="#f0f0f0",
        )
        self.record_btn.pack(side="left", padx=6)

        tk.Button(button_row, text="More", command=self._open_more, width=8, height=2).pack(side="left", padx=6)

        tk.Button(container, text="Close", command=self._close_recorder_window, width=18).pack(pady=(6, 0))

        # Ensure button state matches current recorder/playback status when reopening
        self._refresh_playback_button()
        self._refresh_record_button()

    def _refresh_record_button(self) -> None:
        if self.record_btn is None:
            return
        try:
            if self._record_state:
                self.record_btn.configure(image=self.icon_stop, command=self.stop_record)
            else:
                self.record_btn.configure(image=self.icon_record, command=self.start_record)
        except Exception:
            pass

    def _refresh_playback_button(self) -> None:
        if self.play_btn is None:
            return
        try:
            if self._playback_state:
                self.play_btn.configure(image=self.icon_stop, command=self.stop_playback)
            else:
                self.play_btn.configure(image=self.icon_play, command=self.start_playback)
        except Exception:
            pass

    def _set_record_state(self, active: bool) -> None:
        if self._record_state == active:
            return
        self._record_state = active
        self._refresh_record_button()
        if active:
            self._notify_recording_started()
            if self.minimize_on_record and self.recorder_window is not None:
                try:
                    self.recorder_window.iconify()
                except Exception:
                    pass
        else:
            self._notify_recording_stopped()
            if self.minimize_on_record and self.recorder_window is not None:
                try:
                    self.recorder_window.deiconify()
                except Exception:
                    pass

    def _set_playback_state(self, active: bool) -> None:
        if self._playback_state == active:
            return
        self._playback_state = active
        self._refresh_playback_button()
        if active:
            self._notify_playback_started()
            if self.minimize_on_playback and self.recorder_window is not None:
                try:
                    self.recorder_window.iconify()
                except Exception:
                    pass
        else:
            self._notify_playback_stopped()
            if self.minimize_on_playback and self.recorder_window is not None:
                try:
                    self.recorder_window.deiconify()
                except Exception:
                    pass

    def start_record(self) -> None:
        if self.recorder_running:
            return
        self.record_events.clear()
        self.recorder_running = True
        self.recorder_record_text.set("Recording...")
        self.recorder_start_time = time.time()
        self._set_record_state(True)

        def _ts() -> float:
            if not self.record_delay:
                return 0.0
            return time.time() - self.recorder_start_time

        def on_move(x, y):
            if not self.recorder_running:
                return False
            if not self.record_moves:
                return
            self.record_events.append({"type": "mouse_move", "pos": (x, y), "t": _ts()})

        def on_click(x, y, button, pressed):
            if not self.recorder_running:
                return False
            if not self.record_clicks:
                return
            self.record_events.append({"type": "mouse", "action": "press" if pressed else "release", "button": button, "pos": (x, y), "t": _ts()})

        def on_press(key):
            if not self.recorder_running:
                return False
            self.record_events.append({"type": "key", "action": "press", "key": key, "t": _ts()})

        def on_release(key):
            if not self.recorder_running:
                return False
            self.record_events.append({"type": "key", "action": "release", "key": key, "t": _ts()})

        self._mouse_record_listener = mouse.Listener(on_move=on_move, on_click=on_click)
        self._keyboard_record_listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self._mouse_record_listener.start()
        self._keyboard_record_listener.start()

    def _open_speed_window(self) -> None:
        if self.speed_window is not None and tk.Toplevel.winfo_exists(self.speed_window):
            self.speed_window.lift()
            self.speed_window.focus_force()
            return

        self.speed_window = tk.Toplevel(self.root)
        self.speed_window.title("Speed setting")
        self.speed_window.resizable(False, False)
        self.speed_window.transient(self.recorder_window or self.root)
        self.speed_window.grab_set()

        container = tk.Frame(self.speed_window, bg="#f0f0f0")
        container.pack(fill="both", expand=True, padx=12, pady=12)

        speed_var = tk.DoubleVar(value=self.playback_speed)
        label_var = tk.StringVar(value=f"Speed: {speed_var.get():.1f} X")

        tk.Label(container, textvariable=label_var, bg="#f0f0f0").pack(pady=(0, 8))

        def _on_speed_change(val: str) -> None:
            try:
                label_var.set(f"Speed: {float(val):.1f} X")
            except Exception:
                pass

        tk.Scale(
            container,
            from_=0.1,
            to=10.0,
            orient="horizontal",
            resolution=0.1,
            showvalue=False,
            variable=speed_var,
            command=_on_speed_change,
            length=200,
        ).pack(pady=(0, 10))

        btn_row = tk.Frame(container, bg="#f0f0f0")
        btn_row.pack(fill="x")

        def _save_and_close() -> None:
            try:
                self.playback_speed = max(0.1, min(10.0, float(speed_var.get())))
            except Exception:
                self.playback_speed = 1.0
            self._close_speed_window()

        tk.Button(btn_row, text="Ok", width=10, command=_save_and_close).pack(side="left", expand=True, padx=(0, 6))
        tk.Button(btn_row, text="Cancel", width=10, command=self._close_speed_window).pack(side="right", expand=True, padx=(6, 0))

        self.speed_window.protocol("WM_DELETE_WINDOW", self._close_speed_window)

    def _close_speed_window(self) -> None:
        if self.speed_window is not None:
            try:
                self.speed_window.grab_release()
                self.speed_window.destroy()
            except Exception:
                pass
        self.speed_window = None

    def _open_repeat_window(self) -> None:
        if self.repeat_window is not None and tk.Toplevel.winfo_exists(self.repeat_window):
            self.repeat_window.lift()
            self.repeat_window.focus_force()
            return

        self.repeat_window = tk.Toplevel(self.root)
        self.repeat_window.title("Repeat setting")
        self.repeat_window.resizable(False, False)
        self.repeat_window.transient(self.recorder_window or self.root)
        self.repeat_window.grab_set()

        container = tk.Frame(self.repeat_window, bg="#f0f0f0")
        container.pack(fill="both", expand=True, padx=12, pady=12)

        repeat_var = tk.StringVar(value=self.repeat_mode)
        count_var = tk.StringVar(value=str(max(1, int(self.repeat_count))))

        interval_hours = int(self.repeat_interval_seconds // 3600)
        interval_mins = int((self.repeat_interval_seconds % 3600) // 60)
        interval_secs = int(self.repeat_interval_seconds % 60)
        interval_enabled_var = tk.BooleanVar(value=self.repeat_interval_enabled)
        hours_var = tk.StringVar(value=str(interval_hours))
        mins_var = tk.StringVar(value=str(interval_mins))
        secs_var = tk.StringVar(value=str(interval_secs))

        repeat_frame = tk.LabelFrame(container, text="", bg="#f0f0f0")
        repeat_frame.pack(fill="x", pady=(0, 10))

        tk.Radiobutton(repeat_frame, text="Repeat", variable=repeat_var, value="count", bg="#f0f0f0").grid(row=0, column=0, sticky="w", padx=(6, 4), pady=(6, 4))
        tk.Spinbox(repeat_frame, from_=1, to=99999, width=5, textvariable=count_var).grid(row=0, column=1, pady=(6, 4))
        tk.Label(repeat_frame, text="times", bg="#f0f0f0").grid(row=0, column=2, sticky="w", padx=(4, 6), pady=(6, 4))

        tk.Radiobutton(repeat_frame, text="Repeat until stopped", variable=repeat_var, value="until", bg="#f0f0f0").grid(row=1, column=0, columnspan=3, sticky="w", padx=6, pady=(0, 6))

        interval_row = tk.Frame(container, bg="#f0f0f0")
        interval_row.pack(fill="x", pady=(0, 12))

        tk.Checkbutton(interval_row, text="Interval:", variable=interval_enabled_var, bg="#f0f0f0").grid(row=0, column=0, sticky="w", padx=(2, 4))
        tk.Entry(interval_row, width=4, textvariable=hours_var, justify="center").grid(row=0, column=1, padx=(2, 2))
        tk.Label(interval_row, text="hours", bg="#f0f0f0").grid(row=0, column=2, padx=(2, 6))
        tk.Entry(interval_row, width=4, textvariable=mins_var, justify="center").grid(row=0, column=3, padx=(2, 2))
        tk.Label(interval_row, text="mins", bg="#f0f0f0").grid(row=0, column=4, padx=(2, 6))
        tk.Entry(interval_row, width=4, textvariable=secs_var, justify="center").grid(row=0, column=5, padx=(2, 2))
        tk.Label(interval_row, text="secs", bg="#f0f0f0").grid(row=0, column=6, padx=(2, 2))

        btn_row = tk.Frame(container, bg="#f0f0f0")
        btn_row.pack(fill="x")

        def _save_repeat_settings() -> None:
            mode = repeat_var.get() if repeat_var.get() in {"count", "until"} else "count"
            count_val = 1
            try:
                count_val = max(1, int(float(count_var.get())))
            except Exception:
                count_val = 1

            if interval_enabled_var.get():
                try:
                    h = max(0, float(hours_var.get() or 0))
                    m = max(0, float(mins_var.get() or 0))
                    s = max(0, float(secs_var.get() or 0))
                    interval_total = h * 3600 + m * 60 + s
                except Exception:
                    interval_total = 0.0
            else:
                interval_total = 0.0

            self.repeat_mode = mode
            self.repeat_count = count_val
            self.repeat_interval_enabled = interval_enabled_var.get() and interval_total > 0
            self.repeat_interval_seconds = interval_total if self.repeat_interval_enabled else 0.0
            self._close_repeat_window()

        tk.Button(btn_row, text="Ok", width=10, command=_save_repeat_settings).pack(side="left", expand=True, padx=(0, 6))
        tk.Button(btn_row, text="Cancel", width=10, command=self._close_repeat_window).pack(side="right", expand=True, padx=(6, 0))

        self.repeat_window.protocol("WM_DELETE_WINDOW", self._close_repeat_window)

    def _close_repeat_window(self) -> None:
        if self.repeat_window is not None:
            try:
                self.repeat_window.grab_release()
                self.repeat_window.destroy()
            except Exception:
                pass
        self.repeat_window = None

    def _open_record_options_window(self) -> None:
        if self.record_options_window is not None and tk.Toplevel.winfo_exists(self.record_options_window):
            self.record_options_window.lift()
            self.record_options_window.focus_force()
            return

        self.record_options_window = tk.Toplevel(self.root)
        self.record_options_window.title("Recording options")
        self.record_options_window.resizable(False, False)
        self.record_options_window.transient(self.recorder_window or self.root)
        self.record_options_window.grab_set()

        container = tk.Frame(self.record_options_window, bg="#f0f0f0")
        container.pack(fill="both", expand=True, padx=12, pady=12)

        mouse_click_var = tk.BooleanVar(value=self.record_clicks)
        mouse_move_var = tk.BooleanVar(value=self.record_moves)
        delay_var = tk.BooleanVar(value=self.record_delay)

        tk.Checkbutton(container, text="Mouse click", variable=mouse_click_var, bg="#f0f0f0").grid(row=0, column=0, sticky="w", padx=(2, 8), pady=(0, 4))
        tk.Checkbutton(container, text="Mouse move", variable=mouse_move_var, bg="#f0f0f0").grid(row=0, column=1, sticky="w", padx=(2, 2), pady=(0, 4))
        tk.Checkbutton(container, text="Delay", variable=delay_var, bg="#f0f0f0").grid(row=1, column=0, sticky="w", padx=(2, 2), pady=(0, 8))

        btn_row = tk.Frame(container, bg="#f0f0f0")
        btn_row.grid(row=2, column=0, columnspan=2, pady=(4, 0))

        def _save_record_options() -> None:
            self.record_clicks = bool(mouse_click_var.get())
            self.record_moves = bool(mouse_move_var.get())
            self.record_delay = bool(delay_var.get())
            self._close_record_options_window()

        tk.Button(btn_row, text="Ok", width=10, command=_save_record_options).pack(side="left", padx=(0, 6))
        tk.Button(btn_row, text="Cancel", width=10, command=self._close_record_options_window).pack(side="right", padx=(6, 0))

        self.record_options_window.protocol("WM_DELETE_WINDOW", self._close_record_options_window)

    def _close_record_options_window(self) -> None:
        if self.record_options_window is not None:
            try:
                self.record_options_window.grab_release()
                self.record_options_window.destroy()
            except Exception:
                pass
        self.record_options_window = None

    def stop_record(self) -> None:
        if not self.recorder_running and not self._record_state:
            return
        self.recorder_running = False
        self.recorder_record_text.set("Record")
        if self._mouse_record_listener is not None:
            try:
                self._mouse_record_listener.stop()
            except Exception:
                pass
            self._mouse_record_listener = None
        if self._keyboard_record_listener is not None:
            try:
                self._keyboard_record_listener.stop()
            except Exception:
                pass
            self._keyboard_record_listener = None
        self._set_record_state(False)

    def stop_playback(self) -> None:
        was_active = self._is_playback_active() or self._playback_state
        self.playback_stop.set()
        if self.playback_thread and self.playback_thread.is_alive():
            self.playback_thread.join(timeout=0.5)
        self.playback_thread = None
        self.playback_stop.clear()
        if was_active:
            self._set_playback_state(False)

    def _stop_all(self) -> None:
        self.stop_record()
        self.stop_playback()

    def start_playback(self) -> None:
        if not self.record_events:
            return

        # Stop any existing playback before starting a new one
        self.stop_playback()

        self.playback_stop.clear()
        self._set_playback_state(True)

        def _play_once() -> None:
            last_t = 0.0
            for event in self.record_events:
                if self.playback_stop.is_set():
                    break
                delay = max(0.0, event.get("t", 0.0) - last_t)
                effective_delay = delay / max(0.1, float(self.playback_speed))
                if effective_delay:
                    for _ in range(int(effective_delay / 0.01)):
                        if self.playback_stop.is_set():
                            break
                        time.sleep(0.01)
                    else:
                        remaining = effective_delay % 0.01
                        if remaining and not self.playback_stop.is_set():
                            time.sleep(remaining)
                last_t = event.get("t", last_t)
                if self.playback_stop.is_set():
                    break
                if event["type"] == "mouse_move":
                    try:
                        self.mouse_controller.position = event.get("pos", self.mouse_controller.position)
                    except Exception:
                        pass
                elif event["type"] == "mouse":
                    if "pos" in event:
                        try:
                            self.mouse_controller.position = event["pos"]
                        except Exception:
                            pass
                    btn = event.get("button", mouse.Button.left)
                    try:
                        if event.get("action") == "press":
                            self.mouse_controller.press(btn)
                        else:
                            self.mouse_controller.release(btn)
                    except Exception:
                        pass
                elif event["type"] == "key":
                    key_obj = event.get("key")
                    try:
                        if event.get("action") == "press":
                            self.keyboard_controller.press(key_obj)
                        else:
                            self.keyboard_controller.release(key_obj)
                    except Exception:
                        pass

        def _runner():
            iteration = 0
            try:
                max_loops = None if self.repeat_mode == "until" else max(1, int(self.repeat_count))
            except Exception:
                max_loops = 1

            while not self.playback_stop.is_set():
                _play_once()
                iteration += 1

                if self.playback_stop.is_set():
                    break

                if max_loops is not None and iteration >= max_loops:
                    break

                if self.repeat_interval_enabled and self.repeat_interval_seconds > 0:
                    if self.playback_stop.wait(self.repeat_interval_seconds):
                        break

            self.playback_thread = None
            stopped_early = self.playback_stop.is_set()
            self._set_playback_state(False)
            if not stopped_early:
                self._handle_playback_complete_action()

        self.playback_thread = threading.Thread(target=_runner, daemon=True)
        self.playback_thread.start()

    def _close_recorder_window(self) -> None:
        self.stop_record()
        self.stop_playback()
        self._close_speed_window()
        self._close_repeat_window()
        self._close_record_options_window()
        self._close_hotkeys_setting_window()
        self._close_view_setting_window()
        self._close_other_setting_window()
        if self.recorder_window is not None:
            try:
                self.recorder_window.destroy()
            except Exception:
                pass
        self.recorder_window = None
        self.play_btn = None
        self.record_btn = None
        self.root.deiconify()

    def _load_icons(self) -> None:
        def _load(path: Path, size: int = 24) -> ImageTk.PhotoImage | tk.PhotoImage:
            try:
                img = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
                return ImageTk.PhotoImage(img)
            except Exception:
                return tk.PhotoImage(file=str(path))

        base = Path(__file__).parent / "images"
        self.icon_record = _load(base / "record.png")
        self.icon_play = _load(base / "playback.PNG")
        self.icon_stop = _load(base / "stop.png")

    def _open_more(self) -> None:
        try:
            webbrowser.open("https://github.com/CXLC-DEV")
        except Exception:
            pass

    def _toggle_playback_hotkey(self) -> None:
        if self._is_playback_active() or self._playback_state:
            self.stop_playback()
        else:
            self.start_playback()

    def _toggle_record_hotkey(self) -> None:
        if self.recorder_running or self._record_state:
            self.stop_record()
        else:
            self.stop_playback()
            self.start_record()

    def _is_playback_active(self) -> bool:
        return self.playback_thread is not None and self.playback_thread.is_alive()

    def _notify_recording_started(self) -> None:
        if not self.display_balloon_tip:
            return
        try:
            toast = Notification(
                app_id="ClickFlow",
                title="Recording",
                msg="Recording... Press CTRL+3 to stop",
            )
            toast.add_actions(label="More", launch="https://github.com/CXLC-DEV")
            toast.set_audio(audio.Default, loop=False)
            toast.show()
        except Exception:
            pass

    def _notify_recording_stopped(self) -> None:
        if not self.display_balloon_tip:
            return
        try:
            toast = Notification(
                app_id="ClickFlow",
                title="Recorded",
                msg="Macro saved. Ready to play.",
            )
            toast.add_actions(label="More", launch="https://github.com/CXLC-DEV")
            toast.set_audio(audio.Default, loop=False)
            toast.show()
        except Exception:
            pass

    def _notify_playback_started(self) -> None:
        if not self.display_balloon_tip:
            return
        try:
            toast = Notification(
                app_id="ClickFlow",
                title="Playing",
                msg="Running macro... Press CTRL+1 to stop",
            )
            toast.add_actions(label="More", launch="https://github.com/CXLC-DEV")
            toast.set_audio(audio.Default, loop=False)
            toast.show()
        except Exception:
            pass

    def _notify_playback_stopped(self) -> None:
        if not self.display_balloon_tip:
            return
        try:
            toast = Notification(
                app_id="ClickFlow",
                title="Stopped",
                msg="Playback finished.",
            )
            toast.add_actions(label="More", launch="https://github.com/CXLC-DEV")
            toast.set_audio(audio.Default, loop=False)
            toast.show()
        except Exception:
            pass

    def _show_interval_info(self) -> None:
        messagebox.showinfo(
            "Info",
            "If interval is set to 100 milliseconds and Random offset is set to 40, then the actual value of interval is a random number in the range of 60 to 140.",
        )

    def _apply_global_hotkeys(self) -> None:
        if getattr(self, "global_hotkeys", None):
            try:
                self.global_hotkeys.stop()
            except Exception:
                pass
            self.global_hotkeys = None

        try:
            mapping = {
                self.hotkey_play: lambda: self.root.after(0, self._toggle_playback_hotkey),
                self.hotkey_record: lambda: self.root.after(0, self._toggle_record_hotkey),
            }
            self.global_hotkeys = keyboard.GlobalHotKeys(mapping)
            self.global_hotkeys.start()
        except Exception:
            self.global_hotkeys = None

    def _key_to_token(self, key: keyboard.Key | keyboard.KeyCode | None) -> str:
        if key is None:
            return ""
        if isinstance(key, keyboard.KeyCode):
            if key.char:
                return key.char
            if key.vk is not None:
                return str(key.vk)
            return ""
        if isinstance(key, keyboard.Key):
            return key.name or ""
        return ""

    def _format_hotkey_display(self, combo: str) -> str:
        if not combo:
            return "--"
        return combo.replace("<", "").replace(">", "").upper()

    def _open_hotkeys_setting_window(self) -> None:
        if self.hotkeys_window is not None and tk.Toplevel.winfo_exists(self.hotkeys_window):
            self.hotkeys_window.lift()
            self.hotkeys_window.focus_force()
            return

        self.hotkeys_window = tk.Toplevel(self.root)
        self.hotkeys_window.title("Hotkeys Setting")
        self.hotkeys_window.resizable(False, False)
        self.hotkeys_window.transient(self.recorder_window or self.root)
        self.hotkeys_window.grab_set()

        container = tk.Frame(self.hotkeys_window, bg="#f0f0f0")
        container.pack(fill="both", expand=True, padx=12, pady=12)

        playback_var = tk.StringVar(value=self.hotkey_play)
        record_var = tk.StringVar(value=self.hotkey_record)

        playback_label = tk.StringVar(value=self._format_hotkey_display(self.hotkey_play))
        record_label = tk.StringVar(value=self._format_hotkey_display(self.hotkey_record))

        capturing = {"mode": None}

        def _capture(target: str) -> None:
            if capturing["mode"] is not None:
                return
            capturing["mode"] = target
            label_ref = playback_label if target == "play" else record_label
            label_ref.set("Press keys...")

            pressed_mods: set[str] = set()

            def on_press(key):
                token = self._key_to_token(key)
                if token in {"ctrl_l", "ctrl_r", "ctrl"}:
                    pressed_mods.add("<ctrl>")
                    return True
                if token in {"shift", "shift_l", "shift_r"}:
                    pressed_mods.add("<shift>")
                    return True
                if token in {"alt", "alt_l", "alt_r", "alt_gr"}:
                    pressed_mods.add("<alt>")
                    return True
                if token in {"cmd", "cmd_r", "cmd_l", "win"}:
                    pressed_mods.add("<cmd>")
                    return True

                key_token = token
                if not key_token:
                    return True
                ordered_mods = [m for m in ("<ctrl>", "<alt>", "<shift>", "<cmd>") if m in pressed_mods]
                combo_tokens = ordered_mods + [key_token]
                combo_str = "+".join(combo_tokens)
                display = "+".join([t.replace("<", "").replace(">", "").upper() for t in combo_tokens])
                if target == "play":
                    playback_var.set(combo_str)
                    playback_label.set(display)
                else:
                    record_var.set(combo_str)
                    record_label.set(display)
                capturing["mode"] = None
                return False

            listener = keyboard.Listener(on_press=on_press)
            listener.start()

        tk.Button(container, text="Playback/Stop", width=14, command=lambda: _capture("play")).grid(row=0, column=0, padx=(0, 8), pady=(0, 6))
        tk.Label(container, textvariable=playback_label, width=18, relief="groove", bg="white").grid(row=0, column=1, pady=(0, 6))

        tk.Button(container, text="Record/Stop", width=14, command=lambda: _capture("record")).grid(row=1, column=0, padx=(0, 8), pady=(0, 10))
        tk.Label(container, textvariable=record_label, width=18, relief="groove", bg="white").grid(row=1, column=1, pady=(0, 10))

        btn_row = tk.Frame(container, bg="#f0f0f0")
        btn_row.grid(row=2, column=0, columnspan=2, pady=(4, 0))

        def _apply() -> None:
            if playback_var.get():
                self.hotkey_play = playback_var.get()
            if record_var.get():
                self.hotkey_record = record_var.get()
            self._apply_global_hotkeys()
            self._close_hotkeys_setting_window()

        tk.Button(btn_row, text="Ok", width=10, command=_apply).pack(side="left", padx=(0, 6))
        tk.Button(btn_row, text="Cancel", width=10, command=self._close_hotkeys_setting_window).pack(side="right", padx=(6, 0))

        self.hotkeys_window.protocol("WM_DELETE_WINDOW", self._close_hotkeys_setting_window)

    def _close_hotkeys_setting_window(self) -> None:
        if self.hotkeys_window is not None:
            try:
                self.hotkeys_window.grab_release()
                self.hotkeys_window.destroy()
            except Exception:
                pass
        self.hotkeys_window = None

    def _open_view_setting_window(self) -> None:
        if self.view_window is not None and tk.Toplevel.winfo_exists(self.view_window):
            self.view_window.lift()
            self.view_window.focus_force()
            return

        self.view_window = tk.Toplevel(self.root)
        self.view_window.title("View Setting")
        self.view_window.resizable(False, False)
        self.view_window.transient(self.recorder_window or self.root)
        self.view_window.grab_set()

        container = tk.Frame(self.view_window, bg="#f0f0f0")
        container.pack(fill="both", expand=True, padx=12, pady=12)

        minimize_play_var = tk.BooleanVar(value=self.minimize_on_playback)
        minimize_record_var = tk.BooleanVar(value=self.minimize_on_record)

        tk.Checkbutton(container, text="Minimized when playing", variable=minimize_play_var, bg="#f0f0f0").pack(anchor="w", pady=(0, 6))
        tk.Checkbutton(container, text="Minimized when recording", variable=minimize_record_var, bg="#f0f0f0").pack(anchor="w", pady=(0, 10))

        btn_row = tk.Frame(container, bg="#f0f0f0")
        btn_row.pack(fill="x")

        def _apply_view() -> None:
            self.minimize_on_playback = bool(minimize_play_var.get())
            self.minimize_on_record = bool(minimize_record_var.get())
            self._close_view_setting_window()

        tk.Button(btn_row, text="Ok", width=10, command=_apply_view).pack(side="left", padx=(0, 6))
        tk.Button(btn_row, text="Cancel", width=10, command=self._close_view_setting_window).pack(side="right", padx=(6, 0))

        self.view_window.protocol("WM_DELETE_WINDOW", self._close_view_setting_window)

    def _close_view_setting_window(self) -> None:
        if self.view_window is not None:
            try:
                self.view_window.grab_release()
                self.view_window.destroy()
            except Exception:
                pass
        self.view_window = None

    def _open_other_setting_window(self) -> None:
        if self.other_window is not None and tk.Toplevel.winfo_exists(self.other_window):
            self.other_window.lift()
            self.other_window.focus_force()
            return

        self.other_window = tk.Toplevel(self.root)
        self.other_window.title("Other setting")
        self.other_window.resizable(False, False)
        self.other_window.transient(self.recorder_window or self.root)
        self.other_window.grab_set()

        container = tk.Frame(self.other_window, bg="#f0f0f0")
        container.pack(fill="both", expand=True, padx=12, pady=12)

        actions = [
            "Idle",
            "Quit",
            "Lock computer",
            "Log off computer",
            "Turn off computer",
            "Standby",
            "Hibernate",
        ]

        tk.Label(container, text="On playback complete:", bg="#f0f0f0").grid(row=0, column=0, sticky="w", pady=(0, 6))
        action_var = tk.StringVar(value=self.on_playback_complete)
        action_combo = ttk.Combobox(container, textvariable=action_var, values=actions, state="readonly", width=24)
        action_combo.grid(row=0, column=1, padx=(6, 0), pady=(0, 6))

        balloon_var = tk.BooleanVar(value=self.display_balloon_tip)
        tk.Checkbutton(container, text="Display balloon tip", variable=balloon_var, bg="#f0f0f0").grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 10))

        btn_row = tk.Frame(container, bg="#f0f0f0")
        btn_row.grid(row=2, column=0, columnspan=2, pady=(2, 0))

        def _apply_other() -> None:
            self.on_playback_complete = action_var.get() or "Idle"
            self.display_balloon_tip = bool(balloon_var.get())
            self._close_other_setting_window()

        tk.Button(btn_row, text="Ok", width=10, command=_apply_other).pack(side="left", padx=(0, 6))
        tk.Button(btn_row, text="Cancel", width=10, command=self._close_other_setting_window).pack(side="right", padx=(6, 0))

        self.other_window.protocol("WM_DELETE_WINDOW", self._close_other_setting_window)

    def _close_other_setting_window(self) -> None:
        if self.other_window is not None:
            try:
                self.other_window.grab_release()
                self.other_window.destroy()
            except Exception:
                pass
        self.other_window = None

    def _handle_playback_complete_action(self) -> None:
        action = (self.on_playback_complete or "Idle").lower()
        if action == "idle":
            return
        if action == "quit":
            try:
                self.root.after(0, self.root.destroy)
            except Exception:
                pass
            return
        if action.startswith("lock"):
            try:
                ctypes.windll.user32.LockWorkStation()
            except Exception:
                pass
            return
        if action.startswith("log off"):
            try:
                os.system("shutdown /l")
            except Exception:
                pass
            return
        if action.startswith("turn off"):
            try:
                os.system("shutdown /s /t 0")
            except Exception:
                pass
            return
        if action == "standby":
            try:
                os.system("rundll32.exe powrprof.dll,SetSuspendState Sleep")
            except Exception:
                pass
            return
        if action == "hibernate":
            try:
                os.system("shutdown /h")
            except Exception:
                pass

    def _start_pick_location(self) -> None:
        if self.selection_active:
            return
        # Switch to fixed mode when initiating a pick
        self.var_cursor_mode.set("fixed")
        self.selection_active = True
        self.status_label.config(text="Pick a location...")

        tooltip = tk.Toplevel(self.root)
        tooltip.overrideredirect(True)
        tooltip.attributes("-topmost", True)
        tooltip.attributes("-alpha", 0.9)
        tk.Label(tooltip, text="Click to confirm spot", bg="#333", fg="white", padx=8, pady=4).pack()
        self._pick_tooltip = tooltip

        self._update_tooltip_position()

        def on_click(x: float, y: float, _button: mouse.Button, pressed: bool):
            if not pressed:
                return
            self.root.after(0, lambda: self._finish_pick(int(x), int(y)))
            return False

        listener = mouse.Listener(on_click=on_click)
        self._pick_listener = listener
        listener.start()

    def _update_tooltip_position(self) -> None:
        if not self.selection_active or not self._pick_tooltip:
            return
        x = self.root.winfo_pointerx() + 12
        y = self.root.winfo_pointery() + 12
        self._pick_tooltip.geometry(f"+{x}+{y}")
        self._pick_follow_job = self.root.after(25, self._update_tooltip_position)

    def _finish_pick(self, x: int, y: int) -> None:
        self.var_pos_x.set(str(x))
        self.var_pos_y.set(str(y))
        self.status_label.config(text="Ready")
        self._end_pick_selection()

    def _end_pick_selection(self) -> None:
        self.selection_active = False
        if self._pick_follow_job is not None:
            try:
                self.root.after_cancel(self._pick_follow_job)
            except Exception:
                pass
            self._pick_follow_job = None
        if self._pick_tooltip is not None:
            try:
                self._pick_tooltip.destroy()
            except Exception:
                pass
            self._pick_tooltip = None
        if self._pick_listener is not None:
            try:
                self._pick_listener.stop()
            except Exception:
                pass
            self._pick_listener = None

    def _toggle_keyboard_frame(self, mode: str) -> None:
        if mode == "keyboard":
            # Restore grid if it was removed
            if not self.keyboard_frame.winfo_ismapped():
                self.keyboard_frame.grid(**self._keyboard_frame_grid)
        else:
            # Hide keyboard options when not in keyboard mode
            self.keyboard_frame.grid_remove()

    def _start_binding_key(self) -> None:
        if self.awaiting_key_binding:
            return
        self.awaiting_key_binding = True
        self.status_label.config(text="Listening for key...")
        self.var_target_key_label.set("Listening...")

        def on_press(key: keyboard.Key | keyboard.KeyCode):
            self.bound_key = key
            self.var_target_key_label.set(self._format_key(key))
            self.awaiting_key_binding = False
            self.status_label.config(text="Key bound")
            return False  # Stop this temporary listener

        listener = keyboard.Listener(on_press=on_press)
        listener.start()

    def _format_key(self, key: keyboard.Key | keyboard.KeyCode | None) -> str:
        if key is None:
            return "None"
        if isinstance(key, keyboard.KeyCode):
            if key.char:
                return key.char.upper()
            if key.vk is not None:
                return f"VK_{key.vk}"
            return "KeyCode"
        if isinstance(key, keyboard.Key):
            return key.name.upper()
        return str(key)

    def _serialize_key(self, key: keyboard.Key | keyboard.KeyCode | None) -> dict | None:
        if key is None:
            return None
        if isinstance(key, keyboard.Key):
            return {"type": "special", "value": key.name}
        if isinstance(key, keyboard.KeyCode):
            if key.char:
                return {"type": "char", "value": key.char}
            if key.vk is not None:
                return {"type": "vk", "value": key.vk}
        return None

    def _deserialize_key(self, data: dict | None) -> keyboard.Key | keyboard.KeyCode | None:
        if not data:
            return None
        key_type = data.get("type")
        value = data.get("value")
        try:
            if key_type == "special" and value:
                return getattr(keyboard.Key, value)
            if key_type == "char" and value:
                return keyboard.KeyCode.from_char(value)
            if key_type == "vk" and value is not None:
                return keyboard.KeyCode.from_vk(int(value))
        except Exception:
            return None
        return None

    def _load_settings(self) -> dict:
        defaults = {
            "hours": 0,
            "minutes": 0,
            "seconds": 0,
            "milliseconds": 100,
            "random_enabled": False,
            "random_range_ms": 50,
            "click_button": "Left",
            "click_type": "Single",
            "mode": "mouse",
            "target_key": None,
            "topmost": True,
        }
        if self.settings_path.exists():
            try:
                with self.settings_path.open("r", encoding="utf-8") as fh:
                    data = json.load(fh)
                    defaults.update(data)
            except Exception:
                pass
        return defaults

    def _save_settings(self) -> None:
        data = {
            "hours": self.var_hours.get(),
            "minutes": self.var_minutes.get(),
            "seconds": self.var_seconds.get(),
            "milliseconds": self.var_milliseconds.get(),
            "random_enabled": bool(self.var_random_enabled.get()),
            "random_range_ms": self.var_random_range_ms.get(),
            "click_button": self.var_click_button.get(),
            "click_type": self.var_click_type.get(),
            "mode": self.var_mode.get(),
            "target_key": self._serialize_key(self.bound_key),
            "topmost": bool(self.topmost_var.get()),
        }
        try:
            with self.settings_path.open("w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
        except Exception:
            pass

    def on_close(self) -> None:
        self.stop()
        self._end_pick_selection()
        self.stop_record()
        self.stop_playback()
        if self.worker_thread and self.worker_thread.is_alive():
            self.worker_thread.join(timeout=1.0)
        if self.hotkey_listener:
            self.hotkey_listener.stop()
        if getattr(self, "global_hotkeys", None):
            try:
                self.global_hotkeys.stop()
            except Exception:
                pass
        self._save_settings()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    app = AutoClickerApp()
    app.run()


if __name__ == "__main__":
    main()
