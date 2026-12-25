# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller Multi-Executable Spec for Pytt Windows Production Bundle (pytt.spec)
Builds TWO clean standalone Windows executables inside dist/Pytt/:
  - Pytt.exe          (Pytt local server + 3D Galaxy + Animated Face + Setup Wizard)
  - PyttCompanion.exe (Win32 always-on-top floating head logo + Ctrl+Space mini-bar)
Strictly EXCLUDES all personal data (config.json, data/, notes/, models/, .cache/, graph-data.js).
"""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve()

# Collect optional runtime data/binaries cleanly
fw_datas, fw_bins, fw_hidden = collect_all("faster_whisper")
ct_datas, ct_bins, ct_hidden = collect_all("ctranslate2")

# Bundle ONLY clean static viewer assets (NEVER viewer/graph-data.js!)
viewer_files = []
viewer_root = ROOT / "viewer"
for p in viewer_root.rglob("*"):
    if p.is_file() and p.name.lower() != "graph-data.js":
        rel_dir = p.parent.relative_to(ROOT)
        viewer_files.append((str(p), str(rel_dir)))

common_datas = (
    viewer_files
    + [(str(ROOT / "config.example.json"), ".")]
    + fw_datas
    + ct_datas
)
common_bins = fw_bins + ct_bins
common_hidden = list(set(
    fw_hidden
    + ct_hidden
    + [
        "paths", "server", "assistant_features", "action_log", "build",
        "computer_use", "desktop_tools", "hands", "hear", "integrations",
        "lessons", "netwatch", "reliability", "semantic_rag", "upgrades",
        "voice", "web_tools", "PIL", "numpy", "pyautogui", "pypdf", "mss",
    ]
))

a_main = Analysis(
    [str(ROOT / "pytt_app.py")],
    pathex=[str(ROOT)],
    binaries=common_bins,
    datas=common_datas,
    hiddenimports=common_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "pytest"],
    noarchive=False,
)
pyz_main = PYZ(a_main.pure)
exe_main = EXE(
    pyz_main,
    a_main.scripts,
    [],
    exclude_binaries=True,
    name="Pytt",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "viewer" / "pytt.ico"),
)

a_comp = Analysis(
    [str(ROOT / "companion.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / "viewer" / "pytt-logo.png"), "viewer"), (str(ROOT / "viewer" / "pytt.ico"), "viewer")],
    hiddenimports=["paths", "PIL", "PIL.Image", "PIL.ImageFilter"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "faster_whisper", "ctranslate2", "numpy"],
    noarchive=False,
)
pyz_comp = PYZ(a_comp.pure)
exe_comp = EXE(
    pyz_comp,
    a_comp.scripts,
    [],
    exclude_binaries=True,
    name="PyttCompanion",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "viewer" / "pytt.ico"),
)

coll = COLLECT(
    exe_main,
    a_main.binaries,
    a_main.datas,
    exe_comp,
    a_comp.binaries,
    a_comp.datas,
    strip=False,
    upx=False,
    name="Pytt",
)
