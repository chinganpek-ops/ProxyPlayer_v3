# utils/session.py
"""
Привязка IPC-имён к сеансу Windows.

Именованные каналы (QLocalServer/QLocalSocket) в Windows общие для всего
компьютера. Если пользователь А не вышел из учётной записи, а пользователь Б
зашёл, то без привязки к сеансу запуск плеера у Б находит менеджер А
и открывает окно в чужом (невидимом) сеансе.

Поэтому каждое имя канала получает суффикс _s<номер сеанса>. Служба
ProxyPlayerService вычисляет то же имя для активного сеанса консоли и
пересылает команду именно туда.
"""

import os
import sys
import logging

logger = logging.getLogger(__name__)

MANAGER_PIPE_BASE = "ProxyPlayerManager"
SERVICE_NAME = "ProxyPlayerService"

_session_id_cache = None


def current_session_id() -> int:
    """Номер сеанса Windows текущего процесса (0 вне Windows или при ошибке)."""
    global _session_id_cache
    if _session_id_cache is not None:
        return _session_id_cache
    sid = 0
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            out = wintypes.DWORD(0)
            ok = ctypes.windll.kernel32.ProcessIdToSessionId(
                wintypes.DWORD(os.getpid()), ctypes.byref(out))
            if ok:
                sid = int(out.value)
        except Exception as e:
            logger.warning(f"Не удалось определить номер сеанса: {e}")
    _session_id_cache = sid
    return sid


def session_scoped(name: str, session_id: int = None) -> str:
    """Имя канала, уникальное для сеанса: <name>_s<sid>."""
    sid = current_session_id() if session_id is None else int(session_id)
    return f"{name}_s{sid}"


def manager_pipe_name(session_id: int = None) -> str:
    """Имя канала менеджера (QLocalServer) для сеанса."""
    return session_scoped(MANAGER_PIPE_BASE, session_id)


def is_service_installed(service_name: str = SERVICE_NAME) -> bool:
    """
    Установлена ли служба ProxyPlayerService.

    Если установлена, порт 18080 принадлежит ей, и менеджер свой
    HTTP-сервер не поднимает. Проверка только на чтение — права
    администратора не нужны.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        advapi = ctypes.windll.advapi32
        advapi.OpenSCManagerW.restype = wintypes.HANDLE
        advapi.OpenServiceW.restype = wintypes.HANDLE
        advapi.OpenSCManagerW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        advapi.OpenServiceW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD]
        advapi.CloseServiceHandle.argtypes = [wintypes.HANDLE]
        SC_MANAGER_CONNECT = 0x0001
        SERVICE_QUERY_STATUS = 0x0004
        scm = advapi.OpenSCManagerW(None, None, SC_MANAGER_CONNECT)
        if not scm:
            return False
        try:
            svc = advapi.OpenServiceW(scm, service_name, SERVICE_QUERY_STATUS)
            if not svc:
                return False
            advapi.CloseServiceHandle(svc)
            return True
        finally:
            advapi.CloseServiceHandle(scm)
    except Exception as e:
        logger.warning(f"Не удалось проверить службу {service_name}: {e}")
        return False
