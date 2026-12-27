"""기대득점이 가장 높은 타순을 찾는다. 게임과 화면을 모르는 순수 함수만 둔다.

아웃과 주자 상황을 마르코프 체인으로 이어 9이닝 득점을 계산한다(Bukiet 외, 1997).
안타에 한 베이스 더 가는 비율은 MLB 평균을 모든 주자에게 똑같이 쓴다. 도루는 1루에 나간 직후 2루가 비어 있을 때,
병살은 2아웃 전에 1루 주자가 있을 때 일어난다. 그 밖의 아웃에는 주자가 움직이지 않는다.
"""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from typing import NamedTuple

from .config import Rules
from .diagnose import MIN_STARTS, starts_at
from .models import BattingLine, Player, Snapshot
from .recommend import INFIELD, OUTFIELD, POSITIONS

FIELD = ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF")
INNINGS = 9
SIMILAR = 0.01  # 경기당 득점 차이가 이보다 작으면 사실상 같은 타순이다


class Rates(NamedTuple):
    """타석당 확률. 나머지는 아웃이다."""
    bb: float
    hp: float
    s: float
    d: float
    t: float
    hr: float

    @property
    def obp(self) -> float:
        return sum(self)

    @property
    def slg(self) -> float:
        at_bats = 1 - self.bb - self.hp
        return (self.s + 2 * self.d + 3 * self.t + 4 * self.hr) / at_bats if at_bats > 0 else 0


class Batter(NamedTuple):
    rates: Rates
    steal: float = 0  # 1루에 나가고 2루가 비었을 때 뛸 확률
    success: float = 0
    gdp: float = 0  # 2아웃 전, 1루 주자가 있을 때 병살타를 칠 확률


# MLB 2023~2025년 평균: 단타에 1루 주자가 3루까지, 2루 주자가 홈까지, 2루타에 1루 주자가 홈까지 가는 비율
FIRST_TO_THIRD, SECOND_TO_HOME, FIRST_TO_HOME = 0.32, 0.61, 0.39
STEAL_TRUST, SUCCESS_TRUST = 39, 94  # 리그 평균을 섞는 양: 1루 출루 횟수, 도루 시도 횟수 (Derek Carty, 2011)
GDP_TRUST = 690  # 병살은 근거 자료를 찾지 못해 2·3루타만큼 크게 당긴다
# FanGraphs 안정화 타석 N(상관 0.7)을 N/(N+K)=0.7로 바꾼 값. K타석만큼의 리그 평균을 섞는다.
REGRESSION = Rates(bb=51, hp=103, s=124, d=690, t=690, hr=73)
# 타자의 좌우 상성(전체 wOBA에 대한 비율)과, 그 평균을 몇 타석만큼 섞을지. The Book과 FanGraphs(2007~2009 MLB)의 값.
PLATOON = {"L": (.086, 1000), "R": (.061, 2200)}
LEFT_SHARE = 0.25  # 좌투수 상대 타석의 비율. 좌우 값의 평균이 원래 능력과 같도록 맞추는 데 쓴다
WOBA = Rates(bb=.690, hp=.722, s=.888, d=1.271, t=1.616, hr=2.101)  # FanGraphs 2013년 가중치


@dataclass(frozen=True)
class Spot:
    """선발로 고른 선수와 맡을 자리."""
    position: str
    player: Player
    batter: Batter
    check: bool  # 주 포지션이 아니다
    picked: bool  # 사용자가 골랐다

    @property
    def rates(self) -> Rates:
        return self.batter.rates


@dataclass(frozen=True)
class Slot(Spot):
    slot: int
    appearances: float  # 경기당 타석
    runners: float  # 타석에 설 때 평균 주자 수
    close: tuple[int, ...]  # 자리를 바꿔도 득점이 거의 같은 타순


