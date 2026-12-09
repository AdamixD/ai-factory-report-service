"""One raw HTTP/1.1 request with exact control of the body framing (core US-26, T-30).

Managed by ai-factory-core (stack package `fastapi`): do not edit. An HTTP client library sets
`Content-Length` itself and sends a body without waiting; this probe sends a declared length or
a chunked body as asked, so `tests/test_serve.py` and `scripts/image_smoke.py` see what the
production server answers to a body over the application's limit. `free_port()` is the one way
those and `tests/test_readiness.py` pick a port nothing listens on (core #371 R3-1).

A request with a body sends `Expect: 100-continue` and the body only after `100 Continue`: a
server that answers at once (a 413 for a declared length) never races a reset with the upload.
While it sends, the probe stops at the first byte of an answer and reads it.
"""

from __future__ import annotations

import json
import select
import socket
from collections.abc import Iterator
from dataclasses import dataclass

CHUNK = 64 * 1024


def free_port(host: str = "127.0.0.1") -> int:
    """A TCP port of `host` that nothing listens on right now."""
    with socket.socket() as probe:
        probe.bind((host, 0))
        return int(probe.getsockname()[1])


class ProbeError(Exception):
    """The server closed the connection or answered something that is not HTTP/1.1."""


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]  # lower-case names; a repeated header keeps its last value
    body: bytes

    @property
    def media_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip()

    def json(self) -> object:
        return json.loads(self.body)


class _Reader:
    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.buffer = bytearray()

    def _fill(self) -> bool:
        data = self.sock.recv(CHUNK)
        self.buffer += data
        return bool(data)

    def line(self) -> bytes:
        while (end := self.buffer.find(b"\r\n")) < 0:
            if not self._fill():
                raise ProbeError("the connection closed before the end of a line")
        line = bytes(self.buffer[:end])
        del self.buffer[: end + 2]
        return line

    def exact(self, size: int) -> bytes:
        while len(self.buffer) < size:
            if not self._fill():
                raise ProbeError("the connection closed before the end of the body")
        data = bytes(self.buffer[:size])
        del self.buffer[:size]
        return data

    def rest(self) -> bytes:
        while self._fill():
            pass
        data = bytes(self.buffer)
        self.buffer.clear()
        return data


def _head(reader: _Reader) -> tuple[int, dict[str, str]]:
    status_line = reader.line().decode("latin-1")
    parts = status_line.split(" ", 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/1.") or not parts[1].isdigit():
        raise ProbeError(f"not an HTTP/1.1 status line: {status_line!r}")
    headers: dict[str, str] = {}
    while line := reader.line():
        name, _, value = line.decode("latin-1").partition(":")
        headers[name.strip().lower()] = value.strip()
    return int(parts[1]), headers


def _body(reader: _Reader, method: str, status: int, headers: dict[str, str]) -> bytes:
    if method == "HEAD" or status in {204, 304}:
        return b""
    if "chunked" in headers.get("transfer-encoding", "").lower():
        parts: list[bytes] = []
        while size := int(reader.line().split(b";")[0], 16):
            parts.append(reader.exact(size))
            reader.line()
        while reader.line():  # trailers
            pass
        return b"".join(parts)
    if "content-length" in headers:
        return reader.exact(int(headers["content-length"]))
    return reader.rest()


def _final(reader: _Reader, method: str) -> Response:
    """The next final answer; interim (1xx) answers are skipped."""
    while True:
        status, headers = _head(reader)
        if status >= 200:
            return Response(status, headers, _body(reader, method, status, headers))


def _pieces(size: int, chunked: bool) -> Iterator[bytes]:
    for start in range(0, size, CHUNK):
        data = b"a" * min(CHUNK, size - start)
        yield f"{len(data):x}\r\n".encode() + data + b"\r\n" if chunked else data
    if chunked:
        yield b"0\r\n\r\n"


def _answered(sock: socket.socket, reader: _Reader) -> bool:
    readable, _, _ = select.select([sock], [], [], 0)
    return bool(readable or reader.buffer)


def request(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    size: int = 0,
    chunked: bool = False,
    timeout: float = 30.0,
) -> Response:
    """Send `method path` with a body of `size` bytes, declared or chunked, and return the answer."""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        reader = _Reader(sock)
        with_body = chunked or size > 0
        head = [f"{method} {path} HTTP/1.1", f"Host: {host}:{port}", "Content-Type: application/octet-stream"]
        head.append("Transfer-Encoding: chunked" if chunked else f"Content-Length: {size}")
        if with_body:
            head.append("Expect: 100-continue")
        sock.sendall(("\r\n".join(head) + "\r\n\r\n").encode("latin-1"))
        if not with_body:
            return _final(reader, method)
        status, headers = _head(reader)
        if status >= 200:
            return Response(status, headers, _body(reader, method, status, headers))
        if status != 100:
            raise ProbeError(f"expected 100 Continue or a final answer, got {status}")
        try:
            for piece in _pieces(size, chunked):
                if _answered(sock, reader):
                    break
                sock.sendall(piece)
        except ConnectionError:  # a broken pipe or a reset
            pass  # the server answered and closed: its answer is in the receive buffer
        return _final(reader, method)
