# KBO 엔트리 점검 오버레이 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** OOTP27 KBO 플레이 중 F2를 누르면 성적 기반 1군·2군 교체 추천을 게임 위에 보여주는 Windows 앱을 만든다.

**Architecture:** `reader`가 게임 메모리를 읽어 변경 불가능한 `Snapshot`을 만들고, `store`가 날짜별로 저장하며, 순수 함수 `recommend`가 추천을 계산한다. PySide6 창은 별도 스레드가 보낸 결과만 그린다. Windows 전용 호출은 `game/process.py`와 `ui/hotkey.py`에만 둔다.

**Tech Stack:** Python 3.12, PySide6, SQLite, pytest, uv, PyInstaller, GitHub Actions

**Spec:** `docs/superpowers/specs/2026-12-27-kbo-entry-overlay-design.md`

## Global Constraints

- 작업 브랜치는 `main`에서 만든 `feat/entry-overlay`. `main`에 직접 커밋하지 않는다.
- 게임은 `PROCESS_VM_READ | PROCESS_QUERY_INFORMATION`으로만 연다. 메모리와 세이브에 쓰지 않는다.
- 네트워크를 쓰지 않는다.
- 펨코 프로그램 코드를 복사하지 않는다. 위치 값은 `spike/kbo-memory-probe` 브랜치의 `kbo_probe.py`를 참고한다.
- 추천 숫자는 `Rules`에만 둔다: 표본 보정 100타석/30이닝, 2군 할인 0.85/1.15, 추천 차이 .040/0.50, 최소 20타석/5이닝, 최근 14일, 최대 5건.
- 최근 성적은 추천 여부와 순서를 바꾸지 않는다.
- 화면 문구는 한국어로 쓴다. 이상한 데이터에서는 추천을 숨긴다.

## Review Focus

1. 시즌이 바뀐 뒤 첫 실행: 작년 누적값과 빼서 음수 최근 성적이 나오면 안 된다 → Task 3
2. 이전 날짜의 세이브를 다시 불러옴: 미래 저장값이 최근 성적에 섞이면 안 된다 → Task 3
3. 0이닝 투수, 0타석 타자: 나눗셈 오류 없이 추천에서 빠져야 한다 → Task 4
4. 개막 전이라 리그 기록이 없음: 오류 대신 추천 없음이 나와야 한다 → Task 4
5. 창을 연 채 게임이 종료됨: 오래된 추천을 최신처럼 보여주면 안 된다 → Task 5

## File Structure

| 파일 | 책임 |
|---|---|
| `pyproject.toml`, `uv.lock` | 의존성, 실행 명령, pytest 설정 |
| `src/ootp_assistant/models.py` | 공용 데이터 타입 |
| `src/ootp_assistant/config.py` | `Rules`, `Settings`, 설정 파일 읽기 |
| `src/ootp_assistant/game/layout.py` | 메모리 위치 값 |
| `src/ootp_assistant/game/memory.py` | 숫자·문자열·목록 해석 |
| `src/ootp_assistant/game/process.py` | Windows 프로세스 열기 |
| `src/ootp_assistant/game/reader.py` | `Snapshot` 생성과 이상 검사 |
| `src/ootp_assistant/store.py` | 날짜별 저장, 최근 성적 |
| `src/ootp_assistant/recommend.py` | 점수, 짝짓기 |
| `src/ootp_assistant/ui/view.py` | 화면 문구 생성 (Qt 없음) |
| `src/ootp_assistant/ui/hotkey.py` | F2 등록, 앞에 있는 창 확인 |
| `src/ootp_assistant/ui/window.py` | 오버레이 창 |
| `src/ootp_assistant/worker.py`, `app.py` | 주기적 읽기, 트레이, 전체 연결 |
| `tests/fake_game.py` | 가짜 메모리 생성기 |
| `.github/workflows/windows.yml` | Windows 테스트와 배포 폴더 생성 |

---

### Task 1: 게임에서 Snapshot 읽기

**Files:**
- Create: `pyproject.toml`, `models.py`, `game/{layout,memory,process,reader}.py`, `tests/fake_game.py`
- Test: `tests/test_memory.py`, `tests/test_reader.py`

**Interfaces — Produces:**

