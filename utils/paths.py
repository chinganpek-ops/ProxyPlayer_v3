# utils/paths.py
import sys
from pathlib import Path


def app_dir() -> Path:
    """Каталог приложения: рядом с exe (frozen) или с main.py (из исходников)."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    # __file__ этого файла — utils/paths.py, на уровень вверх — корень проекта.
    return Path(__file__).resolve().parent.parent


def log_dir() -> Path:
    """Папка logs рядом с приложением."""
    d = app_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d