"""OOTP 27 메모리 배치. 게임 패치로 깨지면 이 파일만 고친다.

실제 KBO 세이브(2026-12)에서 확인한 값이다. 단, DB_SAVE_PATH와 LEAGUE_STATS_PATH는
그 세이브에서 비어 있었다.
"""

DB_PLAYERS = 0x30
DB_TEAMS = 0x90
DB_MANAGERS = 0xF0
DB_WORLD = 0x2D8
DB_SAVE_PATH = 0x1A58
DB_BYTES = 0x2200

WORLD_DATE = 0x1B8  # uint16 연, uint8 일, uint8 월
WORLD_LEAGUES = 0x1F0
WORLD_BYTES = 0x600

LEAGUE_NAME = 0x40
LEAGUE_ABBR = 0x58
LEAGUE_STATS_PATH = 0x4530
LEAGUE_ID = 0x4CC8

TEAM_CITY = 0x10
TEAM_NICKNAME = 0x40
TEAM_LEAGUE = 0x120
TEAM_PARENT = 0x130
TEAM_DELETED = 0xC58
TEAM_ID = 0x4450

MANAGER_TEAM = 0x58
MANAGER_TEAM_ALT = 0x60

PLAYER_FIRST_NAME = 0x08
PLAYER_LAST_NAME = 0x10
PLAYER_RETIRED = 0x40
PLAYER_TEAM = 0x58
PLAYER_AGE = 0x7C
PLAYER_ID = 0xB4
PLAYER_ACTIVE = 0x839
PLAYER_INJURED_LIST = 0x83B
PLAYER_POSITION = 0xC78
PLAYER_BATTING = 0x1310
PLAYER_PITCHING = 0x1410
PLAYER_BATS = 0x7E  # 1 우, 2 좌, 3 양. 다음 바이트가 던지는 손
PLAYER_FIELDING = 0x14D0
PLAYER_BYTES = 0x14E0

NAME_LOCAL = 0x30
NAME_ENGLISH = 0x18

STAT_YEAR = 0x20
STAT_TEAM = 0x24
STAT_LEAGUE = 0x2C
STAT_SPLIT = 0x31
STAT_BYTES = 0x60
REGULAR_SEASON, VS_LEFT, VS_RIGHT = 1, 2, 3  # 2와 3을 더하면 1과 같다

BATTING = {
    "ab": (0x34, "H"), "h": (0x36, "H"), "k": (0x38, "H"), "pa": (0x3A, "H"), "bb": (0x42, "H"),
    "d": (0x4A, "B"), "t": (0x4B, "B"), "hr": (0x4C, "B"), "sf": (0x51, "B"), "hp": (0x52, "B"),
    "sb": (0x44, "H"), "cs": (0x4D, "B"), "gdp": (0x4F, "B"),
}
# 이닝은 정수 부분(ip)과 남은 아웃(third)으로 나뉘어 있다.
PITCHING = {
    "ip": (0x34, "H"), "ha": (0x3A, "H"), "k": (0x3C, "H"), "bb": (0x42, "H"), "er": (0x46, "H"),
    "third": (0x4E, "B"), "g": (0x4F, "B"), "gs": (0x50, "B"),
}

# --- 아래는 KBO 세이브(2026-04-18)의 읽기 확인 파일로 확인했다. 도루와 병살은 사용자가 게임 화면과 비교했다. ---
BAT_RUNS, BAT_SB, BAT_GAMES, BAT_CS, BAT_IBB = 0x3E, 0x44, 0x46, 0x4D, 0x4E
BAT_UNKNOWN = {0x3C: "H", 0x48: "H", 0x4F: "B", 0x50: "B", 0x53: "B"}  # 4F는 병살, 50은 희생번트, 3C는 상대한 공, 48은 선발로 보인다
FIELD_TEAM, FIELD_LEAGUE, FIELD_SPLIT, FIELD_POSITION = 0x24, 0x28, 0x2D, 0x2E
FIELD_GAMES, FIELD_STARTS, FIELD_BYTES = 0x3A, 0x3C, 0x4C

TEAM_SCOUT_REPORTS = 0x3C08  # 선수 ID → 우리 스카우트 보고서 (std::map)
REPORT_PLAYER = 0x08
REPORT_BATTING = 0x14  # 컨택, 파워, 갭, 선구안, 삼진 회피, BABIP (각 uint16)
REPORT_PITCHING = 0x30  # 구위, 제구, 피홈런 억제, BABIP 억제 (각 uint16)
REPORT_STAMINA = 0x8A  # 스태미나, 구속
REPORT_FIELDING = 0x48  # 내야 범위·실책·어깨·병살, 외야 범위·실책·어깨, 포수 어깨·블로킹·프레이밍
REPORT_RUNNING = 0x52  # 스피드, 도루 능력, 도루 시도, 주루
REPORT_BY_POSITION = 0xA5  # + 포지션 번호
REPORT_BYTES = 0xD0
