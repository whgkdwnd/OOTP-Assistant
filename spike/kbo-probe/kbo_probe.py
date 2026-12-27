"""버릴 용도의 확인 스크립트: OOTP27 KBO 세이브의 1군/2군 성적을 Export 없이 읽는다.

- 게임 프로세스를 읽기 권한으로만 연다. 메모리와 세이브 파일에 쓰지 않는다.
- 네트워크를 쓰지 않는다. 결과는 화면과 kbo_probe_result.txt에만 남긴다.
- 표준 라이브러리만 사용한다 (Windows 64비트 Python 3.8+).
"""
import ctypes
import os
import struct
import sys
import traceback

LOW, HIGH = 0x10000, 0x7FFFFFFFFFFF
POSITIONS = {1: "P", 2: "C", 3: "1B", 4: "2B", 5: "3B", 6: "SS", 7: "LF", 8: "CF", 9: "RF", 10: "DH"}

# OOTP 27 메모리 배치. 게임 패치로 바뀔 수 있어 이 확인의 핵심 대상이다.
DB_PLAYERS, DB_TEAMS, DB_MANAGERS, DB_WORLD = 0x30, 0x90, 0xF0, 0x2D8
WORLD_DATE, WORLD_LEAGUES = 0x1B8, 0x1F0
LEAGUE_NAME, LEAGUE_ABBR, LEAGUE_LEVEL, LEAGUE_ID = 0x40, 0x58, 0x44FA, 0x4CC8
TEAM_CITY, TEAM_NICK, TEAM_LEAGUE, TEAM_PARENT, TEAM_DELETED, TEAM_ID = 0x10, 0x40, 0x120, 0x130, 0xC58, 0x4450
MANAGER_TEAM, MANAGER_TEAM_ALT = 0x58, 0x60
P_FIRST, P_LAST, P_RETIRED, P_TEAM, P_ORG, P_AGE, P_ID = 0x08, 0x10, 0x40, 0x58, 0x60, 0x7C, 0xB4
P_ACTIVE, P_DL, P_BATTING, P_PITCHING = 0x839, 0x83B, 0x1310, 0x1410
P_POSITION = 0xC78


class ProbeError(Exception):
    pass


def decode_text(raw):
    """일반 문자열과 게임의 '\\x01<16진수,...>\\x01' 한글 표기를 푼다."""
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
    """read(addr, size) -> bytes 또는 None 위에 얹은 해석기."""

    def __init__(self, read):
        self._read = read

    def read(self, addr, size):
        return self._read(addr, size) if LOW <= addr <= HIGH else None

    def num(self, addr, fmt):
        raw = self.read(addr, struct.calcsize("<" + fmt))
        return struct.unpack("<" + fmt, raw)[0] if raw else 0

    def text_at(self, ptr, limit=160):
        raw = b""
        while len(raw) < limit and b"\0" not in raw:  # 페이지 경계를 넘지 않게 나눠 읽는다
            here = ptr + len(raw)
            chunk = self.read(here, min(limit - len(raw), 4096 - (here & 0xFFF)))
            if not chunk:
                break
            raw += chunk
        return decode_text(raw)

    def string(self, addr):
        return self.text_at(self.num(addr + 8, "Q"))

    def pointers(self, addr, limit):
        start, count = self.num(addr, "Q"), self.num(addr + 0x0C, "i")
        if not 0 < count <= limit:
            return []
        raw = self.read(start, count * 8)
        return [p for p in struct.unpack("<%dQ" % count, raw) if LOW <= p <= HIGH] if raw else []

    def name(self, ptr):
        return self.text_at(self.num(ptr + 0x30, "Q")) or self.text_at(self.num(ptr + 0x18, "Q"))


def game_date(mem, db):
    raw = mem.read(mem.num(db + DB_WORLD, "Q") + WORLD_DATE, 4)
    if not raw:
        return None
    year, day, month = struct.unpack("<HBB", raw)
    return (year, month, day) if 1850 <= year <= 2200 and 1 <= month <= 12 and 1 <= day <= 31 else None


