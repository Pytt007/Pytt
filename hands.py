#!/usr/bin/env python3
"""
Pytt Windows Hands Module (hands.py)
Python 3 stdlib ctypes (Win32 SendInput) + Pillow (screen capture).
Provides real keyboard typing (full French Unicode support), shortcuts,
media/volume keys, scrolling, mouse control, and desktop screenshots.
NEVER clicks irreversible buttons (Send/Pay/Delete/Confirm) autonomously.
"""

from __future__ import annotations

import ctypes
import datetime
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

import paths as pytt_paths

ROOT_DIR = pytt_paths.APP_DATA_DIR
SCREENSHOTS_DIR = pytt_paths.WORKSPACE_DIR / "screenshots"

NEVER_CLICK_LIST = [
    "send", "post", "publish", "pay", "buy", "order", "delete", "confirm",
    "envoyer", "publier", "payer", "acheter", "commander", "supprimer", "confirmer",
]

# Win32 SendInput structures
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000

VK_MAP: dict[str, int] = {
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "meta": 0x5B,
    "enter": 0x0D,
    "return": 0x0D,
    "entree": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "echap": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "espace": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "f4": 0x73,
    "f5": 0x74,
    "f11": 0x7A,
    "volume_mute": 0xAD,
    "volume_down": 0xAE,
    "volume_up": 0xAF,
    "media_next": 0xB0,
    "media_prev": 0xB1,
    "media_stop": 0xB2,
    "media_play_pause": 0xB3,
}
for _ch in "abcdefghijklmnopqrstuvwxyz":
    VK_MAP[_ch] = ord(_ch.upper())
for _d in "0123456789":
    VK_MAP[_d] = ord(_d)

if sys.platform == "win32":
    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]

    _user32 = ctypes.windll.user32


def _send_inputs(inputs: list[Any]) -> int:
    if sys.platform != "win32" or not inputs:
        return 0
    arr = (INPUT * len(inputs))(*inputs)
    return int(_user32.SendInput(len(inputs), ctypes.byref(arr), ctypes.sizeof(INPUT)))


def _kb_input(vk: int = 0, scan: int = 0, flags: int = 0) -> Any:
    return INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0))


def press_vk(vk_code: int, repeat: int = 1) -> dict[str, Any]:
    """Press and release a Windows virtual key code (e.g., volume/media keys)."""
    if sys.platform != "win32":
        return {"ok": False, "error": "windows_only"}
    for _ in range(max(1, int(repeat))):
        _send_inputs([_kb_input(vk=vk_code, flags=0), _kb_input(vk=vk_code, flags=KEYEVENTF_KEYUP)])
        if repeat > 1:
            time.sleep(0.03)
    return {"ok": True, "vk": vk_code, "repeat": repeat}


def press_hotkey(keys: list[str]) -> dict[str, Any]:
    """Press a key combination like ['ctrl', 'c'], ['alt', 'tab'], ['win', 'd']."""
    if sys.platform != "win32":
        return {"ok": False, "error": "windows_only", "reply": "Raccourcis clavier disponibles sur Windows uniquement."}
    vks = []
    for k in keys:
        code = VK_MAP.get(k.strip().lower())
        if code is None:
            return {"ok": False, "error": f"unknown_key:{k}", "reply": f"Touche inconnue « {k} », monsieur."}
        vks.append(code)
    down = [_kb_input(vk=c, flags=0) for c in vks]
    up = [_kb_input(vk=c, flags=KEYEVENTF_KEYUP) for c in reversed(vks)]
    _send_inputs(down + up)
    combo = "+".join(k.upper() for k in keys)
    return {"ok": True, "hotkey": combo, "reply": f"Raccourci {combo} envoyé, monsieur."}