@dataclass(frozen=True)
class Lineup:
    spots: tuple[Slot, ...]
    runs: float  # 경기당 기대득점
    by_woba: float  # wOBA가 높은 순서로 놓았을 때
    bench: tuple[Player, ...]
    against: str = ""  # 상대 선발의 손. L, R 또는 빈칸(전체)


def _events(line: BattingLine | None) -> Rates:
    if not isinstance(line, BattingLine):
        return Rates(0, 0, 0, 0, 0, 0)
    return Rates(line.bb, line.hp, line.h - line.d - line.t - line.hr, line.d, line.t, line.hr)


def platoon_factor(p: Player, against: str) -> float:
    """상대 투수의 손에 따라 출루 확률에 곱할 값. 한 시즌 좌우 기록은 대부분 우연이라 평균 상성 쪽으로 크게 당긴다."""
    if not against or p.bats not in PLATOON:
        return 1.0
    skill, trust = PLATOON[p.bats]
    left, right = p.vs_left, p.vs_right
    if left and right and left.pa and right.pa and (whole := _raw_woba(left + right)):
        better_side = _raw_woba(right) - _raw_woba(left)
        seen = (better_side if p.bats == "L" else -better_side) / whole
        skill = (seen * left.pa + skill * trust) / (left.pa + trust)
    if p.bats == "R":
        skill = -skill
    return max(0.1, 1 - skill * (1 - LEFT_SHARE) if against == "L" else 1 + skill * LEFT_SHARE)


def _raw_woba(line: BattingLine) -> float:
    return woba(_events(line)) / line.pa


def rates(p: Player, snap: Snapshot, rules: Rules, against: str = "") -> Rates | None:
    """리그 평균으로 당긴 타석당 확률. 2군 기록은 farm_ops만큼 낮춰 함께 쓴다. 투수이거나 리그 기록이 없으면 None."""
    league = snap.first_league.batting
    if p.position == 1 or not league.pa:
        return None
    pa = sum(line.pa for line in (p.first, p.farm) if isinstance(line, BattingLine))
    factor = platoon_factor(p, against)
    return Rates(*(factor * (first + rules.farm_ops * farm + k * average / league.pa) / (pa + k) for first, farm, k, average
                   in zip(_events(p.first), _events(p.farm), REGRESSION, _events(league), strict=True)))


def woba(r: Rates) -> float:
    return sum(a * b for a, b in zip(r, WOBA, strict=True))


def profile(p: Player, snap: Snapshot, rules: Rules, against: str = "") -> Batter | None:
    """타격 확률에 도루와 병살을 더한다. 모두 기록이 적을수록 리그 평균에 가깝게 본다."""
    hitting = rates(p, snap, rules, against)
    if not hitting:
        return None
    lines = [line for line in (p.first, p.farm) if isinstance(line, BattingLine)]
    mine, league = sum(lines, BattingLine()), snap.first_league.batting

    def reached(line: BattingLine) -> int:
        return line.bb + line.hp + line.h - line.d - line.t - line.hr

    second_open, double_play = _chances(Rates(*(x / league.pa for x in _events(league))))
    tries, league_tries = mine.sb + mine.cs, league.sb + league.cs
    steal = success = 0.0
    if league_tries and reached(league) and second_open:
        usual = league_tries / reached(league)
        steal = min(1.0, (tries + STEAL_TRUST * usual) / (reached(mine) + STEAL_TRUST) / second_open)
        success = (mine.sb + SUCCESS_TRUST * league.sb / league_tries) / (tries + SUCCESS_TRUST)
    gdp = (mine.gdp + GDP_TRUST * league.gdp / league.pa) / (mine.pa + GDP_TRUST)
    return Batter(hitting, steal, success, min(1.0, gdp / double_play) if double_play else 0.0)