def is_database(mem, db):
    head = mem.read(db, 0x2E0)
    if not head:
        return False
    players, teams = struct.unpack_from("<i", head, DB_PLAYERS + 12)[0], struct.unpack_from("<i", head, DB_TEAMS + 12)[0]
    if not (10 <= players <= 500000 and 2 <= teams <= 25000) or not game_date(mem, db):
        return False
    team_list = mem.pointers(db + DB_TEAMS, 25000)[:20]
    good = [t for t in team_list if 0 < mem.num(t + TEAM_ID, "I") < 200000 and 0 < mem.num(t + TEAM_LEAGUE, "I") < 200000]
    return len(good) >= 2 and any(mem.string(t + TEAM_CITY) for t in good)


def find_database(mem, base):
    """실행 파일의 쓰기 가능한 데이터 영역에서 게임 DB를 가리키는 포인터를 찾는다."""
    if mem.read(base, 2) != b"MZ":
        raise ProbeError("게임 실행 파일의 시작 위치를 읽지 못했습니다.")
    pe = base + mem.num(base + 0x3C, "I")
    table = pe + 24 + mem.num(pe + 20, "H")
    seen = set()
    for i in range(mem.num(pe + 6, "H")):
        size, offset = mem.num(table + i * 40 + 8, "I"), mem.num(table + i * 40 + 12, "I")
        flags = mem.num(table + i * 40 + 36, "I")
        if not flags & 0x80000000 or flags & 0x20000000 or size > 64 << 20:
            continue
        for at in range(0, size, 4096):
            raw = mem.read(base + offset + at, min(4096, size - at))
            if not raw:
                continue
            for (ptr,) in struct.iter_unpack("<Q", raw[: len(raw) // 8 * 8]):
                if LOW <= ptr <= HIGH and ptr % 8 == 0 and ptr not in seen:
                    seen.add(ptr)
                    if is_database(mem, ptr):
                        return ptr
    raise ProbeError("게임 데이터 위치를 찾지 못했습니다. 세이브를 불러왔는지 확인하세요. 불러온 상태라면 패치로 배치가 바뀌었을 수 있습니다.")


BAT = {"ab": (0x34, "H"), "h": (0x36, "H"), "k": (0x38, "H"), "pa": (0x3A, "H"), "bb": (0x42, "H"),
       "d": (0x4A, "B"), "t": (0x4B, "B"), "hr": (0x4C, "B"), "sf": (0x51, "B"), "hp": (0x52, "B")}
PIT = {"ip": (0x34, "H"), "ha": (0x3A, "H"), "k": (0x3C, "H"), "bb": (0x42, "H"), "er": (0x46, "H"),
       "third": (0x4E, "B"), "g": (0x4F, "B"), "gs": (0x50, "B")}


def season_stats(mem, addr, fields, year):
    """{리그 ID: 합계}. 여러 팀 기록이 있으면 중복되는 합산 행(team 0)은 뺀다."""
    by_league = {}
    for ptr in mem.pointers(addr, 400):
        raw = mem.read(ptr, 0x60)
        # split 1 = 정규시즌 전체
        if not raw or struct.unpack_from("<h", raw, 0x20)[0] != year or raw[0x31] != 1:
            continue
        team, league = struct.unpack_from("<I", raw, 0x24)[0], struct.unpack_from("<I", raw, 0x2C)[0]
        row = {k: struct.unpack_from("<" + f, raw, o)[0] for k, (o, f) in fields.items()}
        by_league.setdefault(league, []).append((team, row))
    out = {}
    for league, rows in by_league.items():
        use = [r for team, r in rows if team] or [r for _, r in rows]
        out[league] = {k: sum(r[k] for r in use) for k in fields}
    return out


def bat_line(s):
    on_base = s["ab"] + s["bb"] + s["hp"] + s["sf"]
    if not s["ab"] or not on_base:
        return "%d타석" % s["pa"]
    avg = s["h"] / s["ab"]
    obp = (s["h"] + s["bb"] + s["hp"]) / on_base
    slg = (s["h"] + s["d"] + 2 * s["t"] + 3 * s["hr"]) / s["ab"]
    return "%d타석 %.3f/%.3f/%.3f OPS %.3f HR %d BB %d K %d" % (s["pa"], avg, obp, slg, obp + slg, s["hr"], s["bb"], s["k"])


def pit_line(s):
    outs = s["ip"] * 3 + (s["third"] if s["third"] < 3 else 0)
    era = "%.2f" % (s["er"] * 27 / outs) if outs else "-"
    whip = "%.2f" % ((s["bb"] + s["ha"]) * 3 / outs) if outs else "-"
    return "%d경기(%d선발) %d.%d이닝 ERA %s WHIP %s BB %d K %d" % (
        s["g"], s["gs"], outs // 3, outs % 3, era, whip, s["bb"], s["k"])


def report(mem, db):
    lines = []
    date = game_date(mem, db)
    year = date[0]
    lines.append("게임 날짜: %d-%02d-%02d" % date)

    leagues = {}
    for ptr in mem.pointers(mem.num(db + DB_WORLD, "Q") + WORLD_LEAGUES, 250):
        lid = mem.num(ptr + LEAGUE_ID, "I")
        leagues[lid] = "%s (%s)" % (mem.string(ptr + LEAGUE_NAME), mem.string(ptr + LEAGUE_ABBR))
        lines.append("  리그 %d: %s, 레벨 %d" % (lid, leagues[lid], mem.num(ptr + LEAGUE_LEVEL, "B")))

    teams = {}
    for ptr in mem.pointers(db + DB_TEAMS, 25000):
        if not mem.num(ptr + TEAM_DELETED, "B"):
            label = ("%s %s" % (mem.string(ptr + TEAM_CITY), mem.string(ptr + TEAM_NICK))).strip()
            teams[mem.num(ptr + TEAM_ID, "I")] = (label, mem.num(ptr + TEAM_LEAGUE, "I"), mem.num(ptr + TEAM_PARENT, "I"))

    mine = []
    for ptr in mem.pointers(db + DB_MANAGERS, 64):
        tid = mem.num(ptr + MANAGER_TEAM, "I") or mem.num(ptr + MANAGER_TEAM_ALT, "I")
        if tid in teams and tid not in mine:
            mine.append(tid)
    if not mine:
        raise ProbeError("내가 맡은 팀을 찾지 못했습니다.\n" + "\n".join(lines))

    players = mem.pointers(db + DB_PLAYERS, 500000)
    lines.append("전체 선수 객체: %d명" % len(players))
    for tid in mine:
        farms = [t for t, info in teams.items() if info[2] == tid and t != tid]
        groups = {t: [] for t in [tid] + farms}
        elsewhere = 0
        for ptr in players:
            team = mem.num(ptr + P_TEAM, "I")
            if team not in groups:
                elsewhere += mem.num(ptr + P_ORG, "I") == tid and not mem.num(ptr + P_RETIRED, "B")
                continue
            if mem.num(ptr + P_RETIRED, "B"):
                continue
            pos = mem.num(ptr + P_POSITION, "B")
            name = "%s %s" % (mem.name(mem.num(ptr + P_LAST, "Q")), mem.name(mem.num(ptr + P_FIRST, "Q")))
            if pos == 1:
                stats, fmt = season_stats(mem, ptr + P_PITCHING, PIT, year), pit_line
            else:
                stats, fmt = season_stats(mem, ptr + P_BATTING, BAT, year), bat_line
            groups[team].append((pos, name.strip(), mem.num(ptr + P_ID, "I"), mem.num(ptr + P_AGE, "H"),
                                 mem.num(ptr + P_ACTIVE, "B"), mem.num(ptr + P_DL, "B"), stats, fmt))
        for team, members in groups.items():
            label, lid, _ = teams[team]
            lines += ["", "=" * 70, "[%s] %s | %s | %d명, 활성 표시 %d명" % (
                "1군(상위팀)" if team == tid else "산하팀", label, leagues.get(lid, "리그 %d" % lid),
                len(members), sum(1 for m in members if m[4]))]
            for pos, name, pid, age, active, dl, stats, fmt in sorted(members, key=lambda m: m[:3]):
                lines.append("%-3s %s (%d세, ID %d)%s%s" % (
                    POSITIONS.get(pos, "?"), name or "이름 못 읽음", age, pid,
                    " [활성]" if active else "", " [부상명단]" if dl else ""))
                for league, s in stats.items():
                    lines.append("      %s: %s" % (leagues.get(league, "리그 %d" % league), fmt(s)))
                if not stats:
                    lines.append("      올 시즌 기록 없음")
        if not farms:
            lines.append("\n주의: 산하(2군) 팀을 찾지 못했습니다.")
        lines.append("\n같은 구단 소속이지만 위 팀들에 없는 선수: %d명" % elsewhere)
    return "\n".join(lines)


def open_game():
    """실행 중인 ootp27*.exe를 읽기 권한으로만 연다. (read 함수, 실행 파일 시작 주소) 반환."""
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t),
                    ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD), ("pri", w.LONG),
                    ("flags", w.DWORD), ("exe", w.WCHAR * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = w.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.CloseHandle.argtypes = [w.HANDLE]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
    k.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    psapi.EnumProcessModules.argtypes = [w.HANDLE, ctypes.POINTER(ctypes.c_void_p), w.DWORD, ctypes.POINTER(w.DWORD)]

    snap, entry, pid = k.CreateToolhelp32Snapshot(2, 0), Entry(), 0
    if snap == ctypes.c_void_p(-1).value:
        raise ProbeError("실행 중인 프로그램 목록을 읽지 못했습니다.")
    entry.dwSize = ctypes.sizeof(Entry)
    more = k.Process32FirstW(snap, ctypes.byref(entry))
    while more:
        exe = entry.exe.lower()
        if exe.startswith("ootp27") and exe.endswith(".exe"):
            pid = entry.pid
            break
        more = k.Process32NextW(snap, ctypes.byref(entry))
    k.CloseHandle(snap)
    if not pid:
        raise ProbeError("OOTP 27이 실행 중이 아닙니다. 게임에서 KBO 세이브를 연 뒤 다시 실행하세요.")

    handle = k.OpenProcess(0x0010 | 0x0400, False, pid)  # VM_READ | QUERY_INFORMATION
    if not handle:
        code = ctypes.get_last_error()
        raise ProbeError("게임을 읽을 권한이 없습니다. 게임이 관리자 권한이면 이 파일도 관리자 권한으로 실행하세요."
                         if code == 5 else "게임을 열지 못했습니다 (오류 %d)." % code)
    base, needed = ctypes.c_void_p(), w.DWORD()
    if not psapi.EnumProcessModules(handle, ctypes.byref(base), ctypes.sizeof(base), ctypes.byref(needed)):
        raise ProbeError("게임 시작 위치를 찾지 못했습니다 (오류 %d)." % ctypes.get_last_error())

    def read(addr, size):
        buf, got = ctypes.create_string_buffer(size), ctypes.c_size_t()
        ok = k.ReadProcessMemory(handle, addr, buf, size, ctypes.byref(got))
        return buf.raw if ok and got.value == size else None

    return read, base.value


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if os.name != "nt" or struct.calcsize("P") != 8:
        print("Windows용 64비트 Python에서 실행해야 합니다.")
        return 1
    try:
        read, base = open_game()
        mem = Memory(read)
        print("게임 데이터를 찾는 중입니다...")
        text, code = report(mem, find_database(mem, base)), 0
    except ProbeError as err:
        text, code = "실패: %s" % err, 1
    except Exception:
        text, code = "예상하지 못한 오류:\n" + traceback.format_exc(), 1
    print(text)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kbo_probe_result.txt"), "w", encoding="utf-8-sig") as f:
        f.write(text + "\n")
    print("\n결과 저장: kbo_probe_result.txt")
    return code


if __name__ == "__main__":
    sys.exit(main())
