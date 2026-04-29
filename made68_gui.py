"""Tkinter GUI for MADE68PRO+ ZG lighting control (dark theme, rounded)."""

from __future__ import annotations

import colorsys
import os
import socket
import threading
import time
import tkinter as tk
from tkinter import ttk
from decimal import Decimal, InvalidOperation

from made68_light import (
    BACKLIGHT_BRIGHTNESS_DEFAULT,
    BACKLIGHT_DYNAMIC,
    BACKLIGHT_SPEED_MAX,
    BACKLIGHT_SPEED_MIN,
    BOX,
    BOX_DYNAMIC,
    BOX_VALUE_MAX,
    set_box,
    set_box_dynamic,
    set_box_hsv,
    set_backlight_dynamic,
    set_backlight_speed,
    set_panel,
)
from lighting_state import apply_lighting_state, load_state, update_backlight_state, update_boxlight_state
from coding_lights import _parse_status as parse_build_status, handle_status as handle_build_status
from binance_lights import (
    BinanceLightError,
    BinanceUsdMFuturesClient,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_PNL,
    TESTNET_BASE_URL,
    apply_levels as apply_binance_levels,
    get_position_pnl,
    get_trade_pnl,
    pnl_to_light_levels,
)


# ---------- dark theme tokens ----------
APP_BG = "#0f1217"
NAV_BG = "#14181f"
CARD_BG = "#171b22"
PANEL_BG = "#1b1f27"
SIDEBAR_BG = "#171b22"
SUNKEN_BG = "#11141a"
HOVER_BG = "#222730"
RAISED_BG = "#262b35"
BORDER = "#2a2f39"
DIVIDER = "#23272f"

TEXT = "#e6e8ec"
TEXT_DIM = "#b9bdc6"
MUTED = "#8a8f98"

BLUE = "#1677ff"
BLUE_HOVER = "#2b86ff"
BLUE_DIM = "#15314f"
BLUE_TINT = "#1a2533"

KEY_BG = "#22262d"
KEY_BORDER = "#3a3f4a"
KEY_TEXT = "#f5f7fa"
CHASSIS_OUTER = "#3a3f4a"
CHASSIS_INNER = "#1a1d24"

PANEL_COLORS = [
    ("Red",    "red",    "#ff2424"),
    ("Orange", "orange", "#ff8a1f"),
    ("Yellow", "yellow", "#ffe821"),
    ("Green",  "green",  "#22d046"),
    ("Blue",   "blue",   "#1a3df0"),
    ("Purple", "purple", "#d927ff"),
    ("White",  "white",  "#ffffff"),
]

BOX_SWATCHES = [
    "#ff1515", "#fff500", "#17ec38", "#16e6d8", "#0b27f2", "#ef14ff", "#ffffff", "#000000",
    "#ff7600", "#ff9800", "#ffc20f", "#ffee12", "#efff16", "#b9ff00", "#8cff00", "#64ef22",
    "#19e6d0", "#20cde0", "#1ab6df", "#1898e2", "#0879ea", "#0455e6", "#6a13ec", "#d914ef",
    "#ff1490", "#ff5da5", "#ffa06f", "#fbff68", "#b7f86a", "#7ff075", "#67e8b5", "#69dddf",
    "#72b6ed", "#8177f1", "#ef68b2", "#f472b6",
]

KEY_ROWS = [
    [("~\nEsc", 1), ("!\n1", 1), ("@\n2", 1), ("#\n3", 1), ("$\n4", 1), ("%\n5", 1), ("^\n6", 1), ("&\n7", 1), ("*\n8", 1), ("(\n9", 1), (")\n0", 1), ("-\n_", 1), ("+\n=", 1), ("Back Space", 2), ("Home", 1)],
    [("Tab", 1.35), ("Q", 1), ("W", 1), ("E", 1), ("R", 1), ("T", 1), ("Y", 1), ("U", 1), ("I", 1), ("O", 1), ("P", 1), ("{\n[", 1), ("}\n]", 1), ("|\n\\", 1.6), ("Delete", 1)],
    [("Caps", 1.65), ("A", 1), ("S", 1), ("D", 1), ("F", 1), ("G", 1), ("H", 1), ("J", 1), ("K", 1), ("L", 1), (":\n;", 1), ("\"\n'", 1), ("Enter", 2.25), ("PrtSc", 1)],
    [("Shift", 2.2), ("Z", 1), ("X", 1), ("C", 1), ("V", 1), ("B", 1), ("N", 1), ("M", 1), ("<\n,", 1), (">\n.", 1), ("?\n/", 1), ("Shift", 1.8), ("Up", 1), ("Insert", 1)],
    [("Ctrl", 1), ("Win/\nCmd", 1.2), ("Alt/\nOpt", 1.2), ("Space", 6.4), ("Alt/\nOpt", 1), ("Fn", 1), ("Ctrl", 1), ("Left", 1), ("Down", 1), ("Right", 1)],
]

PANEL_DYNAMIC_EFFECTS = ["Gradual", "Breathing", "Wave", "Ripple", "Reaction", "Random"]
BOX_DYNAMIC_EFFECTS = [
    ("Breathing",    "breathing"),
    ("RainbowMood",  "rainbowmood"),
    ("RainbowSwirl", "rainbowswirl"),
    ("Snake",        "snake"),
    ("Knight",       "knight"),
    ("Christmas",    "christmas"),
    ("RGB",          "rgb"),
    ("Alternatin",   "alternatin"),
    ("Random",       "random"),
    ("Rotate",       "rotate"),
]


# ---------- canvas helpers ----------
def round_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, r: float, **kw) -> int:
    """Draw a rounded rectangle as a smoothed polygon."""
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1,
        x2, y1 + r, x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2, x1, y2,
        x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, splinesteps=24, **kw)


class _Tooltip:
    def __init__(self, widget: tk.Widget, text: str) -> None:
        self.widget = widget
        self.text = text
        self.tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _show(self, _e=None) -> None:
        if self.tip is not None or not self.text:
            return
        x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2 - 28
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(
            self.tip, text=self.text, bg="#0a0c10", fg="#e6e8ec",
            font=("Segoe UI", 9), padx=8, pady=3,
            highlightbackground=BORDER, highlightthickness=1,
        ).pack()

    def _hide(self, _e=None) -> None:
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


# ---------- canvas-based widgets ----------
class RoundButton(tk.Canvas):
    """Rounded clickable canvas widget (button / chip / tab pill)."""

    def __init__(self, master: tk.Widget, *, width: int, height: int, text: str,
                 bg: str, fg: str, radius: int = 18,
                 hover_bg: str | None = None, active_bg: str | None = None,
                 active_fg: str | None = None,
                 font=("Segoe UI Semibold", 10),
                 parent_bg: str | None = None,
                 command=None) -> None:
        host_bg = parent_bg if parent_bg else master["bg"]
        super().__init__(master, width=width, height=height,
                         bg=host_bg, highlightthickness=0, bd=0)
        self.w = width
        self.h = height
        self.r = radius
        self.text = text
        self.font = font
        self.bg_color = bg
        self.fg_color = fg
        self.hover_bg = hover_bg or bg
        self.active_bg = active_bg or bg
        self.active_fg = active_fg or fg
        self.command = command
        self._is_active = False
        self._is_hover = False
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self.configure(cursor="hand2")
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        if self._is_active:
            bg = self.active_bg
            fg = self.active_fg
        elif self._is_hover:
            bg = self.hover_bg
            fg = self.fg_color
        else:
            bg = self.bg_color
            fg = self.fg_color
        round_rect(self, 0, 0, self.w, self.h, self.r, fill=bg, outline="")
        self.create_text(self.w / 2, self.h / 2, text=self.text, fill=fg, font=self.font)

    def _on_enter(self, _e=None) -> None:
        self._is_hover = True
        self._redraw()

    def _on_leave(self, _e=None) -> None:
        self._is_hover = False
        self._redraw()

    def _on_click(self, _e=None) -> None:
        if self.command:
            self.command()

    def set_active(self, active: bool) -> None:
        self._is_active = active
        self._redraw()