def type_text(text: str) -> dict[str, Any]:
    """Type Unicode text (including French accents) into the active Windows window."""
    if sys.platform != "win32":
        return {"ok": False, "error": "windows_only", "reply": "Saisie clavier disponible sur Windows uniquement."}
    s = str(text or "")
    if not s:
        return {"ok": False, "error": "empty_text", "reply": "Aucun texte à saisir, monsieur."}
    events = []
    for ch in s:
        if ch == "\n":
            events.append(_kb_input(vk=0x0D, flags=0))
            events.append(_kb_input(vk=0x0D, flags=KEYEVENTF_KEYUP))
        else:
            code = ord(ch)
            events.append(_kb_input(vk=0, scan=code, flags=KEYEVENTF_UNICODE))
            events.append(_kb_input(vk=0, scan=code, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    _send_inputs(events)
    return {"ok": True, "chars": len(s), "reply": f"Texte saisi dans la fenêtre active ({len(s)} caractères), monsieur."}


def scroll_screen(direction: str = "down", steps: int = 5) -> dict[str, Any]:
    """Scroll the active window up or down using Win32 mouse wheel."""
    if sys.platform != "win32":
        return {"ok": False, "error": "windows_only"}
    delta = -120 * max(1, steps) if direction == "down" else 120 * max(1, steps)
    ev = INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx=0, dy=0, mouseData=ctypes.c_ulong(delta & 0xFFFFFFFF).value, dwFlags=MOUSEEVENTF_WHEEL, time=0, dwExtraInfo=0))
    _send_inputs([ev])
    verb = "descendu" if direction == "down" else "remonté"
    return {"ok": True, "direction": direction, "reply": f"J'ai {verb} la page, monsieur."}


def get_cursor_position() -> tuple[int, int]:
    if sys.platform != "win32":
        return (0, 0)
    pt = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(pt))
    return (int(pt.x), int(pt.y))


def get_screen_size() -> tuple[int, int]:
    if sys.platform != "win32":
        return (1920, 1080)
    w = int(_user32.GetSystemMetrics(0)) or 1920
    h = int(_user32.GetSystemMetrics(1)) or 1080
    return (w, h)


def is_escape_pressed() -> bool:
    if sys.platform != "win32":
        return False
    return bool(_user32.GetAsyncKeyState(0x1B) & 0x8000)


def is_mouse_button_down(button: str = "left") -> bool:
    if sys.platform != "win32":
        return False
    vk = 0x02 if button == "right" else 0x01
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


def get_foreground_window_title() -> str:
    """Return the title of the currently focused Windows window (stdlib ctypes)."""
    if sys.platform != "win32":
        return ""
    try:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = int(_user32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 2)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        return str(buf.value or "").strip()
    except Exception:
        return ""


def move_mouse(
    x: int,
    y: int,
    smooth: bool = True,
    abort_check: Any = None,
) -> tuple[bool, tuple[int, int]]:
    """Glide the Windows mouse cursor smoothly to (x, y) while honoring Escape / emergency abort."""
    if sys.platform != "win32":
        return False, (0, 0)
    sw, sh = get_screen_size()
    tx = max(0, min(sw - 1, int(x)))
    ty = max(0, min(sh - 1, int(y)))
    sx, sy = get_cursor_position()
    if not smooth:
        if (abort_check and abort_check()) or is_escape_pressed():
            return False, get_cursor_position()
        _user32.SetCursorPos(tx, ty)
        return True, (tx, ty)

    steps = 10
    last_x, last_y = sx, sy
    for i in range(1, steps + 1):
        if (abort_check and abort_check()) or is_escape_pressed():
            return False, get_cursor_position()
        # Detect deliberate user mouse grab during glide
        cx, cy = get_cursor_position()
        if i > 1 and (abs(cx - last_x) > 85 or abs(cy - last_y) > 85):
            return False, (cx, cy)
        t = i / float(steps)
        # Smooth ease-out curve
        e = 1.0 - (1.0 - t) * (1.0 - t)
        nx = int(round(sx + (tx - sx) * e))
        ny = int(round(sy + (ty - sy) * e))
        _user32.SetCursorPos(nx, ny)
        last_x, last_y = nx, ny
        time.sleep(0.014)
    return True, (tx, ty)


def click_mouse(
    x: int,
    y: int,
    button: str = "left",
    clicks: int = 1,
    smooth: bool = True,
    abort_check: Any = None,
) -> dict[str, Any]:
    """Move mouse smoothly to (x, y) and perform left/right single or double click."""
    if sys.platform != "win32":
        return {"ok": False, "error": "windows_only"}
    ok_move, pos = move_mouse(x, y, smooth=smooth, abort_check=abort_check)
    if not ok_move:
        return {"ok": False, "aborted": True, "pos": pos, "reply": "Clic annulé par arrêt d'urgence, monsieur."}

    if button == "right":
        down_f, up_f = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
    else:
        down_f, up_f = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP

    for idx in range(max(1, int(clicks))):
        if (abort_check and abort_check()) or is_escape_pressed():
            return {"ok": False, "aborted": True, "pos": pos}
        _send_inputs([
            INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=down_f, time=0, dwExtraInfo=0)),
            INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=up_f, time=0, dwExtraInfo=0)),
        ])
        if idx + 1 < clicks:
            time.sleep(0.07)
    return {"ok": True, "x": pos[0], "y": pos[1], "button": button, "clicks": clicks}


