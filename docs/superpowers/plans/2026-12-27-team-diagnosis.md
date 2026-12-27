# 팀 진단 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** F2 창에 [팀 진단] 탭을 추가해 최근 성적 기반 약점과 우리 2군, 상대 1군, 상대 2군 보강 후보를 보여준다.

**Architecture:** `Snapshot`에 상대 구단 선수(`rivals`)를 더하고 `players`는 우리 구단만 유지해 엔트리 점검을 바꾸지 않는다. `store`는 전 구단 기록을 저장하고, 순수 함수 `diagnose`가 순위와 후보를 계산한다.

**Tech Stack:** 기존과 같음 (Python 3.12, PySide6, SQLite, pytest)

**Spec:** `docs/superpowers/specs/2026-12-27-team-diagnosis-design.md`

## Global Constraints

- 작업 브랜치는 `feat/entry-overlay`에서 만든 `feat/team-diagnosis`. PR을 만들 때 base를 반드시 확인한다.
- 게임과 세이브에 쓰지 않고, 네트워크를 쓰지 않는다.
- 엔트리 점검의 기존 테스트는 수정 없이 통과해야 한다.
- 숫자는 `Rules`에 둔다: 최근 14일, 하위 3팀 약점, 상위 3팀 강점, 묶음별 최대 3명, 보관 60일. 추천 차이 .040/0.50, 최소 20타석/5이닝, 2군 할인은 기존 값을 쓴다.
- 상대 선수는 "추천"이 아니라 "살펴볼 선수"로 쓴다.

## Review Focus

1. 기존 기록 파일이 있는 사용자가 업데이트: 우리 구단 기록이 사라지거나 오류가 나면 안 된다 → Task 1
2. 업데이트 직후: 상대 기록이 없는 날을 기준으로 삼아 가짜 최근 순위를 만들면 안 된다 → Task 1
3. 약점 포지션에 우리 1군 주전이 없음: 오류 없이 후보를 비운다 → Task 2
4. 이미 부상 중이거나 기록이 적은 상대 선수가 후보로 나오면 안 된다 → Task 2
5. 비시즌, 게임 종료 뒤 진단 탭에 이전 내용이 남으면 안 된다 → Task 3

---

### Task 1: 전 구단 읽기와 저장

**Files:** Modify `models.py`, `game/reader.py`, `store.py`, `config.py`, `tests/fake_game.py`; Test `tests/test_reader.py`, `tests/test_store.py`

**Interfaces — Produces:**

```python
class Player: ...; club_id: int = 0                  # 1군 구단 ID. 2군 선수도 모구단 ID
class Snapshot: ...; rivals: tuple[Player, ...] = (); clubs: tuple[tuple[int, str], ...] = ()   # (ID, 이름)
class Rules: ...; weak_clubs: int = 3; strong_clubs: int = 3; max_targets: int = 3; keep_days: int = 60
@dataclass(frozen=True)
class LeagueRecent: lines: dict[int, Line]; days: int      # KBO 기록의 변화량만
class Store: def league_recent(self, snap: Snapshot, days: int = 14) -> LeagueRecent | None
```

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_reads_rival_first_and_farm_players(game):
    game.add_team(3, "두산", 221); game.add_team(4, "이천", 222, parent=3)
    # 두산 1군 선수 50, 이천 2군 선수 51 추가
    s = read_snapshot(*game.build())
    assert {(p.id, p.club_id, p.on_first_team) for p in s.rivals} == {(50, 3, True), (51, 3, False)}
    assert dict(s.clubs) == {1: "KIA", 3: "두산"}
    assert not {50, 51} & {p.id for p in s.players}

