# proxy_player_service.py
"""
Proxy_player_service.exe — служба Windows, которая держит порт 18080.

Зачем: на доменном ПК пользователь А может не выйти из учётной записи, а
пользователь Б зайти. Раньше порт 18080 занимал менеджер ProxyPlayer
пользователя А, и вызов из Dalet у Б открывал плеер в невидимом сеансе А.

Теперь порт держит служба (SYSTEM, стартует до входа пользователей). На
каждый запрос Dalet GET /open?file=<id> она:
  - сразу отвечает страницей "Видео загружается" (как раньше менеджер);
  - отправляет ID менеджеру активного сеанса консоли, а если его там нет —
    запускает ProxyPlayer.exe <id> от имени этого пользователя.

Порт берётся из player_config.json (http_port, по умолчанию 18080).
Лог: logs\\service.log рядом с exe.

Команды (от администратора):
  Proxy_player_service.exe --startup auto install   установить (автозапуск)
  Proxy_player_service.exe start | stop | restart
  Proxy_player_service.exe remove                   удалить
  Proxy_player_service.exe debug                    запуск в консоли для отладки
"""

import sys
import json
import socket
import logging
import threading
import socketserver
from logging.handlers import RotatingFileHandler

import servicemanager
import win32event
import win32service
import win32serviceutil

from service.request import (
    parse_open_request, is_valid_id, RESPONSE_OK, RESPONSE_BAD_REQUEST,
)
from service.dispatcher import Dispatcher, app_dir

SERVICE_NAME = "ProxyPlayerService"         # то же, что utils/session.py
DEFAULT_PORT = 18080
BIND_RETRY_SEC = 5
READ_TIMEOUT_SEC = 5

logger = logging.getLogger("ProxyPlayerService")


def setup_logging():
    log_dir = app_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "service.log", maxBytes=2_000_000,
                                  backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)


def read_port() -> int:
    path = app_dir() / "player_config.json"
    try:
        with open(path, encoding="utf-8") as f:
            port = int(json.load(f).get("http_port", DEFAULT_PORT))
        if 0 < port < 65536:
            return port
    except FileNotFoundError:
        pass
    except Exception as e:
        logger.warning(f"Не удалось прочитать http_port из {path}: {e}")
    return DEFAULT_PORT


class OpenRequestHandler(socketserver.BaseRequestHandler):
    def handle(self):
        conn = self.request
        conn.settimeout(READ_TIMEOUT_SEC)
        data = b""
        try:
            # Нужна только первая строка запроса.
            while b"\r\n" not in data and len(data) < 8192:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
        except socket.timeout:
            pass
        except OSError:
            return

        file_id = parse_open_request(data)
        try:
            conn.sendall(RESPONSE_OK if file_id is not None else RESPONSE_BAD_REQUEST)
        except OSError:
            pass
        finally:
            try:
                conn.shutdown(socket.SHUT_WR)
            except OSError:
                pass

        if file_id is None:
            return
        if not is_valid_id(file_id):
            logger.warning(f"Запрос с нечисловым ID отброшен: {file_id!r}")
            return
        logger.info(f"Запрос на открытие ID {file_id} от {self.client_address[0]}")
        try:
            self.server.dispatcher.open_id(file_id)
        except Exception:
            logger.exception(f"Ошибка обработки ID {file_id}")


class HttpServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    # На Windows SO_REUSEADDR позволяет другому процессу занять тот же порт —
    # не включаем.
    allow_reuse_address = False

    def __init__(self, port: int, dispatcher: Dispatcher):
        # Слушаем все интерфейсы — как QTcpServer.listen(port=...) в менеджере.
        super().__init__(("", port), OpenRequestHandler)
        self.dispatcher = dispatcher


class ProxyPlayerService(win32serviceutil.ServiceFramework):
    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = "ProxyPlayer — приём вызовов из Dalet"
    _svc_description_ = ("Принимает HTTP-запросы Dalet на открытие медиа по ID "
                         "и открывает ProxyPlayer у пользователя, активного на консоли.")

    def __init__(self, args):
        super().__init__(args)
        self._stop_event = win32event.CreateEvent(None, True, False, None)
        self._server = None

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        win32event.SetEvent(self._stop_event)
        server = self._server
        if server is not None:
            threading.Thread(target=server.shutdown, daemon=True).start()

    def SvcDoRun(self):
        setup_logging()
        port = read_port()
        logger.info(f"Служба запущена, порт {port}")
        dispatcher = Dispatcher()
        # Порт может быть ещё занят (например, старым менеджером без службы) —
        # пробуем, пока не получится или пока службу не остановят.
        while True:
            try:
                self._server = HttpServer(port, dispatcher)
                break
            except OSError as e:
                logger.error(f"Порт {port} занят ({e}), повтор через {BIND_RETRY_SEC} с")
                rc = win32event.WaitForSingleObject(self._stop_event, BIND_RETRY_SEC * 1000)
                if rc == win32event.WAIT_OBJECT_0:
                    logger.info("Служба остановлена до открытия порта")
                    return
        logger.info(f"Слушаю порт {port}")
        try:
            self._server.serve_forever(poll_interval=0.5)
        finally:
            self._server.server_close()
            logger.info("Служба остановлена")


def main():
    if len(sys.argv) == 1:
        # Запуск диспетчером служб Windows.
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(ProxyPlayerService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(ProxyPlayerService)


if __name__ == "__main__":
    main()