class Swatch(tk.Canvas):
    """Fixed-size rounded swatch with stable layout (no jitter)."""

    def __init__(self, master: tk.Widget, *, color: str, parent_bg: str,
                 width: int = 44, height: int = 32, radius: int = 10, command=None) -> None:
        super().__init__(master, width=width, height=height,
                         bg=parent_bg, highlightthickness=0, bd=0)
        self.w = width
        self.h = height
        self.r = radius
        self.color = color
        self.parent_bg = parent_bg
        self.command = command
        self._selected = False
        self._hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self.configure(cursor="hand2")
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        # Outer ring (always painted; uses parent_bg when idle so cell size stays fixed)
        if self._selected:
            ring = BLUE
        elif self._hover:
            ring = BLUE_HOVER
        else:
            ring = self.parent_bg
        round_rect(self, 0, 0, self.w, self.h, self.r + 2, fill=ring, outline="")
        # Color block inside ring (3 px inset)
        round_rect(self, 3, 3, self.w - 3, self.h - 3, self.r,
                   fill=self.color, outline="")
        # Subtle inner border for very dark / white swatches
        if self.color.lower() in ("#000000", "#ffffff"):
            round_rect(self, 3, 3, self.w - 3, self.h - 3, self.r,
                       fill="", outline="#3a3f4a", width=1)

    def _enter(self, _e=None) -> None:
        self._hover = True
        self._redraw()

    def _leave(self, _e=None) -> None:
        self._hover = False
        self._redraw()

    def _click(self, _e=None) -> None:
        if self.command:
            self.command()

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._redraw()


class PanelColorCard(tk.Canvas):
    """Wide rounded card showing a color block + name."""

    def __init__(self, master: tk.Widget, *, display: str, color: str, parent_bg: str,
                 width: int = 210, height: int = 70, radius: int = 20, command=None) -> None:
        super().__init__(master, width=width, height=height,
                         bg=parent_bg, highlightthickness=0, bd=0)
        self.w = width
        self.h = height
        self.r = radius
        self.display = display
        self.color = color
        self.parent_bg = parent_bg
        self.command = command
        self._selected = False
        self._hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self.configure(cursor="hand2")
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        if self._selected:
            border = BLUE
        elif self._hover:
            border = "#3a4a5e"
        else:
            border = BORDER
        bg = HOVER_BG if self._hover else RAISED_BG
        # Outer card with subtle border (drawn as larger rounded rect of border color)
        round_rect(self, 0, 0, self.w, self.h, self.r, fill=border, outline="")
        round_rect(self, 1.5, 1.5, self.w - 1.5, self.h - 1.5, self.r - 1, fill=bg, outline="")
        # color block on left
        bx1, by1, bx2, by2 = 12, 13, 56, 57
        round_rect(self, bx1, by1, bx2, by2, 12, fill=self.color, outline="")
        if self.color.lower() == "#ffffff":
            round_rect(self, bx1, by1, bx2, by2, 12, fill="", outline="#3a3f4a", width=1)
        self.create_text(76, self.h / 2, text=self.display, anchor="w",
                         fill=TEXT, font=("Segoe UI Semibold", 11))

    def _enter(self, _e=None) -> None:
        self._hover = True
        self._redraw()

    def _leave(self, _e=None) -> None:
        self._hover = False
        self._redraw()

    def _click(self, _e=None) -> None:
        if self.command:
            self.command()

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._redraw()


class EffectCard(tk.Canvas):
    """Wide rounded effect card."""

    def __init__(self, master: tk.Widget, *, label: str, parent_bg: str,
                 width: int = 200, height: int = 64, radius: int = 20, command=None) -> None:
        super().__init__(master, width=width, height=height,
                         bg=parent_bg, highlightthickness=0, bd=0)
        self.w = width
        self.h = height
        self.r = radius
        self.label = label
        self.parent_bg = parent_bg
        self.command = command
        self._hover = False
        self._active = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self.configure(cursor="hand2")
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        if self._active:
            border, bg, fg = BLUE, BLUE_TINT, "#ffffff"
        elif self._hover:
            border, bg, fg = "#3a4a5e", HOVER_BG, TEXT
        else:
            border, bg, fg = BORDER, RAISED_BG, TEXT
        round_rect(self, 0, 0, self.w, self.h, self.r, fill=border, outline="")
        round_rect(self, 1.5, 1.5, self.w - 1.5, self.h - 1.5, self.r - 1, fill=bg, outline="")
        self.create_text(self.w / 2, self.h / 2, text=self.label, fill=fg,
                         font=("Segoe UI Semibold", 11))

    def _enter(self, _e=None) -> None:
        self._hover = True
        self._redraw()

    def _leave(self, _e=None) -> None:
        self._hover = False
        self._redraw()

    def _click(self, _e=None) -> None:
        if self.command:
            self.command()

    def set_active(self, active: bool) -> None:
        self._active = active
        self._redraw()


class ToggleSwitch(tk.Canvas):
    """Rounded toggle switch driven by a BooleanVar."""

    def __init__(self, master: tk.Widget, *, var: tk.BooleanVar, parent_bg: str,
                 width: int = 44, height: int = 22, on_change=None) -> None:
        super().__init__(master, width=width, height=height,
                         bg=parent_bg, highlightthickness=0, bd=0)
        self.w = width
        self.h = height
        self.var = var
        self.on_change = on_change
        self.bind("<Button-1>", self._click)
        self.configure(cursor="hand2")
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        on = self.var.get()
        track_bg = BLUE if on else "#3a3f4a"
        round_rect(self, 0, 0, self.w, self.h, self.h / 2, fill=track_bg, outline="")
        knob_r = (self.h - 6) / 2
        cx = self.w - knob_r - 3 if on else knob_r + 3
        cy = self.h / 2
        self.create_oval(cx - knob_r, cy - knob_r, cx + knob_r, cy + knob_r,
                         fill="#ffffff", outline="")

    def _click(self, _e=None) -> None:
        self.var.set(not self.var.get())
        self._redraw()
        if self.on_change:
            self.on_change(self.var.get())


class SpeedSlider(tk.Canvas):
    """Dark-theme slider that stays visible in the narrow Details panel."""

    def __init__(
        self,
        master: tk.Widget,
        *,
        var: tk.IntVar,
        lo: int,
        hi: int,
        parent_bg: str,
        width: int = 210,
        height: int = 28,
        command=None,
    ) -> None:
        super().__init__(
            master,
            width=width,
            height=height,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
        )
        self.w = width
        self.h = height
        self.var = var
        self.lo = lo
        self.hi = hi
        self.command = command
        self.configure(cursor="hand2")
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        self._redraw()

    def _track(self) -> tuple[int, int, int]:
        return 10, self.w - 10, self.h // 2

    def _x_for_value(self, value: int) -> float:
        x0, x1, _ = self._track()
        ratio = (value - self.lo) / max(1, self.hi - self.lo)
        return x0 + ratio * (x1 - x0)

    def _value_for_x(self, x: float) -> int:
        x0, x1, _ = self._track()
        ratio = (max(x0, min(x1, x)) - x0) / (x1 - x0)
        return int(round(self.lo + ratio * (self.hi - self.lo)))

    def _redraw(self) -> None:
        self.delete("all")
        x0, x1, cy = self._track()
        value = max(self.lo, min(self.hi, int(self.var.get())))
        kx = self._x_for_value(value)
        self.create_line(x0, cy, x1, cy, fill="#343a45", width=5, capstyle="round")
        self.create_line(x0, cy, kx, cy, fill=BLUE, width=4, capstyle="round")
        self.create_oval(kx - 7, cy - 7, kx + 7, cy + 7, fill="#f5f7fa", outline=BLUE, width=2)

    def _drag(self, event) -> None:
        value = self._value_for_x(event.x)
        if value != int(self.var.get()):
            self.var.set(value)
            if self.command:
                self.command(value)
        self._redraw()


