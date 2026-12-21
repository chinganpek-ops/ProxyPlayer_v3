# -*- mode: python ; coding: utf-8 -*-
"""
Proxy_player_service.spec — сборка службы через PyInstaller.

СБОРКА
    pyinstaller Proxy_player_service.spec --noconfirm
    (результат: dist\\Proxy_player_service.exe — один файл)

Готовый exe кладётся В ТУ ЖЕ ПАПКУ, что и ProxyPlayer.exe: служба ищет
рядом с собой ProxyPlayer.exe, player_config.json и папку logs.

Почему onefile: служба лёгкая (stdlib + pywin32, без Qt и FFmpeg), а
onedir-сборка рядом с ProxyPlayer создала бы второй каталог _internal
и конфликт файлов при копировании.
"""

from pathlib import Path

try:
    PROJECT_ROOT = Path(SPECPATH)
except NameError:
    PROJECT_ROOT = Path(".").resolve()

a = Analysis(
    ["proxy_player_service.py"],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=[
        "win32timezone",        # нужен pywin32-службам, статически не виден
        "win32serviceutil",
        "win32service",
        "win32event",
        "servicemanager",
        "win32ts",
        "win32profile",
        "win32process",
        "win32pipe",
        "win32file",
        "win32con",
        "winerror",
        "pywintypes",
        "service.request",
        "service.dispatcher",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "PyQt5", "av", "numpy", "sounddevice", "matplotlib", "PIL"],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="Proxy_player_service",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,               # нужна для команд install/remove/debug
    runtime_tmpdir=None,
)