def _hit(bases: int, event: int) -> list[tuple[int, int, float]]:
    """타격 결과(Rates의 순서)에 따른 [(새 주자 상황, 득점, 확률)]. 주자 상황은 1루=1, 2루=2, 3루=4를 더한 값."""
    first, second, third = bases & 1, bases >> 1 & 1, bases >> 2 & 1
    if event <= 1:  # 볼넷, 사구
        return [(bases | 1, 0, 1.0) if not first else (bases | 2, 0, 1.0) if not second else (7, third, 1.0)]
    if event == 2:
        out = []
        for scores, chance in ((1, SECOND_TO_HOME), (0, 1 - SECOND_TO_HOME)) if second else ((0, 1.0),):
            held = second and not scores  # 앞 주자가 3루에 멈추면 뒤 주자는 3루로 갈 수 없다
            for goes, more in ((1, FIRST_TO_THIRD), (0, 1 - FIRST_TO_THIRD)) if first and not held else ((0, 1.0),):
                after = 1 | (4 if held or goes else 0) | (2 if first and not goes else 0)
                out.append((after, third + scores, chance * more))
        return out
    if event == 3:
        if not first:
            return [(2, second + third, 1.0)]
        return [(2, second + third + 1, FIRST_TO_HOME), (6, second + third, 1 - FIRST_TO_HOME)]
    if event == 4:
        return [(4, first + second + third, 1.0)]
    return [(0, first + second + third + 1, 1.0)]


_HITS = [[_hit(b, event) for event in range(6)] for b in range(8)]
_Moves = list[list[tuple[float, list[tuple[int, int, float]], float]]]


def _batter(batter: Batter) -> _Moves:
    """[아웃][주자 상황] → (기대득점, [(새 아웃, 새 주자 상황, 확률)], 이닝이 끝날 확률)"""
    r, steal, success, gdp = batter
    table = []
    for outs in range(3):
        row = []
        for bases in range(8):
            merged: dict[tuple[int, int], float] = {}
            runs = end = 0.0

            def go(new_outs: int, new_bases: int, chance: float) -> None:
                nonlocal end
                if new_outs >= 3:
                    end += chance
                elif chance:
                    merged[new_outs, new_bases] = merged.get((new_outs, new_bases), 0) + chance

            for event, chance in enumerate(r):
                for after, scored, share in _HITS[bases][event]:
                    now = chance * share
                    runs += now * scored
                    if event <= 2 and steal and not after & 2:  # 타자가 1루에 나갔고 2루가 비었다
                        go(outs, after & ~1 | 2, now * steal * success)
                        go(outs + 1, after & ~1, now * steal * (1 - success))
                        now *= 1 - steal
                    go(outs, after, now)
            out = 1 - r.obp
            double = min(gdp, out) if bases & 1 and outs < 2 else 0.0
            if outs == 0:  # 병살에 3루 주자는 득점하고 2루 주자는 3루로 간다
                runs += double * (bases >> 2 & 1)
                go(2, 4 if bases & 2 else 0, double)
            else:
                end += double
            go(outs + 1, bases, out - double)
            row.append((runs, [(o, b, chance) for (o, b), chance in merged.items()], end))
        table.append(row)
    return table


def _innings(batters: list[_Moves], seen: list | None = None) -> list[tuple[float, list[float]]]:
    """시작 타자마다 (이닝 기대득점, 다음 이닝 시작 타자의 분포).

    seen을 주면 시작 타자마다 [타순별 {(아웃, 주자 상황): 타석 수}]를 채운다.
    """
    out = []
    for start in range(9):
        states = {(0, 0): 1.0}
        runs, ends, k = 0.0, [0.0] * 9, start
        counts: list[dict[tuple[int, int], float]] = [{} for _ in range(9)]
        while states and k < start + 200:
            table, following = batters[k % 9], (k + 1) % 9
            after: dict[tuple[int, int], float] = {}
            for (outs, bases), chance in states.items():
                if chance < 1e-8:
                    ends[following] += chance
                    continue
                if seen is not None:
                    counts[k % 9][outs, bases] = counts[k % 9].get((outs, bases), 0) + chance
                value, moves, end = table[outs][bases]
                runs += chance * value
                ends[following] += chance * end
                for new_outs, new_bases, move in moves:
                    state = new_outs, new_bases
                    after[state] = after.get(state, 0.0) + chance * move
            states, k = after, k + 1
        out.append((runs, ends))
        if seen is not None:
            seen.append(counts)
    return out


