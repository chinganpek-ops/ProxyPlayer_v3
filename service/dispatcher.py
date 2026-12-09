# service/dispatcher.py
"""
Доставка команды "открыть ID" в менеджер ProxyPlayer активного сеанса.

Порядок:
  1. Активный сеанс = сеанс консоли (WTSGetActiveConsoleSessionId).
     Если на консоли никто не вошёл — запрос отбрасывается.
  2. Есть менеджер в этом сеансе (канал ProxyPlayerManager_s<sid>) —
     пишем в канал "ID:<id>", ровно как это делает main.py.
  3. Менеджера нет — запускаем пустой "ProxyPlayer.exe" (менеджер в трее)
     в этом сеансе от имени вошедшего пользователя, ждём его канал и
     отправляем "ID:<id>". Файл ищет менеджер (_resolve_id_to_mp4) —
     тот же код, что работал в продакшене при вызове по HTTP.

Если запуск уже идёт (менеджер ещё не открыл канал), повторные запросы
не запускают второй экземпляр, а ждут появления канала и отправляются в него.

Требует прав SYSTEM (WTSQueryUserToken) — то есть работы внутри службы.
"""

import sys
import time
import logging
import threading
from pathlib import Path

import pywintypes
import win32con
import win32event
import win32file
import win32pipe
import win32process
import win32profile
import win32ts
import winerror

logger = logging.getLogger("ProxyPlayerService")

MANAGER_PIPE_BASE = "ProxyPlayerManager"    # то же, что utils/session.py
PLAYER_EXE_NAME = "ProxyPlayer.exe"

NO_SESSION = 0xFFFFFFFF
LAUNCH_WAIT_SEC = 60.0      # сколько ждать канал менеджера после запуска
PIPE_POLL_SEC = 0.5


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def manager_pipe_path(session_id: int) -> str:
    return rf"\\.\pipe\{MANAGER_PIPE_BASE}_s{session_id}"


def active_console_session() -> int:
    """Сеанс консоли, если в нём вошёл пользователь; иначе NO_SESSION."""
    sid = win32ts.WTSGetActiveConsoleSessionId()
    if sid == NO_SESSION:
        return NO_SESSION
    try:
        user = win32ts.WTSQuerySessionInformation(
            win32ts.WTS_CURRENT_SERVER_HANDLE, sid, win32ts.WTSUserName)
    except pywintypes.error:
        user = ""
    if not user:
        return NO_SESSION
    return sid


def send_to_pipe(pipe_path: str, message: str) -> bool:
    """Одна попытка записи в канал менеджера. False — канала нет."""
    for _ in range(3):
        try:
            handle = win32file.CreateFile(
                pipe_path, win32file.GENERIC_WRITE, 0, None,
                win32file.OPEN_EXISTING, 0, None)
        except pywintypes.error as e:
            if e.winerror == winerror.ERROR_PIPE_BUSY:
                # Все экземпляры канала заняты — подождать освобождения.
                try:
                    win32pipe.WaitNamedPipe(pipe_path, 1000)
                except pywintypes.error:
                    pass
                continue
            return False   # ERROR_FILE_NOT_FOUND и т.п. — менеджера нет
        try:
            win32file.WriteFile(handle, message.encode("utf-8"))
            # Менеджер читает через waitForReadyRead(1000); даём ему забрать
            # данные до закрытия, как это делает клиент в main.py.
            time.sleep(0.2)
            return True
        except pywintypes.error as e:
            logger.warning(f"Ошибка записи в {pipe_path}: {e}")
            return False
        finally:
            handle.Close()
    return False


def player_command_line():
    """(application, command_line, cwd) для запуска пустого менеджера."""
    root = app_dir()
    exe = root / PLAYER_EXE_NAME
    if exe.exists():
        return str(exe), f'"{exe}"', str(root)
    # Запуск из исходников (отладка): python main.py <id>.
    main_py = root / "main.py"
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    if pythonw.exists():
        python = pythonw
    return str(python), f'"{python}" "{main_py}"', str(root)