# ---------- main GUI ----------
class LightingGui:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("MADE68PRO+ ZG Lighting")
        self.root.geometry("1280x860")
        self.root.minsize(1140, 780)
        self.root.configure(bg=APP_BG)

        self.page = tk.StringVar(value="lighting")
        self.zone = tk.StringVar(value="panel")
        self.mode = tk.StringVar(value="static")
        self.status = tk.StringVar(value="Ready")
        self.speed = tk.IntVar(value=3)

        self.hsb_hue = tk.IntVar(value=0)
        self.hsb_saturation = tk.IntVar(value=255)
        self.hsb_brightness = tk.IntVar(value=BOX_VALUE_MAX)

        self.backlight_on = tk.BooleanVar(value=True)
        self.boxlight_on = tk.BooleanVar(value=True)

        self.dynamic_thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.nav_items: list[dict[str, object]] = []

        self.compile_enabled = tk.BooleanVar(value=False)
        self.compile_status = tk.StringVar(value="Off")
        self.compile_stop_event = threading.Event()
        self.compile_thread: threading.Thread | None = None

        self.binance_enabled = tk.BooleanVar(value=False)
        self.binance_status = tk.StringVar(value="Idle")
        self.binance_pnl_text = tk.StringVar(value="0.000000 USDT")
        self.binance_light_text = tk.StringVar(value="No signal")
        self.binance_stop_event = threading.Event()
        self.binance_thread: threading.Thread | None = None
        self.binance_api_key = tk.StringVar(value=os.environ.get("BINANCE_FUTURES_TESTNET_API_KEY", ""))
        self.binance_api_secret = tk.StringVar(value=os.environ.get("BINANCE_FUTURES_TESTNET_API_SECRET", ""))
        self.binance_symbol = tk.StringVar(value="BTCUSDT")
        self.binance_mode = tk.StringVar(value="position")
        self.binance_order_id = tk.StringVar(value="")
        self.binance_position_side = tk.StringVar(value="AUTO")
        self.binance_leg_side = tk.StringVar(value="AUTO")
        self.binance_max_pnl = tk.StringVar(value=str(DEFAULT_MAX_PNL))
        self.binance_interval = tk.StringVar(value=str(DEFAULT_INTERVAL))
        self.binance_max_backlight = tk.IntVar(value=BACKLIGHT_BRIGHTNESS_DEFAULT)
        self.binance_max_box_value = tk.IntVar(value=BOX_VALUE_MAX)

        # Backlight = the per-key glow visible through key gaps.
        # Box light = the long light box on top of the keyboard.
        self._backlight_hex: str | None = None    # None → no glow yet
        self._box_hex: str = "#ff2424"            # default red strip
        self._selected_panel: str | None = None
        self._selected_box: int | None = None
        self._active_dynamic: str | None = None
        self._hsb_send_after: str | None = None
        self._speed_status_after: str | None = None
        self._speed_send_after: str | None = None
        self.sidebar_scroll: tk.Canvas | None = None
        self.sidebar_items: tk.Frame | None = None

        self._build()
        self._render_page()

    # ---------- root layout ----------
    def _build(self) -> None:
        self._build_nav()
        self._build_keyboard()
        self._build_main_card()

    def _build_nav(self) -> None:
        nav = tk.Frame(self.root, bg=NAV_BG, height=52)
        nav.pack(fill="x")
        nav.pack_propagate(False)

        center = tk.Frame(nav, bg=NAV_BG)
        center.pack(expand=True)

        items = [
            ("lighting", "Lighting", False),
            ("coding", "Coding", False),
            ("settings", "Settings", True),
        ]
        self.nav_items = []
        for key, label, has_dot in items:
            holder = tk.Frame(center, bg=NAV_BG)
            holder.pack(side="left", padx=28, pady=6)
            holder.configure(cursor="hand2")

            line = tk.Frame(holder, bg=NAV_BG)
            line.pack()
            label_widget = tk.Label(line, text=label, bg=NAV_BG, fg=MUTED, font=("Segoe UI", 10))
            label_widget.pack(side="left")
            if has_dot:
                dot = tk.Canvas(line, width=8, height=8, bg=NAV_BG, highlightthickness=0, bd=0)
                dot.create_oval(3, 3, 7, 7, fill="#ff4d4f", outline="")
                dot.pack(side="left", padx=(6, 0))

            bar_canvas = tk.Canvas(holder, width=70, height=4, bg=NAV_BG, highlightthickness=0, bd=0)
            bar_canvas.pack(pady=(8, 0))

            for widget in (holder, line, label_widget, bar_canvas):
                widget.bind("<Button-1>", lambda _e, page=key: self._switch_page(page))

            self.nav_items.append({"key": key, "label": label_widget, "bar": bar_canvas})

        tk.Frame(self.root, bg=DIVIDER, height=1).pack(fill="x")
        self._render_nav()

    def _render_nav(self) -> None:
        active_page = self.page.get()
        for item in self.nav_items:
            key = item["key"]
            label = item["label"]
            bar = item["bar"]
            if not isinstance(label, tk.Label) or not isinstance(bar, tk.Canvas):
                continue
            active = key == active_page
            label.configure(
                fg=TEXT if active else MUTED,
                font=("Segoe UI Semibold", 10) if active else ("Segoe UI", 10),
            )
            bar.delete("all")
            if active:
                round_rect(bar, 0, 0, 70, 4, 2, fill=BLUE, outline="")

    def _switch_page(self, page: str) -> None:
        if page == self.page.get():
            return
        if page != "lighting":
            self.stop_dynamic()
        self.page.set(page)
        self._render_nav()
        self._render_page()

    def _build_keyboard(self) -> None:
        area = tk.Frame(self.root, bg=APP_BG, height=360)
        area.pack(fill="x")
        area.pack_propagate(False)

        self.kb_canvas = tk.Canvas(area, width=900, height=320, bg=APP_BG, highlightthickness=0)
        self.kb_canvas.pack(pady=(28, 0))
        self._draw_keyboard()

    def _draw_keyboard(self) -> None:
        c = self.kb_canvas
        c.delete("all")
        backlight = self._backlight_hex   # may be None = no glow
        box = self._box_hex

        unit = 42
        gap = 4
        row_width = max(sum(int(unit * span) for _, span in row) + (len(row) - 1) * gap for row in KEY_ROWS)
        kb_height = 5 * unit + 4 * gap

        chassis_pad_x = 30
        chassis_pad_y = 16
        strip_h = 26
        strip_gap = 14

        chassis_w = row_width + 2 * chassis_pad_x
        chassis_h = strip_h + strip_gap + kb_height + 2 * chassis_pad_y
        x0 = (int(c["width"]) - chassis_w) // 2
        y0 = 6

        # outer chassis (rounded)
        round_rect(c, x0, y0, x0 + chassis_w, y0 + chassis_h, 28,
                   fill=CHASSIS_OUTER, outline="")
        # inner well
        round_rect(c, x0 + 6, y0 + 6, x0 + chassis_w - 6, y0 + chassis_h - 6, 24,
                   fill=CHASSIS_INNER, outline="")

        # box-light strip on top of the keyboard
        sx0 = x0 + chassis_pad_x
        sy0 = y0 + chassis_pad_y
        round_rect(c, sx0, sy0, sx0 + row_width, sy0 + strip_h, 10,
                   fill=box, outline="")

        # backlight well behind the keys (light leaks through key gaps)
        ky_top = sy0 + strip_h + strip_gap
        ky_bottom = ky_top + 5 * unit + 4 * gap
        if backlight is not None:
            well_pad = 4
            round_rect(c, sx0 - well_pad, ky_top - well_pad,
                       sx0 + row_width + well_pad, ky_bottom + well_pad,
                       12, fill=backlight, outline="")

        # keys (drawn on top so the backlight shows only through 4 px gaps)
        ky = ky_top
        for row in KEY_ROWS:
            x = sx0
            for label, span in row:
                w = int(unit * span)
                round_rect(c, x + 1, ky + 1, x + w - 1, ky + unit - 1, 9,
                           fill=KEY_BG, outline=KEY_BORDER, width=1)
                shown = (label.replace("Up", "↑").replace("Left", "←")
                              .replace("Down", "↓").replace("Right", "→"))
                font_size = 9 if "\n" in shown or len(shown) > 4 else 10
                c.create_text(x + w / 2, ky + unit / 2, text=shown,
                              fill=KEY_TEXT, font=("Segoe UI Bold", font_size))
                x += w + gap
            ky += unit + gap

    def _build_main_card(self) -> None:
        self.page_host = tk.Frame(self.root, bg=CARD_BG)
        self.page_host.pack(fill="both", expand=True)

    def _render_page(self) -> None:
        for child in self.page_host.winfo_children():
            child.destroy()
        page = self.page.get()
        if page == "coding":
            self._build_coding_page(self.page_host)
        elif page == "settings":
            self._build_settings_page(self.page_host)
        else:
            self._build_lighting_card(self.page_host)
            self._render_controls()

    def _build_lighting_card(self, parent: tk.Widget) -> None:
        outer = tk.Frame(parent, bg=CARD_BG)
        outer.pack(fill="both", expand=True)

        # tab pills bar
        tab_bar = tk.Frame(outer, bg=CARD_BG, height=68)
        tab_bar.pack(fill="x")
        tab_bar.pack_propagate(False)

        pill_host = tk.Canvas(tab_bar, width=210, height=40, bg=CARD_BG, highlightthickness=0, bd=0)
        pill_host.pack(pady=14)
        # pill background (sunken track)
        round_rect(pill_host, 0, 0, 210, 40, 20, fill=SUNKEN_BG, outline="")

        self.panel_btn = RoundButton(
            pill_host, width=98, height=32, text="Backlight",
            bg=SUNKEN_BG, fg=TEXT_DIM,
            hover_bg=HOVER_BG, active_bg=BLUE, active_fg="#ffffff",
            radius=16, parent_bg=SUNKEN_BG,
            command=lambda: self._switch_zone("panel"),
        )
        self.box_btn = RoundButton(
            pill_host, width=98, height=32, text="Box light",
            bg=SUNKEN_BG, fg=TEXT_DIM,
            hover_bg=HOVER_BG, active_bg=BLUE, active_fg="#ffffff",
            radius=16, parent_bg=SUNKEN_BG,
            command=lambda: self._switch_zone("box"),
        )
        pill_host.create_window(7, 4, window=self.panel_btn, anchor="nw")
        pill_host.create_window(105, 4, window=self.box_btn, anchor="nw")

        # body
        body = tk.Frame(outer, bg=CARD_BG)
        body.pack(fill="both", expand=True)

        sidebar = tk.Frame(body, bg=SIDEBAR_BG, width=210)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        self.sidebar = sidebar

        self.content = tk.Frame(body, bg=CARD_BG)
        self.content.pack(side="left", fill="both", expand=True)

        footer = tk.Frame(outer, bg=CARD_BG, height=32)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        tk.Label(footer, text="●", bg=CARD_BG, fg=BLUE, font=("Segoe UI", 11)).pack(side="left", padx=(20, 6))
        tk.Label(footer, textvariable=self.status, bg=CARD_BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")

    # ---------- coding page ----------
    def _build_coding_page(self, parent: tk.Widget) -> None:
        outer = tk.Frame(parent, bg=CARD_BG)
        outer.pack(fill="both", expand=True, padx=28, pady=24)

        tk.Label(
            outer,
            text="Coding",
            bg=CARD_BG,
            fg=TEXT,
            font=("Segoe UI Semibold", 18),
        ).pack(anchor="w")

        body = tk.Frame(outer, bg=CARD_BG)
        body.pack(fill="both", expand=True, pady=(20, 0))

        left = tk.Frame(body, bg=CARD_BG)
        left.pack(side="left", fill="both", expand=True, padx=(0, 14))
        right = tk.Frame(body, bg=CARD_BG)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))

        self._build_compile_card(left)
        self._build_binance_card(right)

    def _build_compile_card(self, parent: tk.Widget) -> None:
        card = self._section_card(parent)
        header = tk.Frame(card, bg=PANEL_BG)
        header.pack(fill="x", padx=24, pady=(22, 8))
        tk.Label(
            header,
            text="Build Result",
            bg=PANEL_BG,
            fg=TEXT,
            font=("Segoe UI Semibold", 13),
        ).pack(side="left")
        ToggleSwitch(
            header,
            var=self.compile_enabled,
            parent_bg=PANEL_BG,
            on_change=self._on_compile_toggle,
        ).pack(side="right")

        info = tk.Frame(card, bg=PANEL_BG)
        info.pack(fill="x", padx=24, pady=(10, 22))
        self._info_row(info, "UDP", "0.0.0.0:10203")
        self._info_row(info, "Status", self.compile_status)
        self._info_row(info, "Message", '{"compile":1} / {"error":1}')

    def _build_binance_card(self, parent: tk.Widget) -> None:
        card = self._section_card(parent)
        top = tk.Frame(card, bg=PANEL_BG)
        top.pack(fill="x", padx=24, pady=(22, 8))
        tk.Label(
            top,
            text="Binance USD-M Testnet",
            bg=PANEL_BG,
            fg=TEXT,
            font=("Segoe UI Semibold", 13),
        ).pack(side="left")
        ToggleSwitch(
            top,
            var=self.binance_enabled,
            parent_bg=PANEL_BG,
            on_change=self._on_binance_toggle,
        ).pack(side="right")

        form = tk.Frame(card, bg=PANEL_BG)
        form.pack(fill="x", padx=24, pady=(8, 10))
        self._entry_row(form, "API Key", self.binance_api_key)
        self._entry_row(form, "Secret", self.binance_api_secret, show="*")

        line = tk.Frame(form, bg=PANEL_BG)
        line.pack(fill="x", pady=7)
        self._entry_cell(line, "Symbol", self.binance_symbol, width=12)
        self._combo_cell(line, "Mode", self.binance_mode, ("position", "trade"), width=12)
        self._entry_cell(line, "Order ID", self.binance_order_id, width=16)

        line2 = tk.Frame(form, bg=PANEL_BG)
        line2.pack(fill="x", pady=7)
        self._combo_cell(line2, "Position", self.binance_position_side, ("AUTO", "BOTH", "LONG", "SHORT"), width=12)
        self._combo_cell(line2, "Leg", self.binance_leg_side, ("AUTO", "LONG", "SHORT"), width=12)
        self._entry_cell(line2, "Max PnL", self.binance_max_pnl, width=12)
        self._entry_cell(line2, "Interval", self.binance_interval, width=10)

        sliders = tk.Frame(card, bg=PANEL_BG)
        sliders.pack(fill="x", padx=24, pady=(8, 12))
        self._coding_slider(sliders, "Backlight Max", self.binance_max_backlight, 1, BACKLIGHT_BRIGHTNESS_DEFAULT)
        self._coding_slider(sliders, "Box Max", self.binance_max_box_value, 1, BOX_VALUE_MAX)

        actions = tk.Frame(card, bg=PANEL_BG)
        actions.pack(fill="x", padx=24, pady=(6, 16))
        RoundButton(
            actions,
            width=116,
            height=34,
            text="Read once",
            bg=RAISED_BG,
            fg=TEXT,
            hover_bg=HOVER_BG,
            active_bg=BLUE,
            active_fg="#ffffff",
            radius=16,
            parent_bg=PANEL_BG,
            command=self._run_binance_once,
        ).pack(side="left")

        live = tk.Frame(card, bg=PANEL_BG)
        live.pack(fill="x", padx=24, pady=(2, 22))
        self._info_row(live, "PnL", self.binance_pnl_text)
        self._info_row(live, "Light", self.binance_light_text)
        self._info_row(live, "Status", self.binance_status)

    def _build_settings_page(self, parent: tk.Widget) -> None:
        outer = tk.Frame(parent, bg=CARD_BG)
        outer.pack(fill="both", expand=True, padx=28, pady=24)
        card = self._section_card(outer)
        tk.Label(
            card,
            text="Settings",
            bg=PANEL_BG,
            fg=TEXT,
            font=("Segoe UI Semibold", 16),
        ).pack(anchor="w", padx=24, pady=(22, 8))
        tk.Label(
            card,
            text="No editable settings yet.",
            bg=PANEL_BG,
            fg=MUTED,
            font=("Segoe UI", 10),
        ).pack(anchor="w", padx=24, pady=(0, 22))

    def _section_card(self, parent: tk.Widget) -> tk.Frame:
        card = tk.Frame(parent, bg=PANEL_BG)
        card.pack(fill="both", expand=True, pady=(0, 18))
        return card

    def _entry_row(self, parent: tk.Widget, label: str, var: tk.StringVar, show: str | None = None) -> None:
        row = tk.Frame(parent, bg=PANEL_BG)
        row.pack(fill="x", pady=7)
        tk.Label(row, text=label, bg=PANEL_BG, fg=TEXT, font=("Segoe UI", 10), width=10, anchor="w").pack(side="left")
        entry = tk.Entry(
            row,
            textvariable=var,
            show=show,
            bg=SUNKEN_BG,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=BLUE,
        )
        entry.pack(side="left", fill="x", expand=True)

    def _entry_cell(self, parent: tk.Widget, label: str, var: tk.StringVar, width: int = 12) -> None:
        cell = tk.Frame(parent, bg=PANEL_BG)
        cell.pack(side="left", padx=(0, 14))
        tk.Label(cell, text=label, bg=PANEL_BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        tk.Entry(
            cell,
            textvariable=var,
            width=width,
            bg=SUNKEN_BG,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=BLUE,
        ).pack(anchor="w", pady=(3, 0))

    def _combo_cell(self, parent: tk.Widget, label: str, var: tk.StringVar, values: tuple[str, ...], width: int = 12) -> None:
        cell = tk.Frame(parent, bg=PANEL_BG)
        cell.pack(side="left", padx=(0, 14))
        tk.Label(cell, text=label, bg=PANEL_BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        combo = ttk.Combobox(cell, textvariable=var, values=values, width=width, state="readonly")
        combo.pack(anchor="w", pady=(3, 0))

    def _info_row(self, parent: tk.Widget, label: str, value: str | tk.StringVar) -> None:
        row = tk.Frame(parent, bg=PANEL_BG)
        row.pack(fill="x", pady=5)
        tk.Label(row, text=label, bg=PANEL_BG, fg=MUTED, font=("Segoe UI", 10), width=10, anchor="w").pack(side="left")
        if isinstance(value, tk.StringVar):
            tk.Label(row, textvariable=value, bg=PANEL_BG, fg=TEXT, font=("Segoe UI Semibold", 10), anchor="w").pack(
                side="left", fill="x", expand=True
            )
        else:
            tk.Label(row, text=value, bg=PANEL_BG, fg=TEXT, font=("Segoe UI Semibold", 10), anchor="w").pack(
                side="left", fill="x", expand=True
            )

    def _coding_slider(self, parent: tk.Widget, label: str, var: tk.IntVar, lo: int, hi: int) -> None:
        row = tk.Frame(parent, bg=PANEL_BG)
        row.pack(fill="x", pady=7)
        top = tk.Frame(row, bg=PANEL_BG)
        top.pack(fill="x")
        tk.Label(top, text=label, bg=PANEL_BG, fg=TEXT, font=("Segoe UI", 10)).pack(side="left")
        value_label = tk.Label(top, text=str(int(var.get())), bg=PANEL_BG, fg=TEXT, font=("Segoe UI Semibold", 10))
        value_label.pack(side="right")

        def update(value: int) -> None:
            value_label.configure(text=str(value))

        SpeedSlider(
            row,
            var=var,
            lo=lo,
            hi=hi,
            parent_bg=PANEL_BG,
            width=320,
            height=34,
            command=update,
        ).pack(anchor="w", pady=(6, 0))

    # ---------- sidebar ----------
    def _render_sidebar(self) -> None:
        for w in self.sidebar.winfo_children():
            w.destroy()
        self.sidebar_scroll = None
        self.sidebar_items = None

        zone = self.zone.get()
        items: list[tuple[str, str, str]] = [("Static", "static", "static")]
        if zone == "panel":
            items += [(name, "panel-dyn", name) for name in PANEL_DYNAMIC_EFFECTS]
        else:
            items += [(label, "box-dyn", key) for label, key in BOX_DYNAMIC_EFFECTS]

        bottom = tk.Frame(self.sidebar, bg=SIDEBAR_BG)
        bottom.pack(side="bottom", fill="x", padx=18, pady=14)
        zone_label = "Backlight" if zone == "panel" else "Box light"
        zone_var = self.backlight_on if zone == "panel" else self.boxlight_on
        tk.Label(bottom, text=zone_label, bg=SIDEBAR_BG, fg=TEXT, font=("Segoe UI", 10)).pack(side="left")
        ToggleSwitch(
            bottom, var=zone_var, parent_bg=SIDEBAR_BG,
            on_change=lambda on, z=zone_label: self._set_status(f"{z} {'on' if on else 'off'}"),
        ).pack(side="right")

        scroll = tk.Canvas(self.sidebar, bg=SIDEBAR_BG, highlightthickness=0, bd=0)
        scroll.pack(side="top", fill="both", expand=True)
        items_frame = tk.Frame(scroll, bg=SIDEBAR_BG)
        window = scroll.create_window(0, 0, window=items_frame, anchor="nw")
        self.sidebar_scroll = scroll
        self.sidebar_items = items_frame

        def update_scroll_region(_e=None) -> None:
            scroll.configure(scrollregion=scroll.bbox("all"))

        def fit_inner_width(event) -> None:
            scroll.itemconfigure(window, width=event.width)

        items_frame.bind("<Configure>", update_scroll_region)
        scroll.bind("<Configure>", fit_inner_width)
        scroll.bind("<MouseWheel>", self._on_sidebar_mousewheel)
        items_frame.bind("<MouseWheel>", self._on_sidebar_mousewheel)

        for label, kind, payload in items:
            self._sidebar_item(label, kind, payload)

    def _on_sidebar_mousewheel(self, event) -> str:
        if self.sidebar_scroll is not None:
            delta = -1 if event.delta > 0 else 1
            self.sidebar_scroll.yview_scroll(delta * 3, "units")
        return "break"

    def _sidebar_item(self, label: str, kind: str, payload: str) -> None:
        is_static = kind == "static"
        is_dyn = kind in ("panel-dyn", "box-dyn")
        active = (is_static and self.mode.get() == "static") or (
            is_dyn and self.mode.get() == "dynamic" and self._active_dynamic == payload.lower()
        )

        parent = self.sidebar_items if self.sidebar_items is not None else self.sidebar
        canvas = tk.Canvas(parent, width=190, height=42,
                           bg=SIDEBAR_BG, highlightthickness=0, bd=0)
        canvas.pack(padx=10, pady=(8 if is_static else 2, 0))
        canvas.configure(cursor="hand2")

        def paint(state: str) -> None:
            canvas.delete("all")
            if state == "active":
                bg, fg = BLUE_DIM, BLUE
                font = ("Segoe UI Semibold", 11)
            elif state == "hover":
                bg, fg = HOVER_BG, TEXT
                font = ("Segoe UI", 11)
            else:
                bg, fg = SIDEBAR_BG, TEXT_DIM
                font = ("Segoe UI", 11)
            round_rect(canvas, 0, 0, 190, 42, 16, fill=bg, outline="")
            canvas.create_text(18, 21, text=label, anchor="w", fill=fg, font=font)

        paint("active" if active else "idle")

        def on_enter(_e=None):
            if not active:
                paint("hover")

        def on_leave(_e=None):
            if not active:
                paint("idle")

        def on_click(_e=None):
            if is_static:
                self._switch_mode("static")
            else:
                self._active_dynamic = payload.lower()
                self._switch_mode("dynamic")
                self.start_dynamic(payload)

        canvas.bind("<Enter>", on_enter)
        canvas.bind("<Leave>", on_leave)
        canvas.bind("<Button-1>", on_click)
        canvas.bind("<MouseWheel>", self._on_sidebar_mousewheel)

    # ---------- toggle handling ----------
    def _switch_zone(self, zone: str) -> None:
        if zone == self.zone.get():
            return
        self.stop_dynamic()
        self._active_dynamic = None
        self.zone.set(zone)
        self.mode.set("static")
        self._render_controls()

    def _switch_mode(self, mode: str) -> None:
        if mode == "static":
            self.stop_dynamic()
            self._active_dynamic = None
        self.mode.set(mode)
        self._render_controls()

    def _render_controls(self) -> None:
        zone = self.zone.get()
        self.panel_btn.set_active(zone == "panel")
        self.box_btn.set_active(zone == "box")

        for child in self.content.winfo_children():
            child.destroy()
        self._render_sidebar()

        if zone == "panel":
            if self.mode.get() == "static":
                self._render_panel_static()
            else:
                self._render_panel_dynamic()
        else:
            # Box light: same UI for static and dynamic. Dynamic effect is handled
            # by the firmware; users can still pick a swatch / tweak HSB on top.
            self._render_box_view()

    # ---------- panel light views ----------
    def _render_panel_static(self) -> None:
        wrap = tk.Frame(self.content, bg=CARD_BG)
        wrap.pack(fill="both", expand=True, padx=36, pady=24)

        tk.Label(wrap, text="Color Scheme", bg=CARD_BG, fg=TEXT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(wrap, text="Click a color block to apply it.", bg=CARD_BG, fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 16))

        grid = tk.Frame(wrap, bg=CARD_BG)
        grid.pack(anchor="nw")
        cols = 4
        for i, (display, name, color) in enumerate(PANEL_COLORS):
            card = PanelColorCard(
                grid, display=display, color=color, parent_bg=CARD_BG,
                command=lambda n=name, c=color: self._send_panel(n, c),
            )
            card.set_selected(self._selected_panel == name)
            card.grid(row=i // cols, column=i % cols, padx=10, pady=10, sticky="nsew")

    def _render_panel_dynamic(self) -> None:
        outer = tk.Frame(self.content, bg=CARD_BG)
        outer.pack(fill="both", expand=True, padx=24, pady=20)

        left = tk.Frame(outer, bg=CARD_BG)
        left.pack(side="left", fill="both", expand=True, padx=(12, 12))

        tk.Label(left, text="Color Scheme", bg=CARD_BG, fg=TEXT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(left, text="Pick a native firmware animation.",
                 bg=CARD_BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 16))

        grid = tk.Frame(left, bg=CARD_BG)
        grid.pack(anchor="nw")
        for i, name in enumerate(PANEL_DYNAMIC_EFFECTS):
            card = EffectCard(
                grid, label=name, parent_bg=CARD_BG,
                command=lambda n=name: (
                    setattr(self, "_active_dynamic", n.lower()),
                    self.start_dynamic(n),
                    self._render_controls(),
                ),
            )
            card.set_active(self._active_dynamic == name.lower())
            card.grid(row=i // 4, column=i % 4, padx=8, pady=8, sticky="nsew")

        right = tk.Frame(outer, bg=CARD_BG, width=360)
        right.pack(side="right", fill="y", padx=(0, 12))
        right.pack_propagate(False)
        self._render_speed_details(right)

    # ---------- box light view (same for static & dynamic) ----------
    def _render_box_view(self) -> None:
        outer = tk.Frame(self.content, bg=CARD_BG)
        outer.pack(fill="both", expand=True, padx=24, pady=20)

        left = tk.Frame(outer, bg=PANEL_BG)
        left.pack(side="left", fill="both", expand=True, padx=(12, 12))

        head = tk.Frame(left, bg=PANEL_BG)
        head.pack(fill="x", padx=22, pady=(18, 6))
        tk.Label(head, text="Color Scheme", bg=PANEL_BG, fg=TEXT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(head, text="Click a swatch to set the box-light color.",
                 bg=PANEL_BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))

        grid = tk.Frame(left, bg=PANEL_BG)
        grid.pack(padx=22, pady=(14, 22), anchor="nw")
        cols = 12
        count = min(len(BOX_SWATCHES), len(BOX))
        for i in range(count):
            color = BOX_SWATCHES[i]
            sw = Swatch(
                grid, color=color, parent_bg=PANEL_BG,
                command=lambda idx=i, c=color: self._send_box(idx, c),
            )
            sw.set_selected(self._selected_box == i)
            sw.grid(row=i // cols, column=i % cols, padx=2, pady=2)
            _Tooltip(sw, f"#{i + 1}  {color.upper()}")

        right = tk.Frame(outer, bg=PANEL_BG, width=440)
        right.pack(side="right", fill="y", padx=(0, 12))
        right.pack_propagate(False)

        if self.mode.get() == "dynamic":
            self._render_speed_details(right, bg=PANEL_BG)
        else:
            rhead = tk.Frame(right, bg=PANEL_BG)
            rhead.pack(fill="x", padx=22, pady=(18, 6))
            tk.Label(rhead, text="HSB", bg=PANEL_BG, fg=TEXT,
                     font=("Segoe UI Semibold", 12)).pack(anchor="w")
            tk.Label(rhead, text="Live HSB control.", bg=PANEL_BG, fg=MUTED,
                     font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))

            sliders = tk.Frame(right, bg=PANEL_BG)
            sliders.pack(fill="x", padx=22, pady=(20, 22))
            self._hsb_slider(sliders, "Hue", self.hsb_hue, 0, 255)
            self._hsb_slider(sliders, "Saturation", self.hsb_saturation, 0, 255)
            self._hsb_slider(sliders, "Brightness", self.hsb_brightness, 0, BOX_VALUE_MAX)

    # ---------- slider widgets ----------
    def _render_speed_details(self, parent: tk.Widget, bg: str | None = None) -> None:
        bg = bg or parent["bg"]
        head = tk.Frame(parent, bg=bg)
        head.pack(fill="x", padx=22, pady=(18, 6))
        tk.Label(head, text="Details", bg=bg, fg=TEXT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")

        sliders = tk.Frame(parent, bg=bg)
        sliders.pack(fill="x", padx=22, pady=(20, 22))
        self._speed_slider_row(sliders, bg)

    def _speed_slider_row(self, parent: tk.Widget, bg: str) -> None:
        row = tk.Frame(parent, bg=bg, width=300, height=62)
        row.pack(anchor="w", pady=8)
        row.pack_propagate(False)

        top = tk.Frame(row, bg=bg)
        top.pack(fill="x")
        tk.Label(top, text="Speed", bg=bg, fg=TEXT, font=("Segoe UI", 10),
                 anchor="w").pack(side="left")
        value_label = tk.Label(top, text=str(int(self.speed.get())),
                               bg=bg, fg=TEXT, font=("Segoe UI Semibold", 10),
                               width=3, anchor="e")
        value_label.pack(side="right")

        def update(value: int) -> None:
            value_label.configure(text=f"{value}")
            self._on_speed_change(value)

        SpeedSlider(
            row,
            var=self.speed,
            lo=BACKLIGHT_SPEED_MIN,
            hi=BACKLIGHT_SPEED_MAX,
            parent_bg=bg,
            width=280,
            height=34,
            command=update,
        ).pack(anchor="w", pady=(8, 0))

    def _slider_row(
        self,
        parent: tk.Widget,
        label: str,
        var: tk.IntVar,
        lo: int,
        hi: int,
        command=None,
    ) -> None:
        bg = parent["bg"]
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=8)
        tk.Label(row, text=label, bg=bg, fg=TEXT, font=("Segoe UI", 10),
                 width=11, anchor="w").pack(side="left")
        scale = tk.Scale(
            row, variable=var, from_=lo, to=hi, resolution=1,
            orient="horizontal", showvalue=False,
            bg=bg, fg=TEXT, troughcolor=BORDER,
            highlightthickness=0, bd=0, sliderrelief="flat",
            activebackground=BLUE, length=240, sliderlength=18, width=10,
        )
        scale.pack(side="left", fill="x", expand=True, padx=(2, 10))
        value_label = tk.Label(row, text=str(int(var.get())),
                               bg=bg, fg=TEXT, font=("Segoe UI Semibold", 10),
                               width=4, anchor="e")
        value_label.pack(side="left")

        def update(_v=None) -> None:
            value = int(float(scale.get()))
            value_label.configure(text=f"{value}")
            if command:
                command(value)

        scale.configure(command=update)

    def _on_speed_change(self, value: int) -> None:
        if self._speed_status_after is not None:
            try:
                self.root.after_cancel(self._speed_status_after)
            except Exception:
                pass
        if self._speed_send_after is not None:
            try:
                self.root.after_cancel(self._speed_send_after)
            except Exception:
                pass

        if self.zone.get() != "panel":
            self._speed_status_after = self.root.after(
                120,
                lambda: self._set_status("Box light speed packet is not captured yet"),
            )
            return

        update_backlight_state(speed=value)
        self._speed_send_after = self.root.after(
            100,
            lambda v=value: self._run(lambda: set_backlight_speed(v), f"Backlight speed set to {v}"),
        )

    def _hsb_slider(self, parent: tk.Widget, label: str, var: tk.IntVar, lo: int, hi: int) -> None:
        bg = parent["bg"]
        row = tk.Frame(parent, bg=bg, width=350, height=36)
        row.pack(anchor="w", pady=7)
        row.pack_propagate(False)
        tk.Label(row, text=label, bg=bg, fg=TEXT, font=("Segoe UI", 10),
                 width=11, anchor="w").pack(side="left")
        value_label = tk.Label(row, text=str(int(var.get())),
                               bg=bg, fg=TEXT, font=("Segoe UI Semibold", 10),
                               width=4, anchor="e")

        def update(value: int) -> None:
            value_label.configure(text=f"{value}")
            self._schedule_hsb_send()

        SpeedSlider(
            row,
            var=var,
            lo=lo,
            hi=hi,
            parent_bg=bg,
            width=225,
            height=30,
            command=update,
        ).pack(side="left", padx=(2, 10))
        value_label.pack(side="left")

    def _schedule_hsb_send(self) -> None:
        if self._hsb_send_after is not None:
            try:
                self.root.after_cancel(self._hsb_send_after)
            except Exception:
                pass
        self._hsb_send_after = self.root.after(80, self._send_hsb)

    def _send_hsb(self) -> None:
        self._hsb_send_after = None
        h = max(0, min(255, int(self.hsb_hue.get())))
        s = max(0, min(255, int(self.hsb_saturation.get())))
        v = max(0, min(BOX_VALUE_MAX, int(self.hsb_brightness.get())))
        update_boxlight_state(mode="hsv", hue=h, saturation=s, value=v)
        r, g, b = colorsys.hsv_to_rgb(h / 255.0, s / 255.0, v / BOX_VALUE_MAX)
        self._box_hex = "#{:02x}{:02x}{:02x}".format(int(r * 255), int(g * 255), int(b * 255))
        self._draw_keyboard()
        self._run(lambda: set_box_hsv(h, s, v), f"Box HSB ({h}, {s}, {v}) sent")

    # ---------- send actions ----------
    def _send_panel(self, name: str, color: str) -> None:
        self._selected_panel = name
        self._backlight_hex = color
        update_backlight_state(mode="static", color=name)
        self._draw_keyboard()
        self._render_controls()
        self._run(lambda: set_panel(name), f"Backlight set to {name.title()}")

    def _send_box(self, index: int, color: str) -> None:
        self._selected_box = index
        self._box_hex = color
        update_boxlight_state(mode="static_index", index=index)
        # picking a swatch interrupts any running dynamic effect
        self.stop_dynamic()
        self._active_dynamic = None
        self._draw_keyboard()
        self._render_controls()
        self._run(lambda: set_box(index), f"Box light set to color #{index + 1}")

    # ---------- coding automation ----------
    def _on_compile_toggle(self, on: bool) -> None:
        if on:
            self._start_compile_listener()
        else:
            self._stop_compile_listener()

    def _start_compile_listener(self) -> None:
        if self.compile_thread is not None and self.compile_thread.is_alive():
            self._set_compile_status("On")
            return
        self.compile_stop_event.clear()
        self._set_compile_status("Starting")
        self.compile_thread = threading.Thread(target=self._compile_listener_loop, daemon=True)
        self.compile_thread.start()

    def _stop_compile_listener(self) -> None:
        self.compile_stop_event.set()
        self._set_compile_status("Stopping")

    def _compile_listener_loop(self) -> None:
        sock: socket.socket | None = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.25)
            sock.bind(("0.0.0.0", 10203))
            self._set_compile_status("On")
            while not self.compile_stop_event.is_set():
                try:
                    data, addr = sock.recvfrom(4096)
                except socket.timeout:
                    continue
                message = data.decode("utf-8", errors="replace")
                status = parse_build_status(message)
                if status is None:
                    self._set_compile_status(f"Ignored {addr[0]}")
                    continue
                self._set_compile_status(f"{status} from {addr[0]}")
                try:
                    handle_build_status(status)
                except Exception as exc:
                    self._set_compile_status(f"Light error: {exc}")
        except OSError as exc:
            self._set_compile_status(f"UDP error: {exc}")
            self.root.after(0, self.compile_enabled.set, False)
        finally:
            if sock is not None:
                sock.close()
            if self.compile_stop_event.is_set():
                self._set_compile_status("Off")

    def _set_compile_status(self, message: str) -> None:
        self.root.after(0, self.compile_status.set, message)
        self._set_status(f"Build listener: {message}")

    def _on_binance_toggle(self, on: bool) -> None:
        if on:
            self._start_binance_monitor()
        else:
            self._stop_binance_monitor()

    def _start_binance_monitor(self) -> None:
        if self.binance_thread is not None and self.binance_thread.is_alive():
            self._set_binance_status("Monitor already running")
            return
        try:
            config = self._read_binance_config()
        except ValueError as exc:
            self.binance_enabled.set(False)
            self._set_binance_status(f"Config error: {exc}")
            if self.page.get() == "coding":
                self.root.after(0, self._render_page)
            return
        self.binance_stop_event.clear()
        self._set_binance_status("Starting")
        self.binance_thread = threading.Thread(target=self._binance_monitor_loop, args=(config,), daemon=True)
        self.binance_thread.start()

    def _stop_binance_monitor(self) -> None:
        self.binance_stop_event.set()
        self._set_binance_status("Stopping")

    def _run_binance_once(self) -> None:
        try:
            config = self._read_binance_config()
        except ValueError as exc:
            self._set_binance_status(f"Config error: {exc}")
            return

        def worker() -> None:
            try:
                client = self._make_binance_client(config)
                levels = self._fetch_binance_levels(client, config)
                apply_binance_levels(levels)
                self._show_binance_levels(levels)
                self._set_binance_status("Read once complete")
            except Exception as exc:
                self._set_binance_status(f"Error: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _binance_monitor_loop(self, config: dict[str, object]) -> None:
        try:
            client = self._make_binance_client(config)
            self._set_binance_status("On")
            while not self.binance_stop_event.is_set():
                levels = self._fetch_binance_levels(client, config)
                apply_binance_levels(levels)
                self._show_binance_levels(levels)
                deadline = time.monotonic() + float(config["interval"])
                while time.monotonic() < deadline:
                    if self.binance_stop_event.wait(0.1):
                        break
        except Exception as exc:
            self._set_binance_status(f"Error: {exc}")
            self.root.after(0, self.binance_enabled.set, False)
        finally:
            if self.binance_stop_event.is_set():
                self._set_binance_status("Off")
            try:
                apply_lighting_state()
            except Exception:
                pass

    def _read_binance_config(self) -> dict[str, object]:
        symbol = self.binance_symbol.get().strip().upper()
        if not symbol:
            raise ValueError("Symbol is empty")
        mode = self.binance_mode.get().strip().lower()
        if mode not in ("position", "trade"):
            raise ValueError("Mode must be position or trade")

        api_key = self.binance_api_key.get().strip() or os.environ.get("BINANCE_FUTURES_TESTNET_API_KEY", "")
        api_secret = self.binance_api_secret.get().strip() or os.environ.get("BINANCE_FUTURES_TESTNET_API_SECRET", "")
        if not api_key or not api_secret:
            raise ValueError("Testnet API key/secret is empty")

        try:
            max_pnl = Decimal(self.binance_max_pnl.get().strip())
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("Max PnL must be a number") from exc
        if max_pnl <= 0:
            raise ValueError("Max PnL must be greater than 0")

        try:
            interval = float(self.binance_interval.get().strip())
        except ValueError as exc:
            raise ValueError("Interval must be a number") from exc
        if interval < 0.5:
            raise ValueError("Interval must be at least 0.5 seconds")

        order_id: int | None = None
        if mode == "trade":
            try:
                order_id = int(self.binance_order_id.get().strip())
            except ValueError as exc:
                raise ValueError("Order ID must be an integer") from exc

        return {
            "api_key": api_key,
            "api_secret": api_secret,
            "symbol": symbol,
            "mode": mode,
            "order_id": order_id,
            "position_side": self.binance_position_side.get().strip().upper(),
            "leg_side": self.binance_leg_side.get().strip().upper(),
            "max_pnl": max_pnl,
            "interval": interval,
            "max_backlight": max(1, min(BACKLIGHT_BRIGHTNESS_DEFAULT, int(self.binance_max_backlight.get()))),
            "max_box_value": max(1, min(BOX_VALUE_MAX, int(self.binance_max_box_value.get()))),
        }

    def _make_binance_client(self, config: dict[str, object]) -> BinanceUsdMFuturesClient:
        return BinanceUsdMFuturesClient(
            api_key=str(config["api_key"]),
            api_secret=str(config["api_secret"]),
            base_url=TESTNET_BASE_URL,
        )

    def _fetch_binance_levels(self, client: BinanceUsdMFuturesClient, config: dict[str, object]):
        if config["mode"] == "trade":
            pnl = get_trade_pnl(
                client,
                str(config["symbol"]),
                int(config["order_id"]),
                str(config["leg_side"]),
            )
        else:
            pnl = get_position_pnl(client, str(config["symbol"]), str(config["position_side"]))
        return pnl_to_light_levels(
            pnl,
            max_pnl=config["max_pnl"],
            min_backlight=1,
            max_backlight=int(config["max_backlight"]),
            min_box_value=1,
            max_box_value=int(config["max_box_value"]),
        )

    def _show_binance_levels(self, levels) -> None:
        self.root.after(0, self.binance_pnl_text.set, f"{levels.pnl:+.6f} USDT")
        self.root.after(
            0,
            self.binance_light_text.set,
            f"{levels.color} | backlight {levels.backlight_brightness} | box {levels.box_value}",
        )
        self._set_status(f"Binance PnL {levels.pnl:+.6f} USDT")

    def _set_binance_status(self, message: str) -> None:
        self.root.after(0, self.binance_status.set, message)
        self._set_status(f"Binance: {message}")

    def shutdown(self) -> None:
        self.stop_dynamic()
        self.compile_stop_event.set()
        self.binance_stop_event.set()

    def _set_status(self, message: str) -> None:
        self.root.after(0, self.status.set, message)

    def _run(self, func, ok_message: str) -> None:
        def worker() -> None:
            try:
                func()
                self._set_status(ok_message)
            except Exception as exc:
                self._set_status(f"Error: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def stop_dynamic(self) -> None:
        self.stop_event.set()

    def start_dynamic(self, effect: str) -> None:
        self.stop_dynamic()
        key = effect.lower()
        if self.zone.get() == "panel":
            if key in BACKLIGHT_DYNAMIC:
                state_color = load_state()["backlight"].get("color", "white")
                color = self._selected_panel or state_color or "white"
                update_backlight_state(mode="dynamic", color=color, effect=key, speed=int(self.speed.get()))
                self._run(lambda: set_backlight_dynamic(key), f"Backlight {effect} native effect running")
            else:
                self._set_status(f"Error: unsupported Backlight effect {effect}")
            return
        if self.zone.get() == "box":
            if key in BOX_DYNAMIC:
                update_boxlight_state(mode="dynamic", effect=key)
                self._run(lambda: set_box_dynamic(key), f"Box light {effect} effect running")
                return
        self._set_status(f"Error: unsupported Box light effect {effect}")


def main() -> None:
    root = tk.Tk()
    app = LightingGui(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app.shutdown(), root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main()