@lru_cache(maxsize=8)
def _chances(league: Rates) -> tuple[float, float]:
    """평균 타자 9명일 때 (1루에 나간 뒤 2루가 비어 있을 비율, 타석 중 병살이 가능한 비율)."""
    seen: list = []
    _, starts = _game(_innings([_batter(Batter(league))] * 9, seen))
    total = double = reached = open_second = 0.0
    for start, counts in zip(starts, seen):
        for states in counts:
            for (outs, bases), chance in states.items():
                chance *= start
                total += chance
                double += chance * (bases & 1 and outs < 2)
                for event in range(3):
                    for after, _, share in _HITS[bases][event]:
                        reached += chance * league[event] * share
                        open_second += chance * league[event] * share * (not after & 2)
    return (open_second / reached if reached else 0.0), (double / total if total else 0.0)


def _game(table: list[tuple[float, list[float]]], first: int = 0) -> tuple[float, list[float]]:
    """(9이닝 기대득점, 타자마다 이닝을 시작하는 횟수)"""
    now, total, starts = [0.0] * 9, 0.0, [0.0] * 9
    now[first] = 1.0
    for _ in range(INNINGS):
        total += sum(chance * runs for chance, (runs, _) in zip(now, table))
        starts = [a + b for a, b in zip(starts, now)]
        now = [sum(chance * ends[j] for chance, (_, ends) in zip(now, table)) for j in range(9)]
    return total, starts


def expected_runs(order: list[Batter]) -> float:
    return _game(_innings([_batter(r) for r in order]))[0]


def traffic(order: list[Batter]) -> tuple[list[float], list[float]]:
    """타순별 (경기당 타석, 타석에 설 때 평균 주자 수)"""
    seen: list = []
    _, starts = _game(_innings([_batter(r) for r in order], seen))
    times = [sum(starts[s] * sum(seen[s][i].values()) for s in range(9)) for i in range(9)]
    runners = [sum(starts[s] * chance * bases.bit_count() for s in range(9) for (_, bases), chance in seen[s][i].items())
               for i in range(9)]
    return times, [r / t if t else 0 for r, t in zip(runners, times)]


def best_order(players: list[Batter]) -> tuple[int, ...]:
    """기대득점이 가장 높은 순서. 두 자리를 바꿔 나아지지 않을 때까지 되풀이한다."""
    batters = [_batter(r) for r in players]
    known: dict[tuple[int, ...], tuple[float, tuple[int, ...]]] = {}

    def look(order: tuple[int, ...]) -> tuple[float, tuple[int, ...]]:
        """같은 순환 순서에서는 1번을 누구로 하든 이닝 표가 같으므로 아홉 가지를 한 번에 본다."""
        at = order.index(0)
        ring = order[at:] + order[:at]
        if ring not in known:
            table = _innings([batters[i] for i in ring])
            first = max(range(9), key=lambda i: _game(table, i)[0])
            known[ring] = _game(table, first)[0], ring[first:] + ring[:first]
        return known[ring]

    ranked = sorted(range(9), key=lambda i: -woba(players[i].rates))
    book = tuple(ranked[i] for i in (1, 0, 3, 2, 4, 5, 6, 7, 8))  # The Book: 상위 3명은 1·2·4번, 다음 두 명은 3·5번
    found = []
    for seed in (book, tuple(ranked)):
        best = look(seed)
        improved = True
        while improved:
            improved = False
            for i, j in combinations(range(9), 2):
                order = list(best[1])
                order[i], order[j] = order[j], order[i]
                if (tried := look(tuple(order)))[0] > best[0] + 1e-9:
                    best, improved = tried, True
        found.append(best)
    return max(found)[1]