def launch_in_session(session_id: int):
    """Запускает плеер в сеансе пользователя от его имени. Возвращает handle процесса или None."""
    try:
        token = win32ts.WTSQueryUserToken(session_id)
    except pywintypes.error as e:
        logger.error(f"WTSQueryUserToken({session_id}) не удался: {e}")
        return None
    env = None
    try:
        env = win32profile.CreateEnvironmentBlock(token, False)
    except pywintypes.error as e:
        logger.warning(f"CreateEnvironmentBlock не удался, запуск без окружения пользователя: {e}")
    app, cmd, cwd = player_command_line()
    si = win32process.STARTUPINFO()
    si.lpDesktop = "winsta0\\default"
    flags = win32con.NORMAL_PRIORITY_CLASS
    if env is not None:
        flags |= win32con.CREATE_UNICODE_ENVIRONMENT
    try:
        h_proc, h_thread, pid, _tid = win32process.CreateProcessAsUser(
            token, app, cmd, None, None, False, flags, env, cwd, si)
        h_thread.Close()
        logger.info(f"Запущен плеер в сеансе {session_id}: pid={pid}, {cmd}")
        return h_proc
    except pywintypes.error as e:
        logger.error(f"CreateProcessAsUser не удался: {e}")
        return None
    finally:
        token.Close()


def process_alive(h_proc) -> bool:
    return win32event.WaitForSingleObject(h_proc, 0) == win32event.WAIT_TIMEOUT


class Dispatcher:
    """Потокобезопасная доставка запросов; один запуск плеера на сеанс."""

    def __init__(self):
        self._lock = threading.Lock()
        # session_id -> (handle процесса, time.monotonic()) последнего запуска
        self._launches = {}

    def open_id(self, file_id: str):
        sid = active_console_session()
        if sid == NO_SESSION:
            logger.warning(f"ID {file_id}: нет активного пользователя на консоли, запрос отброшен")
            return
        pipe = manager_pipe_path(sid)
        message = f"ID:{file_id}"
        # Запросы обрабатываются по одному: иначе два быстрых запроса
        # подряд запустили бы два менеджера.
        with self._lock:
            if send_to_pipe(pipe, message):
                logger.info(f"ID {file_id} -> менеджер сеанса {sid}")
                return

            prev = self._launches.pop(sid, None)
            if prev is not None:
                h_prev, launched = prev
                starting = (process_alive(h_prev)
                            and time.monotonic() - launched < LAUNCH_WAIT_SEC)
                if not starting:
                    h_prev.Close()
            else:
                starting = False

            if starting:
                # Менеджер уже запускается — ждём его канал.
                self._launches[sid] = prev
                if self._wait_and_send(pipe, message, h_prev, launched):
                    logger.info(f"ID {file_id} -> менеджер сеанса {sid} (после ожидания запуска)")
                else:
                    logger.error(f"ID {file_id}: менеджер сеанса {sid} не открыл канал "
                                 f"(запущенный процесс завершился или прошло {LAUNCH_WAIT_SEC:.0f} с)")
                return

            h_proc = launch_in_session(sid)
            if h_proc is None:
                return
            launched = time.monotonic()
            self._launches[sid] = (h_proc, launched)
            if self._wait_and_send(pipe, message, h_proc, launched):
                logger.info(f"ID {file_id} -> менеджер сеанса {sid} (после запуска)")
            else:
                logger.error(f"ID {file_id}: запущенный менеджер сеанса {sid} не открыл канал "
                             f"(процесс завершился или прошло {LAUNCH_WAIT_SEC:.0f} с)")

    @staticmethod
    def _wait_and_send(pipe: str, message: str, h_proc, launched: float) -> bool:
        while time.monotonic() - launched < LAUNCH_WAIT_SEC:
            if send_to_pipe(pipe, message):
                return True
            if not process_alive(h_proc):
                # Запущенный процесс завершился (например, файл не найден)
                # — менеджера не будет, ждать нечего.
                return False
            time.sleep(PIPE_POLL_SEC)
        return False
