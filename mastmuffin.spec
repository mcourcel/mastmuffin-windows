# -*- mode: python ; coding: utf-8 -*-
# Build with:  pyinstaller --noconfirm mastmuffin.spec
# Output:      dist\MastMuffin\MastMuffin.exe  (share the whole "MastMuffin" folder, zipped)
import os

import prism
import wx
from PyInstaller.utils.hooks import collect_submodules

# Prism looks for prism.dll, and its Python glue _prism_cffi.pyd, in
# prism\_native next to the exe. Without the .pyd, speech fails silently.
native = os.path.join(os.path.dirname(prism.__file__), "_native")
speech_libs = [(os.path.join(native, name), os.path.join("prism", "_native"))
               for name in os.listdir(native) if name.endswith((".dll", ".pyd"))]

# The web view that plays Suno songs needs this beside the exe.
web_view = [(os.path.join(os.path.dirname(wx.__file__), "WebView2Loader.dll"), ".")]

a = Analysis(
    ["mastmuffin.pyw"],
    pathex=[],
    binaries=web_view,
    datas=speech_libs + [("sounds", "sounds"), ("README.md", ".")],
    hiddenimports=["prism", "prism.core", "prism.lib", "_cffi_backend", "wx.media", "wx.html2"]
                  + collect_submodules("yt_dlp"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "PIL", "IPython", "scipy", "numpy"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MastMuffin",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                  # UPX-packed DLLs often trip antivirus scanners
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    contents_directory=".",     # keep the libraries and sounds beside the exe
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MastMuffin",
)