def _same_group(a: str, b: str) -> bool:
    return {a, b} <= INFIELD or {a, b} <= OUTFIELD


def can_play(p: Player, position: str) -> bool:
    """주 포지션이거나 올해 그 자리에 여러 번 선발로 나왔다. 지명타자는 누구나 된다."""
    return position == "DH" or POSITIONS.get(p.position) == position or starts_at(p, position) >= MIN_STARTS


def pick_nine(snap: Snapshot, rules: Rules, picks: dict[str, int], against: str = "") -> tuple[Spot, ...]:
    """wOBA 합이 가장 큰 선발 9명. picks는 사용자가 고른 {자리: 선수 ID}. 9명을 채울 수 없으면 빈 값."""
    ready = {p.id: (p, r) for p in snap.players if p.on_first_team and p.active and not p.injured
             and (r := profile(p, snap, rules, against))}
    spots = (*FIELD, "DH")
    if len(ready) < len(spots):
        return ()
    fixed: dict[str, int] = {}
    for position, id in picks.items():
        if position in spots and id in ready and id not in fixed.values():
            fixed[position] = id
    free = [i for i, position in enumerate(spots) if position not in fixed]

    def value(id: int, position: str) -> float:
        """맡을 수 없는 자리는 다른 방법이 없을 때만 쓰도록 크게 깎는다."""
        p, r = ready[id]
        cost = 0 if can_play(p, position) else 1 if _same_group(POSITIONS.get(p.position, "?"), position) else 5
        return woba(r.rates) - cost

    # 채운 자리의 집합마다 가장 좋은 배치를 남기며 선수를 한 명씩 더한다
    best: dict[int, tuple[float, tuple[tuple[int, int], ...]]] = {0: (0.0, ())}
    for id in sorted(ready, key=lambda id: (-woba(ready[id][1].rates), id)):
        if id in fixed.values():
            continue
        for filled, (total, placed) in list(best.items()):
            for i in free:
                if not filled >> i & 1:
                    new = total + value(id, spots[i])
                    if filled | 1 << i not in best or new > best[filled | 1 << i][0] + 1e-12:
                        best[filled | 1 << i] = new, (*placed, (i, id))
    chosen = fixed | {spots[i]: id for i, id in best[sum(1 << i for i in free)][1]}
    return tuple(Spot(position, *ready[chosen[position]], not can_play(ready[chosen[position]][0], position),
                      position in fixed) for position in spots)


def solve(snap: Snapshot, rules: Rules, picks: dict[str, int], against: str = "") -> Lineup | None:
    spots = pick_nine(snap, rules, picks, against)
    if not spots:
        return None
    order = [spots[i] for i in best_order([s.batter for s in spots])]
    line = [s.batter for s in order]
    runs = expected_runs(line)
    close: list[set[int]] = [set() for _ in range(9)]
    for i, j in combinations(range(9), 2):
        swapped = list(line)
        swapped[i], swapped[j] = swapped[j], swapped[i]
        if runs - expected_runs(swapped) < SIMILAR:
            close[i].add(j + 1)
            close[j].add(i + 1)
    times, runners = traffic(line)
    starting = {s.player.id for s in spots}
    bench = [p for p in snap.players if p.on_first_team and p.active and not p.injured and p.id not in starting
             and p.position != 1]
    bench.sort(key=lambda p: (-woba(rates(p, snap, rules, against)), p.id))
    return Lineup(
        tuple(Slot(s.position, s.player, s.batter, s.check, s.picked, i + 1, times[i], runners[i], tuple(sorted(close[i])))
              for i, s in enumerate(order)),
        runs, expected_runs(sorted(line, key=lambda b: -woba(b.rates))), tuple(bench), against)