```python
# models.py: 모두 @dataclass(frozen=True)
class BattingLine:   # pa ab h d t hr bb k hp sf, 기본값 0
    ops: float | None        # property, 분모가 0이면 None
class PitchingLine:  # outs er ha bb k g gs, 기본값 0
    era: float | None        # property, outs == 0이면 None
Line = BattingLine | PitchingLine      # 두 타입 모두 같은 타입끼리 +, - 지원
class Player:
    id: int; name: str; age: int; position: int   # 1=P 2=C ... 9=RF 10=DH
    on_first_team: bool; active: bool; injured: bool
    first: Line | None       # 올해 KBO 정규시즌
    farm: Line | None        # 올해 산하 리그 정규시즌
class LeagueTotals: batting: BattingLine; pitching: PitchingLine
class Snapshot:
    save_key: str; date: datetime.date; team_id: int; team_name: str
    players: tuple[Player, ...]; first_league: LeagueTotals; farm_league: LeagueTotals

# game/reader.py
class GameError(Exception): kind: str; message: str
# kind: not_running | no_save | no_access | not_kbo | layout | busy
def read_snapshot(mem: Memory, base: int) -> Snapshot
def read_date(mem: Memory, base: int) -> datetime.date
# game/process.py
def open_game() -> tuple[Memory, int, int]      # mem, 실행 파일 시작 주소, pid
```

- [ ] **Step 1:** `main`에서 `feat/entry-overlay`를 만들고 `pyproject.toml`을 작성한다. `requires-python = ">=3.12,<3.13"`, 의존성 `PySide6`, 개발 의존성 `pytest`, `pyinstaller`. 실행 명령은 `ootp-assistant = "ootp_assistant.app:main"`.
- [ ] **Step 2:** `tests/fake_game.py`에 `FakeGame`을 만든다. 메서드는 `add_league(id, name, abbr)`, `add_team(id, city, league, parent=0)`, `set_manager(team)`, `add_player(id, team, position, last, first, *, active=0, injured=0, stats=())`, `build() -> tuple[Memory, int]`. 기본 구성은 KBO(221)·KFL(222), KIA(1)·함평(2, parent=1), 활성 선수 29명, 날짜 2026-04-17이다.
- [ ] **Step 3: 실패하는 테스트 작성**

```python
def test_decodes_korean_escape():
    assert decode_text(b"\x01ae40\x01\x00zz") == "김"

def test_reads_both_teams(game):
    s = read_snapshot(*game.build())
    assert (s.date, s.team_id, s.save_key) == (date(2026, 4, 17), 1, r"C:\saves\KBO.lg")
    assert sum(p.active for p in s.players if p.on_first_team) == 29

def test_ignores_other_league_split_year_and_total_row(game):
    # 같은 선수에 KBO 75타석 + 리그 80 19타석 + 작년 기록 + split 2 + team 0 합산 행
    assert by_id(read_snapshot(*game.build()), 3239).first.pa == 75

def test_adds_two_teams_in_same_league(game): ...   # 10타석 + 5타석 == 15

@pytest.mark.parametrize("breakage, kind", [
    ("no_kbo_team", "not_kbo"), ("active_19", "layout"), ("active_36", "layout"),
    ("names_11_percent_empty", "layout"), ("hits_over_at_bats", "layout"),
    ("no_database", "no_save"), ("date_changes_while_reading", "busy")])
def test_refuses_bad_data(game, breakage, kind):
    game.break_with(breakage)
    with pytest.raises(GameError) as e: read_snapshot(*game.build())
    assert e.value.kind == kind
```

- [ ] **Step 4:** `uv run pytest -q` 실행. 예상: import 오류로 실패.
- [ ] **Step 5:** 모듈을 구현한다. 정할 점은 다음과 같다.
  - 세이브 경로는 게임 DB `+0x1A58` 문자열, 없으면 리그 `+0x4530` 문자열에서 `.lg`까지 자른다. 둘 다 없으면 `save_key="unknown"`.
  - 내 팀은 감독 목록에서 약칭이 `KBO`인 리그의 첫 팀이다. 산하팀은 `parent`가 내 팀인 팀이다.
  - 리그 합계는 은퇴하지 않은 전체 선수 기록을 더한다. `players`에는 내 구단 선수만 넣는다.
  - 게임 DB 위치는 찾은 뒤 `(mem, base)`별로 기억하고, 매번 다시 검사한다.
  - 처음과 끝의 날짜가 다르면 `busy`.
- [ ] **Step 6:** `uv run pytest -q` 실행. 예상: 전부 통과.
- [ ] **Step 7:** 커밋 `feat: OOTP27 KBO 엔트리와 성적 읽기`

---

### Task 2: F2 창과 Windows 실행 파일 (위험 확인)

