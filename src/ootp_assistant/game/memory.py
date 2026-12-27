"""게임 메모리의 숫자, 문자열, 목록을 해석한다. 읽기만 한다."""
import struct
from collections.abc import Callable

LOW, HIGH = 0x10000, 0x7FFFFFFFFFFF
PAGE = 4096


def decode_text(raw: bytes) -> str:
    """일반 문자열과 게임의 '\\x01<16진수,...>\\x01' 표기를 푼다."""
    raw = raw.split(b"\0", 1)[0]
    if b"\1" not in raw:
        try:
            return raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            return raw.decode("cp1252", "ignore").strip()
    out = []
    for i, part in enumerate(raw.split(b"\1")):
        if i % 2 == 0:
            out.append(part.decode("ascii", "ignore"))
            continue
        for token in part.split(b","):
            try:
                out.append(chr(int(token, 16)))
            except (ValueError, OverflowError):
                pass
    return "".join(out).strip()


class Memory:
    def __init__(self, read: Callable[[int, int], bytes | None],
                 alive: Callable[[], bool] = lambda: True, close: Callable[[], None] = lambda: None):
        self._read = read
        self.alive = alive
        self.close = close
        self.slots: dict[int, int] = {}  # 실행 파일 시작 주소 → 게임 DB 포인터가 있는 위치

    def read(self, addr: int, size: int) -> bytes | None:
        return self._read(addr, size) if LOW <= addr <= HIGH else None

    def number(self, addr: int, fmt: str) -> int:
        raw = self.read(addr, struct.calcsize("<" + fmt))
        return struct.unpack("<" + fmt, raw)[0] if raw else 0

    def text(self, addr: int, limit: int = 160) -> str:
        raw = b""
        while len(raw) < limit and b"\0" not in raw:  # 읽을 수 없는 다음 페이지를 건드리지 않는다
            here = addr + len(raw)
            chunk = self.read(here, min(limit - len(raw), PAGE - here % PAGE))
            if not chunk:
                break
            raw += chunk
        return decode_text(raw)

    def string(self, addr: int, limit: int = 160) -> str:
        """게임 문자열 객체를 읽는다."""
        return self.text(self.number(addr + 8, "Q"), limit)

    def vector(self, addr: int, limit: int) -> list[int]:
        head = self.read(addr, 16)
        return self.pointers(head, limit) if head else []

    def pointers(self, head: bytes, limit: int) -> list[int]:
        start, _, count = struct.unpack_from("<QIi", head)
        if not 0 < count <= limit:
            return []
        raw = self.read(start, count * 8)
        return [p for p in struct.unpack("<%dQ" % count, raw) if LOW <= p <= HIGH] if raw else []
