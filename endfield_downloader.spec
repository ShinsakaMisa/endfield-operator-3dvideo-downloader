# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Endfield Operator Asset Downloader (single-file Windows .exe).

Usage:
    pyinstaller --clean --noconfirm endfield_downloader.spec
"""

from pathlib import Path
import imageio_ffmpeg

# Set to True temporarily if you need a console window for debugging
CONSOLE_MODE = False

ffmpeg_src = Path(imageio_ffmpeg.get_ffmpeg_exe())
if not ffmpeg_src.is_file():
    raise FileNotFoundError(f"Bundled ffmpeg binary not found: {ffmpeg_src}")

# Place bundled ffmpeg as _MEIPASS/bin/ffmpeg.exe (resolved first by core/paths.py)
binaries = [
    (str(ffmpeg_src), "bin"),
]

# Bundle app icon, profession/element icons, and contour background for runtime display & compositing
datas = [
    ("assets/app_icon.ico", "assets"),
    ("assets/icons", "assets/icons"),
    ("assets/endfield_contour_bg_1920x1080_300ppi.png", "assets"),
]

# Exclude heavy unused Qt / scientific modules to keep the .exe lean
excludes = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtNetwork",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtPrintSupport",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtTest",
    "PySide6.QtVirtualKeyboard",
    "PySide6.QtWebChannel",
    "PySide6.QtWebSockets",
    "PySide6.QtXml",
    "tkinter",
    "matplotlib",
    "numpy",
    "scipy",
    "pandas",
    "PIL",
    "imageio_ffmpeg",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)

# Strip unused Qt DLLs/plugins if PyInstaller still pulls any in
_SKIP_BINARY_PREFIXES = (
    "qt6webengine",
    "qt6pdf",
    "qt6quick",
    "qt6qml",
    "qt63d",
    "qt6multimedia",
    "qt6network",
    "qt6opengl",
    "qt6sql",
    "qt6svg",
    "qt6virtualkeyboard",
    "qt6charts",
    "qt6designer",
    "opengl32sw",
    "d3dcompiler_",
)
a.binaries = [
    b for b in a.binaries
    if not Path(b[0]).name.lower().startswith(_SKIP_BINARY_PREFIXES)
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="EndfieldOperatorDownloader",
    icon="assets/app_icon.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=CONSOLE_MODE,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