**Files:**
- Create: `ui/hotkey.py`, `ui/window.py`, `app.py`, `.github/workflows/windows.yml`
- Test: `tests/test_hotkey.py`, `tests/test_window.py`

**Interfaces:**
- Consumes: `open_game()`, `read_snapshot()`, `GameError`
- Produces:

```python
# ui/hotkey.py
class FocusHotkey:      # 대상 창이 앞에 있을 때만 등록하고, 벗어나면 해제
    def __init__(self, api: HotkeyApi, vk: int, pids: Callable[[], set[int]], on_press: Callable[[], None])
    def tick(self) -> None                 # 200ms마다 호출
    failed: bool                           # 다른 프로그램이 이미 쓰면 True
class HotkeyApi(Protocol):
    def foreground_pid(self) -> int: ...
    def register(self, vk: int) -> bool: ...
    def unregister(self) -> None: ...
# ui/window.py
class OverlayWindow(QWidget):
    def toggle(self) -> None
    def show_message(self, text: str) -> None
```

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_registers_only_while_target_is_in_front(api):
    hk = FocusHotkey(api, 0x71, lambda: {10}, lambda: None)
    api.front = 99; hk.tick(); assert api.registered is False
    api.front = 10; hk.tick(); assert api.registered is True
    api.front = 99; hk.tick(); assert api.registered is False

