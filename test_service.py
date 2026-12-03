# test_service.py — разбор запросов службы и имена каналов по сеансам.
# Запуск: python -m pytest test_service.py -q

from service.request import parse_open_request, is_valid_id, RESPONSE_OK, HTTP_LOADING_BODY
from utils.session import session_scoped, manager_pipe_name


def _req(path):
    return f"GET {path} HTTP/1.1\r\nHost: localhost:18080\r\n\r\n".encode()


def test_plain_id():
    assert parse_open_request(_req("/open?file=1885054")) == "1885054"


def test_id_with_extension_is_stripped():
    assert parse_open_request(_req("/open?file=1885054.mp4")) == "1885054"
    assert parse_open_request(_req("/open?file=1885054.wrec")) == "1885054"


def test_not_open_request():
    assert parse_open_request(_req("/favicon.ico")) is None
    assert parse_open_request(b"POST /open?file=1 HTTP/1.1\r\n\r\n") is None
    assert parse_open_request(b"") is None


def test_id_validation():
    assert is_valid_id("1885054")
    assert not is_valid_id("")
    assert not is_valid_id("12&calc")
    assert not is_valid_id('1" & del')
    assert not is_valid_id("..\\x")


def test_response_matches_manager_body():
    # Тот же текст, что отдавал менеджер (player_window.HTTP_LOADING_BODY).
    assert RESPONSE_OK.startswith(b"HTTP/1.1 200 OK\r\n")
    assert RESPONSE_OK.endswith(HTTP_LOADING_BODY)
    assert ("Content-Length: %d" % len(HTTP_LOADING_BODY)).encode() in RESPONSE_OK


def test_pipe_names_differ_by_session():
    assert manager_pipe_name(1) == "ProxyPlayerManager_s1"
    assert manager_pipe_name(2) == "ProxyPlayerManager_s2"
    assert session_scoped("ProxyPlayerIndexService_abc", 3) == "ProxyPlayerIndexService_abc_s3"