def test_broken_rival_record_is_refused(game): ...              # 상대 선수의 안타 > 타수 → kind "layout"
def test_old_history_file_is_upgraded(tmp_path): ...            # 이전 표 구조로 만든 파일: recent() 결과 유지
def test_league_recent_ignores_days_without_rivals(store): ...  # 1일 우리만, 10일 전 구단, 17일 조회 → days == 7
def test_league_recent_is_none_until_second_day(store): ...
def test_league_recent_uses_first_league_even_for_demoted(store): ...
def test_history_older_than_60_days_is_removed(store): ...      # 60일 전은 남고 61일 전은 삭제, 다른 세이브는 유지
def test_rivals_do_not_change_recent_or_demoted_days(store): ...
```

- [ ] **Step 2:** `uv run pytest -q` 실행. 예상: 새 테스트만 실패.
- [ ] **Step 3:** 구현한다. 상대 구단은 약칭이 KBO인 리그에서 `parent`가 0인 팀이다. 기록 표에는 `club_id` 열을 `ALTER TABLE`로 더하고, 이전 행은 NULL로 둔다. `league_recent`의 기준일은 상대 구단 행이 있는 날만 쓴다. 활성 인원 검사는 우리 1군에만 적용한다.
- [ ] **Step 4:** 전체 테스트 통과를 확인하고 커밋 `feat: KBO 전 구단 기록 읽기와 저장`

---

### Task 2: 약점과 보강 후보 계산

**Files:** Create `diagnose.py`; Modify `recommend.py`; Test `tests/test_diagnose.py`

**Interfaces:**
- Consumes: Task 1의 모든 Produces, 기존 `score(p, snap, rules)`
- Produces:

```python
ROLES = ("SP", "RP", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH")
@dataclass(frozen=True)
class Standing: line: Line; rank: int; clubs: int
@dataclass(frozen=True)
class Target: player: Player; gap: float; peers: int; blocked: bool
@dataclass(frozen=True)
class Weakness:
    role: str; kind: str                      # "진짜 약점" | "시즌 약점" | "일시 부진"
    recent: Standing | None; season: Standing | None
    own_farm: tuple[Target, ...]; rival_first: tuple[Target, ...]; rival_farm: tuple[Target, ...]
@dataclass(frozen=True)
class Strength: role: str; recent: Standing; season: Standing | None
@dataclass(frozen=True)
class Diagnosis: weaknesses: tuple[Weakness, ...]; strengths: tuple[Strength, ...]; days: int   # 0이면 수집 중
def diagnose(snap: Snapshot, recent: LeagueRecent | None, rules: Rules) -> Diagnosis
# recommend.py: 기존 role(p)를 아래 함수로 구현한다
def role_of(position: int, line: Line | None) -> str
```

- [ ] **Step 1: 실패하는 테스트 작성.** `league(...)`는 10개 구단의 포지션별 성적을 만드는 도우미다.

```python
def test_kinds():     # (최근 순위, 시즌 순위) → 표시
    assert kind(8, 8) == "진짜 약점" and kind(8, 7) == "일시 부진"
    assert kind(7, 10) is None and kind(None, 8) == "시즌 약점"

def test_strength_is_recent_top_three(): ...
def test_order_is_real_then_season_then_slump_then_worst_rank(): ...
def test_position_is_skipped_when_we_or_five_clubs_lack_records(): ...   # 4개 구단 부족은 판단함
def test_era_ranks_low_as_good(): ...

def test_rival_farm_has_its_own_three_slots():
    w = weakness_with(rival_first=5, rival_farm=5)
    assert (len(w.rival_first), len(w.rival_farm)) == (3, 3)

def test_gap_is_measured_against_our_most_used_first_team_player(): ...
def test_farm_target_is_discounted(): ...            # 2군 OPS .900은 1군 .750보다 충분히 낫지 않음
def test_available_players_come_first(): ...         # peers >= 2 또는 blocked가 차이가 더 큰 선수보다 앞
def test_blocked_means_better_first_teamer_at_same_role(): ...
def test_injured_and_small_samples_are_never_targets(): ...
def test_slump_only_has_own_farm(): ...
def test_no_regular_means_no_targets(): ...
def test_empty_league_returns_empty_diagnosis(): ...
```

- [ ] **Step 2:** `uv run pytest tests/test_diagnose.py -q` 실행. 예상: 실패.
- [ ] **Step 3:** 구현한다. 정할 점은 다음과 같다.
  - 포지션 성적은 현재 2군에 있는 선수도 KBO 기록이면 포함한다. 투수 역할은 KBO 기록으로 정한다.
  - 기록이 충분한 구단끼리 순위를 매기고, 하위 `weak_clubs`팀이면 약점, 상위 `strong_clubs`팀이면 강점이다. 10개 구단이면 8위 이하와 3위 이상이다.
  - 최근 기록이 있어도 해당 포지션의 최근 순위를 매길 수 없으면 시즌 순위만 쓴다.
  - `peers`는 그 구단 1군에서 기준을 통과한 같은 역할의 선수 수(본인 포함)이다.
- [ ] **Step 4:** 전체 테스트 통과를 확인하고 커밋 `feat: 팀 약점과 보강 후보 계산`

---

### Task 3: 팀 진단 탭

**Files:** Modify `worker.py`, `ui/view.py`, `ui/window.py`, `README.md`; Test `tests/test_worker.py`, `tests/test_view.py`, `tests/test_window.py`

**Interfaces:**
- Consumes: `diagnose()`, `Store.league_recent()`
- Produces:

```python
class Result: ...; diagnosis: Diagnosis = Diagnosis((), (), 0)
@dataclass(frozen=True)
class WeaknessCard: role: str; kind: str; summary: str; groups: tuple[tuple[str, tuple[str, ...]], ...]
@dataclass(frozen=True)
class DiagnosisView: period: str; weaknesses: tuple[WeaknessCard, ...]; strengths: tuple[str, ...]; empty: str
def build_diagnosis(snap: Snapshot, diagnosis: Diagnosis) -> DiagnosisView
class OverlayWindow: def choose_tab(self, tab: str) -> None      # "엔트리 점검" | "팀 진단"
```

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_weakness_text():
    c = build_diagnosis(SNAP, DIAGNOSIS).weaknesses[0]
    assert (c.role, c.kind) == ("2루", "진짜 약점")
    assert c.summary == "최근 OPS .520 9위 · 시즌 OPS .610 8위"
    assert dict(c.groups)["상대 2군"] == ("이OO (LG)  95타석 OPS .980  1군에 더 나은 선수 있음",)
    assert dict(c.groups)["상대 1군"] == ("김OO (두산)  150타석 OPS .860  같은 자리에 좋은 선수 2명",)

def test_empty_group_says_none(): ...        # "기준을 넘는 선수가 없습니다"
def test_slump_hides_rival_groups(): ...
def test_period_text(): ...                  # "최근 14일" / "최근 수집 중 · 시즌 순위로 표시"
def test_no_weakness_text(): ...             # "뚜렷한 약점이 없습니다"
def test_unnamed_save_still_gets_season_diagnosis(poller): ...
def test_tab_switch_hides_position_filters(qapp): ...
def test_error_clears_both_tabs(qapp): ...
```

- [ ] **Step 2:** `uv run pytest -q` 실행. 예상: 새 테스트만 실패.
- [ ] **Step 3:** 구현한다. 상대 선수 묶음 위에 `살펴볼 선수 · 성적만 본 결과입니다. 연봉과 상대 팀 의사는 반영하지 않았습니다.`를 표시한다. 고른 탭은 창을 닫았다 열어도 유지한다. README에 기준과 한계를 적는다.
- [ ] **Step 4:** Mac에서 화면을 그려 글자가 잘리거나 겹치지 않는지 확인한다.
- [ ] **Step 5:** 전체 테스트 통과를 확인하고 커밋 `feat: 팀 진단 탭`, push 후 Actions 성공을 확인한다.
- [ ] **Step 6: 사용자 확인**
  - 포지션 하나의 시즌 순위가 게임과 대체로 맞는지. 주 포지션으로 묶으므로 완전히 같지는 않을 수 있다.
  - 상대 1군과 2군 선수 각 1명의 성적이 게임 화면과 같은지
  - F2를 눌렀을 때 느려지지 않았는지