def test_reports_conflict(api): ...        # register가 False면 failed is True, 예외 없음
def test_toggle_and_escape(qapp): ...      # toggle로 보이고, ESC로 숨음
```

- [ ] **Step 2:** `QT_QPA_PLATFORM=offscreen uv run pytest -q` 실행. 예상: 새 테스트만 실패.
- [ ] **Step 3:** 구현한다. 창은 테두리 없음, 항상 위, `Tool` 속성으로 게임 창 중앙에 놓는다. 닫으면 게임 창으로 초점을 돌려준다. `RegisterHotKey`와 `WM_HOTKEY`를 쓴다.
- [ ] **Step 4:** 임시 `app.py`는 F2를 누르면 팀명, 날짜, `save_key`, 1군·2군 인원 또는 `GameError.message`를 보여준다.
- [ ] **Step 5:** `windows.yml`은 `windows-latest`에서 pytest를 실행하고, PyInstaller `--onedir --windowed`로 만든 `OOTP-Assistant` 폴더를 artifact로 올린다. `feat/**` push와 수동 실행에서 동작한다.
- [ ] **Step 6:** 테스트 통과를 확인하고 커밋 `feat: F2 오버레이 창과 Windows 빌드`, push 후 Actions 성공을 확인한다.
- [ ] **Step 7: 사용자 확인 (통과 전 Task 5로 넘어가지 않음)**
  - F2가 게임 기능과 겹치지 않는지
  - 창 모드와 전체 화면에서 각각 창이 보이는지
  - `save_key`에 실제 세이브 이름이 나오는지. `unknown`이면 Task 5에 세이브 이름 선택을 추가한다.

---

### Task 3: 날짜별 저장과 최근 성적

**Files:** Create `store.py`; Test `tests/test_store.py`

**Interfaces:**
- Consumes: `Snapshot`, `Line`
- Produces:

```python
@dataclass(frozen=True)
class Recent: line: Line; days: int
class Store:
    def __init__(self, path: Path | str)
    def record(self, snap: Snapshot) -> None
    def recent(self, snap: Snapshot, days: int = 14) -> dict[int, Recent]
    def demoted_days(self, snap: Snapshot) -> dict[int, int]
```

- [ ] **Step 1: 실패하는 테스트 작성.** `snap(day, pa, **kw)`는 선수 1명짜리 Snapshot을 만드는 도우미다.

```python
def test_recent_is_difference_from_14_days_ago(store):
    for day, pa in [(1, 10), (3, 18), (17, 60)]: store.record(snap(day, pa))
    r = store.recent(snap(17, 60))[1]
    assert (r.line.pa, r.days) == (42, 14)

def test_uses_actual_days_when_history_is_short(store): ...    # 11일, 17일 저장 → days == 6
def test_empty_without_history(store): ...                     # {} 반환
def test_loading_older_save_drops_future(store):
    for day, pa in [(1, 10), (17, 60), (5, 25)]: store.record(snap(day, pa))
    assert store.recent(snap(6, 30))[1].line.pa == 20           # 기준은 1일
def test_new_season_never_subtracts_last_year(store): ...      # 작년 저장값만 있으면 {}
def test_saves_are_separate(store): ...
def test_first_and_farm_records_do_not_mix(store): ...         # 현재 소속 리그 기록끼리만 뺌
def test_demoted_days(store): ...                              # 10일 1군, 12일 2군, 17일 조회 → 5
```

- [ ] **Step 2:** `uv run pytest tests/test_store.py -q` 실행. 예상: 실패.
- [ ] **Step 3:** SQLite로 구현한다. 기본 키는 `(save_key, game_date, player_id)`. `record`는 한 트랜잭션에서 같은 세이브의 이후 날짜를 지우고 저장한다. 기준값은 같은 해의 `현재 날짜-14일` 이전 중 가장 늦은 날짜이고, 없으면 현재보다 이른 가장 오래된 날짜다. 차이에 음수가 있으면 그 선수는 뺀다.
- [ ] **Step 4:** 통과를 확인하고 커밋 `feat: 날짜별 성적 저장과 최근 성적 계산`

---

### Task 4: 추천 계산

**Files:** Create `config.py`, `recommend.py`; Test `tests/test_config.py`, `tests/test_recommend.py`

**Interfaces:**
- Consumes: `Snapshot`, `Player`, `Recent`
- Produces:

```python
# config.py
@dataclass(frozen=True)
class Rules:
    prior_pa: int = 100; prior_ip: int = 30
    farm_ops: float = 0.85; farm_era: float = 1.15
    min_gap_ops: float = 0.040; min_gap_era: float = 0.50
    min_pa: int = 20; min_ip: int = 5; recent_days: int = 14; max_swaps: int = 5
    trend_ops: float = 0.100; trend_era: float = 1.50
@dataclass(frozen=True)
class Settings: hotkey: str = "F2"; rules: Rules = Rules()
def load_settings(path: Path) -> tuple[Settings, str | None]   # 두 번째 값은 경고 문구

# recommend.py
@dataclass(frozen=True)
class Swap: down: Player; up: Player; gap: float; check_position: bool; small_sample: bool
@dataclass(frozen=True)
class Report: swaps: tuple[Swap, ...]; cautions: tuple[Player, ...]; watch: tuple[Player, ...]
def role(p: Player) -> str                    # SP RP C 1B 2B 3B SS LF CF RF DH
def score(p: Player, snap: Snapshot, rules: Rules) -> float | None
def trend(p: Player, recent: Recent | None, rules: Rules) -> int     # 1, 0, -1
def recommend(snap: Snapshot, recents: dict[int, Recent], rules: Rules) -> Report
```

- [ ] **Step 1: 실패하는 테스트 작성.** 리그 평균은 OPS .750, ERA 4.50으로 맞춘다.

```python
def test_batter_scores():
    assert score(first_1b(pa=17, ops=.180), S, R) == pytest.approx(.667, abs=.001)
    assert score(farm_1b(pa=45, ops=1.050), S, R) == pytest.approx(.717, abs=.001)

def test_pitcher_scores():
    assert score(first_sp(ip=12, era=9.00), S, R) == pytest.approx(5.79, abs=.01)
    assert score(farm_sp(ip=14 + 2/3, era=0.00), S, R) == pytest.approx(3.48, abs=.01)

def test_recent_never_changes_swaps(): ...      # recents 유무와 관계없이 swaps가 같음
def test_good_season_bad_recent_is_only_caution(): ...
def test_same_position_wins_over_same_group(): ...   # 2B는 SS보다 2B와 먼저 짝
def test_group_match_needs_position_check(): ...     # 2B↔SS만 가능 → check_position True
def test_catcher_only_pairs_with_catcher(): ...
def test_starter_never_pairs_with_reliever(): ...
def test_player_appears_once_and_max_five(): ...
def test_19_pa_goes_to_watch_not_swaps(): ...        # 20타석은 추천 가능
def test_injured_and_inactive_are_excluded(): ...
def test_zero_pa_and_zero_ip_are_excluded(): ...
def test_no_league_stats_returns_empty_report(): ...
def test_broken_settings_file_uses_defaults_with_warning(tmp_path): ...
```

- [ ] **Step 2:** `uv run pytest -q` 실행. 예상: 새 테스트만 실패.
- [ ] **Step 3:** 구현한다. 설계에 없던 세부 규칙은 다음과 같다.
  - 2군 점수는 `보정값 ÷ 퓨처스 평균 × KBO 평균 × 할인율`이다.
  - 같은 역할끼리 차이가 큰 순으로 먼저 짝짓고, 남은 타자를 내야(1B·2B·3B·SS)와 외야(LF·CF·RF) 안에서 짝짓는다. DH는 두 번째 단계에서 포수를 뺀 모든 타자와 비교한다. 마지막에 전체를 차이 순으로 정렬한다. 타자와 투수를 함께 정렬할 때는 차이를 각 최소 기준으로 나눈다.
  - `small_sample`은 둘 중 하나가 50타석 또는 15이닝 미만일 때다.
  - `trend`는 최근 기록이 최소 기준 이상이고 시즌과의 차이가 `trend_ops`/`trend_era` 이상일 때만 1 또는 -1이다.
  - `cautions`는 보정 점수가 KBO 평균 이상이고 `trend == -1`인 1군 선수다.
  - `watch`는 최소 기준 미만이고 성적이 퓨처스 평균 이상인 2군 선수, 최대 5명이다.
  - 설정 파일은 TOML이며 없으면 기본값으로 만든다.
- [ ] **Step 4:** 통과를 확인하고 커밋 `feat: 성적 기반 엔트리 교체 추천`

---

### Task 5: 전체 연결과 완성 화면

**Files:**
- Create: `ui/view.py`, `worker.py`, `README.md` 사용법
- Modify: `ui/window.py`, `app.py`
- Test: `tests/test_view.py`, `tests/test_worker.py`, `tests/test_window.py`

**Interfaces:**
- Consumes: Task 1~4의 모든 Produces
- Produces:

```python
# ui/view.py
@dataclass(frozen=True)
class SwapCard: position: str; down: str; up: str; detail: str
@dataclass(frozen=True)
class View: title: str; swaps: tuple[SwapCard, ...]; cautions: tuple[str, ...]; watch: tuple[str, ...]; empty: str
def build_view(snap, report, recents, demoted, group: str = "전체") -> View
# worker.py
@dataclass(frozen=True)
class Result: snap: Snapshot; report: Report; recents: dict[int, Recent]; demoted: dict[int, int]
class Poller:           # Qt와 무관
    def poll(self, force: bool = False) -> Result | GameError | None     # 날짜가 그대로면 None
```

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_swap_card_text():
    c = build_view(SNAP, REPORT, {}, {}).swaps[0]
    assert c.down == "↓ 최태완  17타석 OPS .180  최근 수집 중"
    assert c.up == "↑ 정해원  45타석 OPS 1.050  최근 수집 중"
    assert c.detail == "차이: 보정 OPS +.049 · 주의: 표본 적음"

def test_recent_text(): ...          # "최근 6일 OPS .480 ▼"
def test_demoted_text(): ...         # "5일 전 내려감"
def test_group_filter(): ...         # 선발 → SP만, 내야 → 1B 2B 3B SS만, DH는 전체에서만
def test_empty_text(): ...           # "지금 바꿀 만한 선수가 없습니다"

def test_poll_skips_same_date_unless_forced(): ...
def test_busy_is_retried_once(): ...
def test_game_exit_hides_old_recommendations(window):
    window.show_result(RESULT)
    window.show_error(GameError("not_running", "OOTP 27이 실행 중이 아닙니다."))
    assert window.visible_swaps() == 0
```

- [ ] **Step 2:** `QT_QPA_PLATFORM=offscreen uv run pytest -q` 실행. 예상: 새 테스트만 실패.
- [ ] **Step 3:** `view.py`와 `worker.py`를 구현한다. `Poller`는 `QThread`에서 10초마다, F2로 창을 열 때는 `force=True`로 실행한다. 저장 파일과 설정 파일은 `%LOCALAPPDATA%\OOTP-Assistant`에 둔다.
- [ ] **Step 4:** 창을 설계 문서 4절 배치로 완성한다. 아래쪽에 `연결됨` 또는 오류 문구를 표시한다. 트레이 메뉴는 `열기`, `설정 파일 열기`, `종료`다. 단축키 충돌과 설정 파일 오류는 트레이 알림으로 알린다. 앱은 하나만 실행되게 한다.
- [ ] **Step 5:** README에 받는 법, 실행법, 최근 성적이 쌓이는 조건, 창 모드 안내, 설정 항목을 적는다.
- [ ] **Step 6:** 전체 테스트 통과를 확인하고 커밋 `feat: 엔트리 점검 화면 완성`, push 후 Actions 성공을 확인한다.
- [ ] **Step 7: 사용자 확인**
  - 추천에 나온 선수의 성적이 게임 화면과 같은지
  - 선수를 올리고 내린 뒤 F2를 다시 누르면 반영되는지
  - 며칠 진행한 뒤 "최근 n일"이 나오는지
  - 게임을 끄면 추천이 사라지고 안내가 나오는지
