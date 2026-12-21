# service/request.py
"""
Разбор HTTP-запроса Dalet. Без зависимостей от Windows — тестируется отдельно.

Правила разбора повторяют ManagerWindow._on_http_ready_read один в один:
  GET /open?file=<id>[.ext]  ->  id (расширение отрезается)
"""

import re

HTTP_LOADING_BODY = (
    "<html><body style='font-family:sans-serif;padding:2em;'>"
    "<b>Видео загружается. Вкладку можно закрыть.</b>"
    "</body></html>"
).encode("utf-8")

RESPONSE_OK = (
    b"HTTP/1.1 200 OK\r\n"
    b"Content-Type: text/html; charset=utf-8\r\n"
    b"Content-Length: " + str(len(HTTP_LOADING_BODY)).encode("ascii") + b"\r\n"
    b"Connection: close\r\n"
    b"\r\n"
    + HTTP_LOADING_BODY
)
RESPONSE_BAD_REQUEST = b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n"

_ID_RE = re.compile(r"^\d+$")


def parse_open_request(data: bytes):
    """
    Возвращает file_id из запроса или None, если это не запрос на открытие.
    file_id может оказаться не числом — проверяется отдельно (is_valid_id).
    """
    text = data.decode("utf-8", errors="ignore")
    request_line = text.split("\r\n")[0]
    if "GET" in request_line and "/open?file=" in request_line:
        parts = request_line.split("=")
        if len(parts) > 1:
            file_part = parts[1].split()[0] if parts[1].split() else ""
            file_id = file_part.rsplit(".", 1)[0] if "." in file_part else file_part
            return file_id
    return None


def is_valid_id(file_id: str) -> bool:
    """
    Менеджер ищет файл только по числовому ID (_resolve_id_to_mp4),
    поэтому всё остальное служба не пересылает и не подставляет
    в командную строку запуска.
    """
    return bool(file_id) and bool(_ID_RE.match(file_id))
