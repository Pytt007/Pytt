#!/usr/bin/env python3
"""
Pytt Floating Logo & Companion Controller (companion.py)
Native Win32 32-bit per-pixel-alpha floating Pytt logo (UpdateLayeredWindow):
  - Always floats cleanly above all Windows apps with zero border/titlebar/taskbar clutter
  - Shares the exact Pytt half-cyber head logo (viewer/pytt-logo.png / viewer/pytt.ico)
  - Left-click opens or focuses Pytt (standalone desktop app window)
  - Drag-and-drop repositions the floating logo anywhere on screen (position persisted)
  - Right-click opens a native context menu (Open Pytt, Mini-bar Ctrl+Space, Reset pos, Quit)
  - Global hotkey Ctrl + Space toggles the compact Pytt Companion mini-bar on demand
  - Localhost control API on 127.0.0.1:4701 for server.py & /companion/vision
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from PIL import Image, ImageFilter

import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
VIEWER_DIR = pytt_paths.VIEWER_DIR
LOGO_PNG_PATH = VIEWER_DIR / "pytt-logo.png"
LOGO_ICO_PATH = VIEWER_DIR / "pytt.ico"
PROFILE_DIR = pytt_paths.CACHE_DIR / "companion-profile"
APP_PROFILE_DIR = pytt_paths.CACHE_DIR / "pytt-app-profile"
POS_FILE = pytt_paths.CACHE_DIR / "companion-pos.json"

SERVER_URL = "http://127.0.0.1:4700"
COMPANION_CTRL_HOST = "127.0.0.1"
COMPANION_CTRL_PORT = 4701

ORB_WIN_SIZE = 96
ORB_NORMAL_PX = 74
ORB_HOVER_PX = 82
ORB_PRESS_PX = 68
DRAG_THRESHOLD_PX = 6

COMPANION_WIDTH = 700
COMPANION_HEIGHT = 236

# Win32 constants
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
HOTKEY_ID = 101

SW_HIDE = 0
SW_SHOW = 5
SW_SHOWNOACTIVATE = 4
SW_RESTORE = 9

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

SM_CXSCREEN = 0
SM_CYSCREEN = 1
SPI_GETWORKAREA = 0x0030

WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

WM_DESTROY = 0x0002
WM_SETCURSOR = 0x0020
WM_TIMER = 0x0113
WM_COMMAND = 0x0111
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_MOUSELEAVE = 0x02A3
WM_HOTKEY = 0x0312
WM_APP = 0x8000
WM_APP_SYNC_ORB = WM_APP + 11
WM_APP_QUIT = WM_APP + 12

TME_LEAVE = 0x00000002
IDC_HAND = 32649

AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
ULW_ALPHA = 0x00000002
DIB_RGB_COLORS = 0

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080

MENU_OPEN_PYTT = 1001
MENU_TOGGLE_BAR = 1002
MENU_RESET_POS = 1003
MENU_QUIT = 1004
TOPMOST_TIMER_ID = 2001

if sys.platform == "win32":
    LRESULT = ctypes.c_ssize_t
    WPARAM = ctypes.c_size_t
    LPARAM = ctypes.c_ssize_t
    HCURSOR = wintypes.HANDLE
    HICON = wintypes.HANDLE
    HBRUSH = wintypes.HANDLE
    HMENU = wintypes.HANDLE
    HBITMAP = wintypes.HANDLE
    HDC = wintypes.HANDLE

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32

    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, LPARAM)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", HICON),
            ("hCursor", HCURSOR),
            ("hbrBackground", HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", HICON),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [
            ("bmiHeader", BITMAPINFOHEADER),
            ("bmiColors", wintypes.DWORD * 3),
        ]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [
            ("BlendOp", ctypes.c_ubyte),
            ("BlendFlags", ctypes.c_ubyte),
            ("SourceConstantAlpha", ctypes.c_ubyte),
            ("AlphaFormat", ctypes.c_ubyte),
        ]

    class TRACKMOUSEEVENT(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("hwndTrack", wintypes.HWND),
            ("dwHoverTime", wintypes.DWORD),
        ]

    # Explicit 64-bit safe argtypes / restypes
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND, HDC, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
        HDC, ctypes.POINTER(wintypes.POINT), wintypes.COLORREF,
        ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD,
    ]
    user32.UpdateLayeredWindow.restype = wintypes.BOOL
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SetCapture.argtypes = [wintypes.HWND]
    user32.SetCapture.restype = wintypes.HWND
    user32.ReleaseCapture.argtypes = []
    user32.ReleaseCapture.restype = wintypes.BOOL
    user32.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
    user32.TrackMouseEvent.restype = wintypes.BOOL
    user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.LoadCursorW.restype = HCURSOR
    user32.SetCursor.argtypes = [HCURSOR]
    user32.SetCursor.restype = HCURSOR
    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = HMENU
    user32.AppendMenuW.argtypes = [HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.TrackPopupMenu.argtypes = [
        HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, ctypes.c_void_p
    ]
    user32.TrackPopupMenu.restype = ctypes.c_int
    user32.DestroyMenu.argtypes = [HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
    user32.SetTimer.restype = ctypes.c_size_t
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None
    user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
    user32.SystemParametersInfoW.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = ctypes.c_int

    gdi32.CreateCompatibleDC.argtypes = [HDC]
    gdi32.CreateCompatibleDC.restype = HDC
    gdi32.DeleteDC.argtypes = [HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.CreateDIBSection.argtypes = [
        HDC, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]
    gdi32.CreateDIBSection.restype = HBITMAP
    gdi32.SelectObject.argtypes = [HDC, wintypes.HANDLE]
    gdi32.SelectObject.restype = wintypes.HANDLE
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi32.DeleteObject.restype = wintypes.BOOL


def _find_browser_exe() -> str | None:
    candidates = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def _get_work_area() -> tuple[int, int, int, int]:
    if sys.platform == "win32":
        rc = wintypes.RECT()
        if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rc), 0):
            return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
        sw = int(user32.GetSystemMetrics(SM_CXSCREEN)) or 1920
        sh = int(user32.GetSystemMetrics(SM_CYSCREEN)) or 1080
        return 0, 0, sw, sh
    return 0, 0, 1920, 1080


def _build_premultiplied_bgra(logo_rgba: Image.Image, target_px: int, extra_glow: bool = False) -> bytes:
    """Center the Pytt logo on an ORB_WIN_SIZE x ORB_WIN_SIZE canvas and return premultiplied BGRA bytes."""
    canvas = Image.new("RGBA", (ORB_WIN_SIZE, ORB_WIN_SIZE), (0, 0, 0, 0))
    scaled = logo_rgba.resize((target_px, target_px), Image.Resampling.LANCZOS)
    off = (ORB_WIN_SIZE - target_px) // 2

    if extra_glow:
        aura = Image.new("RGBA", (ORB_WIN_SIZE, ORB_WIN_SIZE), (0, 0, 0, 0))
        glow_mask = scaled.split()[3]
        # Dual gold (left) + electric cyan (right) hover aura matching Pytt's half-cyber head
        dual = Image.new("RGBA", (target_px, target_px), (0, 0, 0, 0))
        half_w = target_px // 2
        dual.paste((255, 184, 78, 175), (0, 0, half_w, target_px))
        dual.paste((64, 214, 255, 185), (half_w, 0, target_px, target_px))
        dual.putalpha(glow_mask.point(lambda a: int(a * 0.56)))
        aura.paste(dual, (off, off), dual)
        aura = aura.filter(ImageFilter.GaussianBlur(radius=6))
        canvas = Image.alpha_composite(canvas, aura)

    canvas.alpha_composite(scaled, (off, off))

    # Premultiply RGB by Alpha for Win32 UpdateLayeredWindow (AC_SRC_ALPHA)
    raw_rgba = canvas.tobytes("raw", "RGBA")
    out = bytearray(len(raw_rgba))
    for i in range(0, len(raw_rgba), 4):
        rv = raw_rgba[i]
        gv = raw_rgba[i + 1]
        bv = raw_rgba[i + 2]
        av = raw_rgba[i + 3]
        if av == 255:
            out[i] = bv
            out[i + 1] = gv
            out[i + 2] = rv
            out[i + 3] = 255
        elif av > 0:
            out[i] = (bv * av) // 255
            out[i + 1] = (gv * av) // 255
            out[i + 2] = (rv * av) // 255
            out[i + 3] = av
    return bytes(out)


def _load_pytt_logo() -> Image.Image:
    for path in (LOGO_PNG_PATH, LOGO_ICO_PATH):
        if path.exists():
            return Image.open(path).convert("RGBA")
    # Minimal procedural fallback if asset missing
    from PIL import ImageDraw
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([16, 16, 240, 240], fill=(10, 22, 44, 255), outline=(86, 194, 255, 255), width=14)
    d.ellipse([76, 76, 180, 180], fill=(110, 247, 200, 255))
    return im


class CompanionManager:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.bar_hwnd: int | None = None
        self.bar_visible: bool = False
        self.bar_proc: subprocess.Popen[Any] | None = None
        self.orb_hwnd: int | None = None
        self.orb_visible: bool = True
        self.orb_x: int = 0
        self.orb_y: int = 0
        self._vision_saved_bar: bool = False
        self._vision_saved_orb: bool = True

        self._frames: dict[str, bytes] = {}
        self._state: str = "normal"
        self._hovering: bool = False
        self._mouse_down: bool = False
        self._dragging: bool = False
        self._drag_start_cursor: tuple[int, int] = (0, 0)
        self._drag_start_win: tuple[int, int] = (0, 0)
        self._wndproc_ref: Any = None
        self._hand_cursor: Any = None

    def _default_orb_pos(self) -> tuple[int, int]:
        l, t, r, b = _get_work_area()
        return max(l + 12, r - ORB_WIN_SIZE - 22), max(t + 12, b - ORB_WIN_SIZE - 22)

    def _clamp_orb_pos(self, x: int, y: int) -> tuple[int, int]:
        l, t, r, b = _get_work_area()
        cx = max(l - 12, min(x, r - ORB_WIN_SIZE + 12))
        cy = max(t - 12, min(y, b - ORB_WIN_SIZE + 12))
        return int(cx), int(cy)

    def _load_orb_pos(self) -> tuple[int, int]:
        try:
            if POS_FILE.exists():
                d = json.loads(POS_FILE.read_text(encoding="utf-8"))
                return self._clamp_orb_pos(int(d["x"]), int(d["y"]))
        except Exception:
            pass
        return self._default_orb_pos()

    def _save_orb_pos(self, x: int, y: int) -> None:
        try:
            POS_FILE.parent.mkdir(parents=True, exist_ok=True)
            POS_FILE.write_text(json.dumps({"x": int(x), "y": int(y)}), encoding="utf-8")
        except Exception:
            pass

    def _prepare_logo_frames(self) -> None:
        logo = _load_pytt_logo()
        self._frames = {
            "normal": _build_premultiplied_bgra(logo, ORB_NORMAL_PX, extra_glow=False),
            "hover": _build_premultiplied_bgra(logo, ORB_HOVER_PX, extra_glow=True),
            "pressed": _build_premultiplied_bgra(logo, ORB_PRESS_PX, extra_glow=False),
        }

    def _render_orb_frame(self, state: str | None = None) -> None:
        if sys.platform != "win32" or not self.orb_hwnd:
            return
        if state is not None:
            self._state = state
        bgra = self._frames.get(self._state) or self._frames.get("normal")
        if not bgra:
            return

        screen_dc = user32.GetDC(None)
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = ORB_WIN_SIZE
        bmi.bmiHeader.biHeight = -ORB_WIN_SIZE  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB

        bits_ptr = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(
            mem_dc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits_ptr), None, 0
        )
        if not hbmp or not bits_ptr.value:
            gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(None, screen_dc)
            return

        ctypes.memmove(bits_ptr.value, bgra, len(bgra))
        old_bmp = gdi32.SelectObject(mem_dc, hbmp)

        pt_dst = wintypes.POINT(self.orb_x, self.orb_y)
        sz = wintypes.SIZE(ORB_WIN_SIZE, ORB_WIN_SIZE)
        pt_src = wintypes.POINT(0, 0)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)

        user32.UpdateLayeredWindow(
            self.orb_hwnd,
            screen_dc,
            ctypes.byref(pt_dst),
            ctypes.byref(sz),
            mem_dc,
            ctypes.byref(pt_src),
            0,
            ctypes.byref(blend),
            ULW_ALPHA,
        )

        gdi32.SelectObject(mem_dc, old_bmp)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)

    def create_floating_orb(self) -> bool:
        if sys.platform != "win32":
            return False
        self._prepare_logo_frames()
        self.orb_x, self.orb_y = self._load_orb_pos()

        hinst = kernel32.GetModuleHandleW(None)
        self._hand_cursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_HAND))
        class_name = "PyttFloatingLogoOrbClass"
        self._wndproc_ref = WNDPROC(self._orb_wnd_proc)

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = 0
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.hCursor = self._hand_cursor
        wc.lpszClassName = class_name
        user32.RegisterClassExW(ctypes.byref(wc))

        ex_style = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        hwnd = user32.CreateWindowExW(
            ex_style,
            class_name,
            "Pytt Logo Flottant",
            WS_POPUP,
            self.orb_x,
            self.orb_y,
            ORB_WIN_SIZE,
            ORB_WIN_SIZE,
            None,
            None,
            hinst,
            None,
        )
        if not hwnd:
            return False

        self.orb_hwnd = hwnd
        self.orb_visible = True
        self._render_orb_frame("normal")
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST,
            self.orb_x,
            self.orb_y,
            ORB_WIN_SIZE,
            ORB_WIN_SIZE,
            SWP_NOACTIVATE | SWP_SHOWWINDOW,
        )
        # Keep always-on-top even after taskbar interactions
        user32.SetTimer(hwnd, TOPMOST_TIMER_ID, 5000, None)
        return True

    def _orb_wnd_proc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_SETCURSOR:
            if self._hand_cursor:
                user32.SetCursor(self._hand_cursor)
            return 1

        if msg == WM_MOUSEMOVE:
            if not self._hovering:
                self._hovering = True
                tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)
                user32.TrackMouseEvent(ctypes.byref(tme))
                if not self._mouse_down:
                    self._render_orb_frame("hover")

            if self._mouse_down:
                pt = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                dx = pt.x - self._drag_start_cursor[0]
                dy = pt.y - self._drag_start_cursor[1]
                if not self._dragging and (abs(dx) >= DRAG_THRESHOLD_PX or abs(dy) >= DRAG_THRESHOLD_PX):
                    self._dragging = True
                    self._render_orb_frame("hover")
                if self._dragging:
                    nx, ny = self._clamp_orb_pos(self._drag_start_win[0] + dx, self._drag_start_win[1] + dy)
                    self.orb_x, self.orb_y = nx, ny
                    user32.SetWindowPos(
                        hwnd, HWND_TOPMOST, nx, ny, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE
                    )
            return 0

        if msg == WM_MOUSELEAVE:
            self._hovering = False
            if not self._mouse_down:
                self._render_orb_frame("normal")
            return 0

        if msg == WM_LBUTTONDOWN:
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            self._mouse_down = True
            self._dragging = False
            self._drag_start_cursor = (pt.x, pt.y)
            self._drag_start_win = (self.orb_x, self.orb_y)
            user32.SetCapture(hwnd)
            self._render_orb_frame("pressed")
            return 0

        if msg == WM_LBUTTONUP:
            was_down = self._mouse_down
            was_dragging = self._dragging
            self._mouse_down = False
            self._dragging = False
            user32.ReleaseCapture()
            self._render_orb_frame("hover" if self._hovering else "normal")
            if was_down:
                if was_dragging:
                    self._save_orb_pos(self.orb_x, self.orb_y)
                else:
                    # Clean click on the floating Pytt logo -> Open / focus Pytt!
                    threading.Thread(target=self.open_pytt, daemon=True).start()
            return 0

        if msg == WM_RBUTTONUP:
            self._show_context_menu(hwnd)
            return 0

        if msg == WM_TIMER and wparam == TOPMOST_TIMER_ID:
            if self.orb_visible and user32.IsWindowVisible(hwnd):
                user32.SetWindowPos(
                    hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
                )
            return 0

        if msg == WM_APP_SYNC_ORB:
            if wparam == 1:
                self.orb_visible = True
                user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                user32.SetWindowPos(
                    hwnd, HWND_TOPMOST, self.orb_x, self.orb_y, 0, 0,
                    SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
                )
                self._render_orb_frame("normal")
            elif wparam == 0:
                self.orb_visible = False
                user32.ShowWindow(hwnd, SW_HIDE)
            elif wparam == 2:
                self.orb_x, self.orb_y = self._default_orb_pos()
                self._save_orb_pos(self.orb_x, self.orb_y)
                user32.SetWindowPos(
                    hwnd, HWND_TOPMOST, self.orb_x, self.orb_y, 0, 0,
                    SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
                )
            return 0

        if msg == WM_APP_QUIT:
            user32.PostQuitMessage(0)
            return 0

        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0

        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _show_context_menu(self, hwnd: int) -> None:
        menu = user32.CreatePopupMenu()
        if not menu:
            return
        user32.AppendMenuW(menu, MF_STRING, MENU_OPEN_PYTT, "Ouvrir Pytt")
        user32.AppendMenuW(menu, MF_STRING, MENU_TOGGLE_BAR, "Mini-barre rapide (Ctrl + Espace)")
        user32.AppendMenuW(menu, MF_STRING, MENU_RESET_POS, "Replacer le logo dans le coin")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, MENU_QUIT, "Quitter Pytt Companion")

        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)
        cmd = user32.TrackPopupMenu(
            menu,
            TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
            pt.x,
            pt.y,
            0,
            hwnd,
            None,
        )
        user32.DestroyMenu(menu)

        if cmd == MENU_OPEN_PYTT:
            threading.Thread(target=self.open_pytt, daemon=True).start()
        elif cmd == MENU_TOGGLE_BAR:
            threading.Thread(target=self.toggle_bar, daemon=True).start()
        elif cmd == MENU_RESET_POS:
            self.reset_orb_pos()
        elif cmd == MENU_QUIT:
            self.hide_bar()
            user32.PostQuitMessage(0)

    def _find_window_by_title(self, include_substr: str, exclude_substrs: tuple[str, ...] = ()) -> int | None:
        if sys.platform != "win32":
            return None
        found: list[int] = []

        def callback(hwnd: int, _lparam: int) -> bool:
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value
                if include_substr in title and not any(ex in title for ex in exclude_substrs):
                    found.append(hwnd)
                    return False
            return True

        user32.EnumWindows(EnumWindowsProc(callback), 0)
        return found[0] if found else None

    def _force_foreground(self, hwnd: int) -> None:
        if sys.platform != "win32":
            return
        try:
            fg = user32.GetForegroundWindow()
            cur_tid = kernel32.GetCurrentThreadId()
            fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
            if fg_tid and fg_tid != cur_tid:
                user32.AttachThreadInput(fg_tid, cur_tid, True)
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            else:
                user32.ShowWindow(hwnd, SW_SHOW)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            if fg_tid and fg_tid != cur_tid:
                user32.AttachThreadInput(fg_tid, cur_tid, False)
        except Exception:
            try:
                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.SetForegroundWindow(hwnd)
            except Exception:
                pass

    def _ensure_server_running(self) -> None:
        try:
            with urllib.request.urlopen(f"{SERVER_URL}/health", timeout=1.2) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        # Start server.py quietly if stopped
        env = os.environ.copy()
        env.setdefault("OLLAMA_MODELS", str(ROOT_DIR / "models" / "ollama"))
        env.setdefault("HF_HOME", str(ROOT_DIR / "models" / "hf"))
        env.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        env.setdefault("CUDA_VISIBLE_DEVICES", "-1")
        env.setdefault("OLLAMA_VULKAN", "0")
        env.setdefault("OLLAMA_INTEL_GPU", "0")
        try:
            frozen_app = pytt_paths.EXE_DIR / "Pytt.exe"
            if pytt_paths.IS_FROZEN and frozen_app.exists():
                cmd = [str(frozen_app), "--server-only"]
                cwd = str(pytt_paths.EXE_DIR)
            else:
                py_exe = sys.executable
                pyw = Path(py_exe).with_name("pythonw.exe")
                exe = str(pyw) if pyw.exists() else py_exe
                cmd = [exe, str(ROOT_DIR / "server.py")]
                cwd = str(ROOT_DIR)
            subprocess.Popen(
                cmd,
                cwd=cwd,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )
            for _ in range(30):
                time.sleep(0.5)
                try:
                    with urllib.request.urlopen(f"{SERVER_URL}/health", timeout=1.0) as r:
                        if r.status == 200:
                            break
                except Exception:
                    pass
        except Exception:
            pass

    def open_pytt(self) -> dict[str, Any]:
        """Focus the open Pytt desktop window or launch Pytt in standalone app mode."""
        self._ensure_server_running()

        # 1. If a standalone Pytt HUD window is already open, restore & focus it!
        existing = self._find_window_by_title(
            "Pytt — HUD",
            exclude_substrs=("Pytt Companion", "Antigravity", "Visual Studio Code"),
        )
        if existing:
            self._force_foreground(existing)
            return {"ok": True, "action": "focused"}

        # 2. Otherwise launch Pytt standalone desktop window
        browser = _find_browser_exe()
        if browser:
            APP_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            args = [
                browser,
                f"--app={SERVER_URL}",
                f"--user-data-dir={APP_PROFILE_DIR}",
                "--window-size=1360,860",
                "--autoplay-policy=no-user-gesture-required",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
            ]
            subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ok": True, "action": "launched"}

        if sys.platform == "win32":
            os.startfile(SERVER_URL)
        return {"ok": True, "action": "opened_default_browser"}

    # --- Compact Companion mini-bar (Ctrl + Space on demand) ---
    def _ensure_bar_hwnd(self) -> int | None:
        if sys.platform != "win32":
            return None
        if self.bar_hwnd and user32.IsWindow(self.bar_hwnd):
            return self.bar_hwnd
        self.bar_hwnd = self._find_window_by_title("Pytt Companion")
        return self.bar_hwnd

    def _pin_bar(self, hwnd: int, move_to_default: bool = False) -> None:
        if sys.platform != "win32":
            return
        if move_to_default:
            l, t, r, b = _get_work_area()
            sw = r - l
            sh = b - t
            x = l + max(20, (sw - COMPANION_WIDTH) // 2)
            y = t + max(40, int(sh * 0.14))
            user32.SetWindowPos(
                hwnd, HWND_TOPMOST, x, y, COMPANION_WIDTH, COMPANION_HEIGHT, SWP_SHOWWINDOW
            )
        else:
            user32.SetWindowPos(
                hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
            )

    def _launch_bar_window(self, show_immediately: bool = True) -> bool:
        with self.lock:
            existing = self._ensure_bar_hwnd()
            if existing:
                if show_immediately:
                    self._show_bar_locked(existing)
                return True

            browser = _find_browser_exe()
            if not browser:
                return False

            PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            args = [
                browser,
                f"--app={SERVER_URL}/companion.html",
                f"--user-data-dir={PROFILE_DIR}",
                f"--window-size={COMPANION_WIDTH},{COMPANION_HEIGHT}",
                "--autoplay-policy=no-user-gesture-required",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
            ]
            self.bar_proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            hwnd = None
            for _ in range(80):
                time.sleep(0.1)
                hwnd = self._find_window_by_title("Pytt Companion")
                if hwnd:
                    break
            if not hwnd:
                return False

            self.bar_hwnd = hwnd
            self._pin_bar(hwnd, move_to_default=True)
            if show_immediately:
                self._force_foreground(hwnd)
                self.bar_visible = True
            else:
                user32.ShowWindow(hwnd, SW_HIDE)
                self.bar_visible = False
            return True

    def _show_bar_locked(self, hwnd: int) -> None:
        user32.ShowWindow(hwnd, SW_SHOW)
        self._pin_bar(hwnd, move_to_default=False)
        self._force_foreground(hwnd)
        self.bar_visible = True

    def show_bar(self) -> dict[str, Any]:
        with self.lock:
            hwnd = self._ensure_bar_hwnd()
        if not hwnd:
            ok = self._launch_bar_window(show_immediately=True)
            return {"ok": ok, "visible": ok}
        with self.lock:
            self._show_bar_locked(hwnd)
        return {"ok": True, "visible": True}

    def hide_bar(self) -> dict[str, Any]:
        with self.lock:
            hwnd = self._ensure_bar_hwnd()
            if hwnd and sys.platform == "win32":
                user32.ShowWindow(hwnd, SW_HIDE)
            self.bar_visible = False
        return {"ok": True, "visible": False}

    def toggle_bar(self) -> dict[str, Any]:
        with self.lock:
            hwnd = self._ensure_bar_hwnd()
            is_vis = bool(hwnd and user32.IsWindowVisible(hwnd)) if sys.platform == "win32" else self.bar_visible
        if not hwnd:
            return self.show_bar()
        if is_vis:
            return self.hide_bar()
        return self.show_bar()

    def show_orb(self) -> dict[str, Any]:
        if sys.platform == "win32" and self.orb_hwnd:
            user32.PostMessageW(self.orb_hwnd, WM_APP_SYNC_ORB, 1, 0)
        self.orb_visible = True
        return {"ok": True, "orb_visible": True}

    def hide_orb(self) -> dict[str, Any]:
        if sys.platform == "win32" and self.orb_hwnd:
            user32.PostMessageW(self.orb_hwnd, WM_APP_SYNC_ORB, 0, 0)
        self.orb_visible = False
        return {"ok": True, "orb_visible": False}

    def reset_orb_pos(self) -> dict[str, Any]:
        if sys.platform == "win32" and self.orb_hwnd:
            user32.PostMessageW(self.orb_hwnd, WM_APP_SYNC_ORB, 2, 0)
        return {"ok": True}

    def hide_all_for_vision(self) -> dict[str, Any]:
        with self.lock:
            hwnd = self._ensure_bar_hwnd()
            self._vision_saved_bar = bool(hwnd and user32.IsWindowVisible(hwnd)) if sys.platform == "win32" else self.bar_visible
            self._vision_saved_orb = self.orb_visible
        if self._vision_saved_bar:
            self.hide_bar()
        if self._vision_saved_orb:
            self.hide_orb()
        return {"ok": True}

    def restore_all_after_vision(self) -> dict[str, Any]:
        if self._vision_saved_orb:
            self.show_orb()
        if self._vision_saved_bar:
            self.show_bar()
        return {"ok": True}

    def request_quit(self) -> dict[str, Any]:
        self.hide_bar()
        if sys.platform == "win32" and self.orb_hwnd:
            user32.PostMessageW(self.orb_hwnd, WM_APP_QUIT, 0, 0)
        return {"ok": True}

    def status(self) -> dict[str, Any]:
        with self.lock:
            bar_hwnd = self._ensure_bar_hwnd()
            bar_vis = bool(bar_hwnd and user32.IsWindowVisible(bar_hwnd)) if sys.platform == "win32" else self.bar_visible
            orb_vis = bool(self.orb_hwnd and user32.IsWindowVisible(self.orb_hwnd)) if sys.platform == "win32" else self.orb_visible
            return {
                "running": True,
                "floating_orb": bool(self.orb_hwnd),
                "orb_visible": orb_vis,
                "orb_pos": [self.orb_x, self.orb_y],
                "hwnd": bool(bar_hwnd),
                "visible": bar_vis,
                "hotkey": "Ctrl+Space",
            }


MANAGER = CompanionManager()


class ControlHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send(self, code: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/status":
            self._send(200, MANAGER.status())
            return
        self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path == "/open-pytt":
            self._send(200, MANAGER.open_pytt())
        elif self.path == "/hide":
            self._send(200, MANAGER.hide_bar())
        elif self.path == "/show":
            self._send(200, MANAGER.show_bar())
        elif self.path == "/toggle":
            self._send(200, MANAGER.toggle_bar())
        elif self.path == "/orb/show":
            self._send(200, MANAGER.show_orb())
        elif self.path == "/orb/hide":
            self._send(200, MANAGER.hide_orb())
        elif self.path == "/orb/reset":
            self._send(200, MANAGER.reset_orb_pos())
        elif self.path == "/hide-all":
            self._send(200, MANAGER.hide_all_for_vision())
        elif self.path == "/restore-all":
            self._send(200, MANAGER.restore_all_after_vision())
        elif self.path == "/quit":
            self._send(200, MANAGER.request_quit())
        else:
            self._send(404, {"error": "not_found"})


def _already_running() -> bool:
    try:
        with urllib.request.urlopen(f"http://{COMPANION_CTRL_HOST}:{COMPANION_CTRL_PORT}/status", timeout=1.0) as r:
            return r.status == 200
    except Exception:
        return False


def main() -> int:
    pytt_paths.ensure_user_dirs()
    if sys.stdout is None or sys.stderr is None:
        try:
            log_fh = open(pytt_paths.CACHE_DIR / "pytt-companion.log", "a", encoding="utf-8", errors="replace")
            if sys.stdout is None:
                sys.stdout = log_fh
            if sys.stderr is None:
                sys.stderr = log_fh
        except Exception:
            devnull = open(os.devnull, "w", encoding="utf-8")
            if sys.stdout is None:
                sys.stdout = devnull
            if sys.stderr is None:
                sys.stderr = devnull
    # Single-instance guard: if already running, make sure the floating logo is visible
    if _already_running():
        try:
            req = urllib.request.Request(
                f"http://{COMPANION_CTRL_HOST}:{COMPANION_CTRL_PORT}/orb/show",
                data=b"{}",
                method="POST",
            )
            urllib.request.urlopen(req, timeout=2.0).read()
        except Exception:
            pass
        return 0

    ctrl_server = HTTPServer((COMPANION_CTRL_HOST, COMPANION_CTRL_PORT), ControlHandler)
    threading.Thread(target=ctrl_server.serve_forever, daemon=True, name="pytt-companion-ctrl").start()

    if sys.platform != "win32":
        print("Pytt Companion running (non-Windows mode).", flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0

    # Create the native always-on-top floating Pytt logo immediately
    orb_ok = MANAGER.create_floating_orb()

    # Register global Windows hotkey: Ctrl + Space (toggles compact Companion mini-bar)
    reg_ok = bool(user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_NOREPEAT, VK_SPACE))
    print(
        f"Pytt Floating Logo ready (orb={orb_ok}, pos=({MANAGER.orb_x},{MANAGER.orb_y}), Ctrl+Space={reg_ok})",
        flush=True,
    )

    msg = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                threading.Thread(target=MANAGER.toggle_bar, daemon=True).start()
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    except KeyboardInterrupt:
        pass
    finally:
        if reg_ok:
            user32.UnregisterHotKey(None, HOTKEY_ID)
        ctrl_server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
