import base64
import json
import socket
import threading
from email.header import decode_header
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from oculyx.alerts.push import DeliveryError, HttpSender
from oculyx.core.config import AlertsConfig
from oculyx.memory.store import AlertRow

ALERT = AlertRow(7, "abc", "fall", 3, "Likely fall", "Someone fell at 14:02.", 1.0, "queued", 0, "", None)


@pytest.fixture
def server():
    """A real HTTP server on this computer that records requests and answers as told."""
    got, answers = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            got.append((self.path, dict(self.headers), body))
            code, headers = answers.pop(0) if answers else (200, {})
            self.send_response(code)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()

        do_GET = do_POST

        def log_message(self, *_):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, args=(0.01,))
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}", got, answers
    httpd.shutdown()
    httpd.server_close()
    thread.join()


def sender(base, push="webhook", path="/hook", **cfg):
    return HttpSender(AlertsConfig(push=push, url=base + path, token="tk_secret", **cfg), timeout_s=2)


def test_ntfy_message(server):
    base, got, _ = server
    sender(base, "ntfy", "/topic", dashboard_url="http://127.0.0.1:8780").send(ALERT, b"jpeg")
    path, headers, body = got[0]
    assert path == "/topic" and body.decode() == ALERT.body  # no picture unless it was asked for
    assert (headers["Title"], headers["Priority"]) == ("Likely fall", "5")
    assert headers["Click"] == "http://127.0.0.1:8780/#incident=abc"
    assert headers["Authorization"] == "Bearer tk_secret"


def test_ntfy_picture_and_accents(server):
    base, got, _ = server
    alert = AlertRow(7, "abc", "fall", 3, "Chute à 14:02", "Tombée", 1.0, "queued", 0, "", None)
    sender(base, "ntfy", "/topic", send_picture=True).send(alert, b"jpeg")
    _, headers, body = got[0]
    assert body == b"jpeg" and headers["Filename"] == "incident.jpg"
    ((raw, charset),) = decode_header(headers["Title"])
    assert raw.decode(charset) == "Chute à 14:02"


def test_webhook_payload(server):
    base, got, _ = server
    sender(base, send_picture=True).send(ALERT, b"jpeg")
    data = json.loads(got[0][2])
    assert (data["id"], data["severity"], data["incident_id"], data["url"]) == (7, "critical", "abc", None)
    assert base64.b64decode(data["picture_jpeg_base64"]) == b"jpeg"


@pytest.mark.parametrize(("code", "retry"), [(429, True), (503, True), (401, False), (404, False)])
def test_which_failures_are_worth_retrying(server, code, retry):
    base, _, answers = server
    answers.append((code, {}))
    with pytest.raises(DeliveryError, match=str(code)) as e:
        sender(base).send(ALERT, None)
    assert e.value.retry is retry


def test_a_redirect_does_not_carry_the_token_away(server):
    base, got, answers = server
    answers.append((302, {"Location": f"{base}/elsewhere"}))
    with pytest.raises(DeliveryError) as e:
        sender(base).send(ALERT, None)
    assert not e.value.retry and [p for p, _, _ in got] == ["/hook"]


def test_something_that_is_not_a_web_server_is_an_ordinary_failure():
    with socket.create_server(("127.0.0.1", 0)) as listening:

        def answer():
            connection, _ = listening.accept()
            with connection:
                connection.sendall(b"SSH-2.0-OpenSSH_9.9\r\n")
                connection.shutdown(socket.SHUT_WR)
                while connection.recv(65536):  # closing with unread data would reset the connection
                    pass

        thread = threading.Thread(target=answer)
        thread.start()
        with pytest.raises(DeliveryError, match="BadStatusLine") as e:
            sender(f"http://127.0.0.1:{listening.getsockname()[1]}").send(ALERT, None)
        thread.join()
    assert e.value.retry


def test_an_unreachable_server_is_retried_and_its_address_stays_out_of_the_error():
    with pytest.raises(DeliveryError) as e:
        sender("http://127.0.0.1:9", path="/private-topic-name").send(ALERT, None)
    assert e.value.retry and "private-topic-name" not in str(e.value)