def drag_mouse(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    abort_check: Any = None,
) -> dict[str, Any]:
    """Click-and-drag smoothly from (x1, y1) to (x2, y2)."""
    if sys.platform != "win32":
        return {"ok": False, "error": "windows_only"}
    ok1, _ = move_mouse(x1, y1, smooth=True, abort_check=abort_check)
    if not ok1:
        return {"ok": False, "aborted": True}
    _send_inputs([INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_LEFTDOWN, time=0, dwExtraInfo=0))])
    time.sleep(0.05)
    ok2, pos2 = move_mouse(x2, y2, smooth=True, abort_check=abort_check)
    _send_inputs([INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=MOUSEEVENTF_LEFTUP, time=0, dwExtraInfo=0))])
    return {"ok": ok2, "aborted": not ok2, "end": pos2}


def lock_workstation() -> dict[str, Any]:
    if sys.platform != "win32":
        return {"ok": False, "error": "windows_only"}
    _user32.LockWorkStation()
    return {"ok": True, "reply": "Poste verrouillé, monsieur."}


def take_screenshot() -> dict[str, Any]:
    """Capture the real Windows desktop via Pillow and save it to workspace/screenshots/."""
    try:
        from PIL import ImageGrab
    except Exception as exc:
        return {"ok": False, "error": str(exc), "reply": f"Pillow est requis pour les captures d'écran ({exc})."}

    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = SCREENSHOTS_DIR / f"screen-{stamp}.png"
    img = ImageGrab.grab(all_screens=True)
    img.save(out, format="PNG")
    w, h = img.size
    rel = out.relative_to(ROOT_DIR).as_posix()
    return {
        "ok": True,
        "path": rel,
        "abs_path": str(out),
        "width": w,
        "height": h,
        "reply": f"Capture d'écran enregistrée dans « {rel} » ({w}×{h}), monsieur.",
    }


def capture_screen_jpeg_b64(max_width: int = 1280) -> dict[str, Any]:
    """Capture primary Windows screen and return a compact base64 JPEG for Vision models."""
    import base64
    import io
    try:
        from PIL import Image, ImageGrab
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    img = ImageGrab.grab().convert("RGB")
    real_w, real_h = img.size
    w, h = real_w, real_h
    if w > max_width:
        nh = max(1, int(h * (max_width / float(w))))
        img = img.resize((max_width, nh), Image.Resampling.LANCZOS)
        w, h = img.size
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {"ok": True, "screen_w": real_w, "screen_h": real_h, "width": w, "height": h, "jpeg_b64": b64, "bytes": len(buf.getvalue())}


def capture_gridded_jpeg_b64(max_width: int = 1280) -> dict[str, Any]:
    """
    Capture the primary Windows screen and draw a subtle 0..1000 coordinate ruler grid
    in-memory (never modifying the user's real display) so Vision models can aim clicks precisely.
    """
    import base64
    import io
    try:
        from PIL import Image, ImageDraw, ImageGrab
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    base_img = ImageGrab.grab().convert("RGBA")
    real_w, real_h = base_img.size
    w, h = real_w, real_h
    if w > max_width:
        nh = max(1, int(h * (max_width / float(w))))
        base_img = base_img.resize((max_width, nh), Image.Resampling.LANCZOS)
        w, h = base_img.size

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Subtle 100-unit gridlines + edge coordinate labels (0..1000 normalized)
    for tick in range(100, 1000, 100):
        gx = int(round(w * tick / 1000.0))
        gy = int(round(h * tick / 1000.0))
        draw.line([(gx, 0), (gx, h)], fill=(86, 194, 255, 62), width=1)
        draw.line([(0, gy), (w, gy)], fill=(86, 194, 255, 62), width=1)
        # Top & bottom X tick pill
        lbl = str(tick)
        draw.rectangle([gx - 14, 2, gx + 14, 15], fill=(6, 12, 26, 195))
        draw.text((gx - 11, 3), lbl, fill=(255, 224, 102, 255))
        # Left Y tick pill
        draw.rectangle([2, gy - 7, 30, gy + 7], fill=(6, 12, 26, 195))
        draw.text((5, gy - 6), lbl, fill=(255, 224, 102, 255))

    # Draw subtle crosshair at current mouse cursor location
    cx_real, cy_real = get_cursor_position()
    if real_w > 0 and real_h > 0:
        cx_img = int(round(cx_real * w / float(real_w)))
        cy_img = int(round(cy_real * h / float(real_h)))
        draw.ellipse([cx_img - 6, cy_img - 6, cx_img + 6, cy_img + 6], outline=(255, 90, 110, 220), width=2)

    combined = Image.alpha_composite(base_img, overlay).convert("RGB")
    buf = io.BytesIO()
    combined.save(buf, format="JPEG", quality=82, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "ok": True,
        "screen_w": real_w,
        "screen_h": real_h,
        "width": w,
        "height": h,
        "jpeg_b64": b64,
        "bytes": len(buf.getvalue()),
    }


