"""실제 게임 대신 쓰는 가짜 메모리. 위치 값은 layout을 그대로 따른다."""
import struct

from ootp_assistant.game import layout as L
from ootp_assistant.game.memory import Memory

BASE = 0x140000000


def ko(text):
    return b"\1" + b",".join(b"%x" % ord(c) for c in text) + b"\1"


def bat(year, team, league, split=1, **values):
    return (L.BATTING, year, team, league, split, values)


def pit(year, team, league, split=1, **values):
    return (L.PITCHING, year, team, league, split, values)


class FakeGame:
    def __init__(self):
        self.date = (2026, 4, 17)
        self.save_path = r"C:\saves\KBO.lg" + "\\news"
        self.league_path = ""
        self.stray_strings = []
        self.leagues, self.teams, self.players = [], [], []
        self.manager = 1
        self.has_database = True
        self.change_date = False
        self.running = True
        self.add_league(221, "KBO 리그", "KBO")
        self.add_league(222, "한국 퓨처스 리그", "KFL")
        self.add_team(1, "KIA", 221)
        self.add_team(2, "함평", 222, parent=1)
        for i in range(29):
            self.add_player(100 + i, 1, 7, "선수", "%d" % i, active=1)

    def add_league(self, id, name, abbr):
        self.leagues.append((id, name, abbr))

    def add_team(self, id, city, league, parent=0):
        self.teams.append((id, city, league, parent))

    def set_manager(self, team):
        self.manager = team

    def add_player(self, id, team, position, last, first, *, active=0, injured=0, retired=0, stats=()):
        self.players.append(dict(id=id, team=team, position=position, last=last, first=first,
                                 active=active, injured=injured, retired=retired, stats=stats))

    def break_with(self, how):
        if how == "no_kbo_team":
            self.leagues[0] = (221, "Major League", "MLB")
        elif how == "active_19":
            del self.players[:10]
        elif how == "active_36":
            for i in range(7):
                self.add_player(200 + i, 1, 7, "추가", "%d" % i, active=1)
        elif how == "names_11_percent_empty":
            for p in self.players[:4]:
                p["last"] = p["first"] = ""
        elif how == "hits_over_at_bats":
            self.players[0]["stats"] = [bat(2026, 1, 221, pa=10, ab=8, h=9)]
        elif how == "no_database":
            self.has_database = False
        elif how == "date_changes_while_reading":
            self.change_date = True
        else:
            raise ValueError(how)

    # --- 메모리 만들기 ---
    def _alloc(self, size):
        at = self._next
        self._next += (size + 15) // 16 * 16
        assert self._next <= len(self._m)
        return BASE + at

    def _put(self, addr, fmt, *values):
        struct.pack_into("<" + fmt, self._m, addr - BASE, *values)

    def _raw(self, data):
        addr = self._alloc(len(data) + 1)
        self._m[addr - BASE:addr - BASE + len(data)] = data
        return addr

    def _string(self, addr, text):
        if text:
            self._put(addr + 8, "Q", self._raw(text.encode() if text.isascii() else ko(text)))

    def _vector(self, addr, pointers):
        start = self._alloc(8 * max(1, len(pointers)))
        self._put(start, "%dQ" % len(pointers), *pointers)
        self._put(addr, "Q", start)
        self._put(addr + 12, "i", len(pointers))

    def _name(self, text):
        addr = self._alloc(0x40)
        if text:
            self._put(addr + 0x30, "Q", self._raw(ko(text)))
        return addr

    def _league(self, id, name, abbr):
        a = self._alloc(0x4CD0)
        self._string(a + L.LEAGUE_NAME, name)
        self._string(a + L.LEAGUE_ABBR, abbr)
        self._string(a + L.LEAGUE_STATS_PATH, self.league_path)
        self._put(a + L.LEAGUE_ID, "I", id)
        return a

    def _team(self, id, city, league, parent):
        a = self._alloc(0x4460)
        self._string(a + L.TEAM_CITY, city)
        self._put(a + L.TEAM_LEAGUE, "I", league)
        self._put(a + L.TEAM_PARENT, "I", parent)
        self._put(a + L.TEAM_ID, "I", id)
        return a

    def _stat(self, fields, year, team, league, split, values):
        a = self._alloc(0x80)
        self._put(a + L.STAT_YEAR, "h", year)
        self._put(a + L.STAT_TEAM, "I", team)
        self._put(a + L.STAT_LEAGUE, "I", league)
        self._put(a + L.STAT_SPLIT, "B", split)
        for key, value in values.items():
            offset, fmt = fields[key]
            self._put(a + offset, fmt, value)
        return a

    def _player(self, p):
        a = self._alloc(L.PLAYER_BYTES)
        self._put(a + L.PLAYER_FIRST_NAME, "Q", self._name(p["first"]))
        self._put(a + L.PLAYER_LAST_NAME, "Q", self._name(p["last"]))
        self._put(a + L.PLAYER_RETIRED, "B", p["retired"])
        self._put(a + L.PLAYER_TEAM, "I", p["team"])
        self._put(a + L.PLAYER_AGE, "H", 25)
        self._put(a + L.PLAYER_ID, "I", p["id"])
        self._put(a + L.PLAYER_ACTIVE, "B", p["active"])
        self._put(a + L.PLAYER_INJURED_LIST, "B", p["injured"])
        self._put(a + L.PLAYER_POSITION, "B", p["position"])
        for fields, where in ((L.BATTING, L.PLAYER_BATTING), (L.PITCHING, L.PLAYER_PITCHING)):
            self._vector(a + where, [self._stat(*s) for s in p["stats"] if s[0] is fields])
        return a

    def build(self):
        self._m = bytearray(4 << 20)
        self._next = 0x10000
        db, world, manager = self._alloc(0x1A80), self._alloc(0x300), self._alloc(0x70)
        year, month, day = self.date
        date_at = world + L.WORLD_DATE
        self._put(date_at, "HBB", year, day, month)
        self._put(db + L.DB_WORLD, "Q", world)
        self._string(db + L.DB_SAVE_PATH, self.save_path)
        for i, text in enumerate(self.stray_strings):
            self._put(world + 0x100 + 8 * i, "Q", self._raw(text.encode()))
        self._vector(world + L.WORLD_LEAGUES, [self._league(*x) for x in self.leagues])
        self._vector(db + L.DB_TEAMS, [self._team(*x) for x in self.teams])
        self._put(manager + L.MANAGER_TEAM, "I", self.manager)
        self._vector(db + L.DB_MANAGERS, [manager])
        players = [self._player(p) for p in self.players]
        self._vector(db + L.DB_PLAYERS, players)

        self._m[:2] = b"MZ"
        pe = BASE + 0x80
        self._put(BASE + 0x3C, "I", 0x80)
        self._put(pe + 6, "H", 1)
        self._put(pe + 20, "H", 0xF0)
        section = pe + 24 + 0xF0
        self._put(section + 8, "II", 0x1000, 0x1000)
        self._put(section + 36, "I", 0xC0000040)
        self._db, self._world = db, world
        if self.has_database:
            self._put(BASE + 0x1000 + 0x88, "Q", db)

        memory = self._m

        def read(addr, size):
            at = addr - BASE
            if not self.running or at < 0 or at + size > len(memory):
                return None
            if self.change_date and addr == players[-1]:
                self._put(date_at + 2, "B", day + 1)
            return bytes(memory[at:at + size])

        return Memory(read, alive=lambda: self.running), BASE

    def reload(self, date):
        """실행 중인 게임이 다른 세이브를 새 객체로 불러온 것처럼 바꾼다. 이전 객체는 그대로 남는다."""
        def copy(addr, size):
            new = self._alloc(size)
            self._m[new - BASE:new - BASE + size] = self._m[addr - BASE:addr - BASE + size]
            return new
        db, world = copy(self._db, 0x1A80), copy(self._world, 0x300)
        year, month, day = date
        self._put(world + L.WORLD_DATE, "HBB", year, day, month)
        self._put(db + L.DB_WORLD, "Q", world)
        self._put(BASE + 0x1000 + 0x88, "Q", db)