def capture_region_gridded_jpeg_b64(
    x1_norm: int,
    y1_norm: int,
    x2_norm: int,
    y2_norm: int,
    max_width: int = 1280,
) -> dict[str, Any]:
    """
    Crop a 0..1000 normalized screen region, upscale cleanly, and draw a fine local
    0..1000 coordinate ruler so the Vision agent can click tiny icons with sub-pixel precision.
    """
    import base64
    import io
    try:
        from PIL import Image, ImageDraw, ImageGrab
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    full_img = ImageGrab.grab().convert("RGBA")
    real_w, real_h = full_img.size

    nx1 = max(0, min(950, int(x1_norm)))
    ny1 = max(0, min(950, int(y1_norm)))
    nx2 = max(nx1 + 50, min(1000, int(x2_norm)))
    ny2 = max(ny1 + 50, min(1000, int(y2_norm)))

    px1 = int(round(nx1 * real_w / 1000.0))
    py1 = int(round(ny1 * real_h / 1000.0))
    px2 = max(px1 + 32, int(round(nx2 * real_w / 1000.0)))
    py2 = max(py1 + 32, int(round(ny2 * real_h / 1000.0)))

    cropped = full_img.crop((px1, py1, px2, py2))
    cw, ch = cropped.size
    # Upscale small crops for crisp OCR / tiny button readability
    target_w = min(max_width, max(640, int(cw * 1.8)))
    scale = target_w / float(max(1, cw))
    w = max(1, int(round(cw * scale)))
    h = max(1, int(round(ch * scale)))
    if h > 900:
        scale2 = 900.0 / float(h)
        w = max(1, int(round(w * scale2)))
        h = 900
    base_img = cropped.resize((w, h), Image.Resampling.LANCZOS)

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for tick in range(100, 1000, 100):
        gx = int(round(w * tick / 1000.0))
        gy = int(round(h * tick / 1000.0))
        draw.line([(gx, 0), (gx, h)], fill=(110, 247, 200, 72), width=1)
        draw.line([(0, gy), (w, gy)], fill=(110, 247, 200, 72), width=1)
        lbl = str(tick)
        draw.rectangle([gx - 14, 2, gx + 14, 15], fill=(6, 18, 24, 205))
        draw.text((gx - 11, 3), lbl, fill=(110, 247, 200, 255))
        draw.rectangle([2, gy - 7, 30, gy + 7], fill=(6, 18, 24, 205))
        draw.text((5, gy - 6), lbl, fill=(110, 247, 200, 255))

    # Subtle zoom banner in top-right corner
    draw.rectangle([max(0, w - 165), 2, w - 2, 18], fill=(15, 61, 46, 220))
    draw.text((max(4, w - 158), 4), f"ZOOM ({nx1},{ny1})-({nx2},{ny2})", fill=(255, 224, 102, 255))

    combined = Image.alpha_composite(base_img, overlay).convert("RGB")
    buf = io.BytesIO()
    combined.save(buf, format="JPEG", quality=85, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "ok": True,
        "screen_w": real_w,
        "screen_h": real_h,
        "width": w,
        "height": h,
        "crop_px": {"x1": px1, "y1": py1, "x2": px2, "y2": py2},
        "crop_norm": {"x1": nx1, "y1": ny1, "x2": nx2, "y2": ny2},
        "jpeg_b64": b64,
        "bytes": len(buf.getvalue()),
    }
