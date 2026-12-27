"""기대득점이 가장 높은 타순을 찾는다. 게임과 화면을 모르는 순수 함수만 둔다.

아웃과 주자 상황을 마르코프 체인으로 이어 9이닝 득점을 계산한다(Bukiet 외, 1997).
주자 이동은 D'Esopo-Lefkowitz 규칙을 쓴다: 1루타에 1루 주자는 2루까지, 2루타에 1루 주자는 3루까지 가고
나머지 주자는 득점하며, 아웃에는 주자가 움직이지 않는다.
"""
from dataclasses import dataclass
from itertools import combinations
from typing import NamedTuple

from .config import Rules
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


# FanGraphs 안정화 타석 N(상관 0.7)을 N/(N+K)=0.7로 바꾼 값. K타석만큼의 리그 평균을 섞는다.
REGRESSION = Rates(bb=51, hp=103, s=124, d=690, t=690, hr=73)
WOBA = Rates(bb=.690, hp=.722, s=.888, d=1.271, t=1.616, hr=2.101)  # FanGraphs 2013년 가중치


@dataclass(frozen=True)
class Spot:
    """선발로 고른 선수와 맡을 자리."""
    position: str
    player: Player
    rates: Rates
    check: bool  # 주 포지션이 아니다
    picked: bool  # 사용자가 골랐다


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


def _events(line: BattingLine | None) -> Rates:
    if not isinstance(line, BattingLine):
        return Rates(0, 0, 0, 0, 0, 0)
    return Rates(line.bb, line.hp, line.h - line.d - line.t - line.hr, line.d, line.t, line.hr)


def rates(p: Player, snap: Snapshot, rules: Rules) -> Rates | None:
    """리그 평균으로 당긴 타석당 확률. 2군 기록은 farm_ops만큼 낮춰 함께 쓴다. 투수이거나 리그 기록이 없으면 None."""
    league = snap.first_league.batting
    if p.position == 1 or not league.pa:
        return None
    pa = sum(line.pa for line in (p.first, p.farm) if isinstance(line, BattingLine))
    return Rates(*((first + rules.farm_ops * farm + k * average / league.pa) / (pa + k) for first, farm, k, average
                   in zip(_events(p.first), _events(p.farm), REGRESSION, _events(league), strict=True)))


def woba(r: Rates) -> float:
    return sum(a * b for a, b in zip(r, WOBA, strict=True))


def _advance(bases: int, event: str) -> tuple[int, int]:
    """(새 주자 상황, 득점). bases는 1루=1, 2루=2, 3루=4를 더한 값."""
    first, second, third = bases & 1, bases >> 1 & 1, bases >> 2 & 1
    if event == "walk":
        if not first:
            return bases | 1, 0
        if not second:
            return bases | 2, 0
        return 7, third
    if event == "s":
        return 1 | first << 1, second + third
    if event == "d":
        return 2 | first << 2, second + third
    if event == "t":
        return 4, first + second + third
    return 0, first + second + third + 1


_MOVES = [[(field, *_advance(b, event)) for field, event in enumerate(("walk", "walk", "s", "d", "t", "hr"))]
          for b in range(8)]


def _batter(r: Rates) -> tuple[float, list[list[tuple[int, float]]], list[float]]:
    """(아웃 확률, 주자 상황별 [(다음 상황, 확률)], 주자 상황별 기대득점)"""
    moves, runs = [], []
    for b in range(8):
        merged: dict[int, float] = {}
        for field, after, _ in _MOVES[b]:
            merged[after] = merged.get(after, 0) + r[field]
        moves.append([(after, chance) for after, chance in merged.items() if chance])
        runs.append(sum(r[field] * scored for field, _, scored in _MOVES[b]))
    return 1 - r.obp, moves, runs


def _innings(batters: list, seen: list | None = None) -> list[tuple[float, list[float]]]:
    """시작 타자마다 (이닝 기대득점, 다음 이닝 시작 타자의 분포).

    seen을 주면 시작 타자마다 [타순별 (타석 수, 주자 수 합)]을 채운다.
    """
    out = []
    for start in range(9):
        states = [[0.0] * 8 for _ in range(3)]
        states[0][0] = 1.0
        runs, ends, k, left = 0.0, [0.0] * 9, start, 1.0
        counts = [[0.0, 0.0] for _ in range(9)]
        while left > 1e-7 and k < start + 200:
            out_chance, moves, value = batters[k % 9]
            after = [[0.0] * 8 for _ in range(3)]
            for outs in range(3):
                target = after[outs]
                for b, chance in enumerate(states[outs]):
                    if not chance:
                        continue
                    if seen is not None:
                        counts[k % 9][0] += chance
                        counts[k % 9][1] += chance * b.bit_count()
                    runs += chance * value[b]
                    for new, move in moves[b]:
                        target[new] += chance * move
                    if outs < 2:
                        after[outs + 1][b] += chance * out_chance
                    else:
                        ends[(k + 1) % 9] += chance * out_chance
                        left -= chance * out_chance
            states, k = after, k + 1
        out.append((runs, ends))
        if seen is not None:
            seen.append(counts)
    return out


def _game(table: list[tuple[float, list[float]]], first: int = 0) -> tuple[float, list[float]]:
    """(9이닝 기대득점, 타자마다 이닝을 시작하는 횟수)"""
    now, total, starts = [0.0] * 9, 0.0, [0.0] * 9
    now[first] = 1.0
    for _ in range(INNINGS):
        total += sum(chance * runs for chance, (runs, _) in zip(now, table))
        starts = [a + b for a, b in zip(starts, now)]
        now = [sum(chance * ends[j] for chance, (_, ends) in zip(now, table)) for j in range(9)]
    return total, starts


def expected_runs(order: list[Rates]) -> float:
    return _game(_innings([_batter(r) for r in order]))[0]


def traffic(order: list[Rates]) -> tuple[list[float], list[float]]:
    """타순별 (경기당 타석, 타석에 설 때 평균 주자 수)"""
    seen: list = []
    _, starts = _game(_innings([_batter(r) for r in order], seen))
    times = [sum(starts[s] * seen[s][i][0] for s in range(9)) for i in range(9)]
    runners = [sum(starts[s] * seen[s][i][1] for s in range(9)) for i in range(9)]
    return times, [r / t if t else 0 for r, t in zip(runners, times)]


def best_order(players: list[Rates]) -> tuple[int, ...]:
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

    ranked = sorted(range(9), key=lambda i: -woba(players[i]))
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


def pick_nine(snap: Snapshot, rules: Rules, picks: dict[str, int]) -> tuple[Spot, ...]:
    """선발 9명. picks는 사용자가 고른 {자리: 선수 ID}. 9명을 채울 수 없으면 빈 값."""
    ready = {p.id: (p, r) for p in snap.players if p.on_first_team and p.active and not p.injured
             and (r := rates(p, snap, rules))}
    if len(ready) < 9:
        return ()
    order = sorted(ready, key=lambda id: (-woba(ready[id][1]), id))
    chosen: dict[str, int] = {}

    def main(id: int) -> str:
        return POSITIONS.get(ready[id][0].position, "?")

    def take(position: str, fits) -> None:
        if position not in chosen:
            if (id := next((id for id in order if id not in chosen.values() and fits(id)), None)) is not None:
                chosen[position] = id

    for position, id in picks.items():
        if id in ready and id not in chosen.values():
            chosen[position] = id
    picked = set(chosen)
    for position in FIELD:
        take(position, lambda id: main(id) == position)
    for position in FIELD:
        take(position, lambda id: _same_group(main(id), position))
    for position in (*FIELD, "DH"):
        take(position, lambda id: True)
    return tuple(Spot(position, *ready[chosen[position]], position != "DH" and main(chosen[position]) != position,
                      position in picked) for position in (*FIELD, "DH"))


def solve(snap: Snapshot, rules: Rules, picks: dict[str, int]) -> Lineup | None:
    spots = pick_nine(snap, rules, picks)
    if not spots:
        return None
    order = [spots[i] for i in best_order([s.rates for s in spots])]
    line = [s.rates for s in order]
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
    bench.sort(key=lambda p: (-woba(rates(p, snap, rules)), p.id))
    return Lineup(
        tuple(Slot(s.position, s.player, s.rates, s.check, s.picked, i + 1, times[i], runners[i], tuple(sorted(close[i])))
              for i, s in enumerate(order)),
        runs, expected_runs(sorted(line, key=lambda r: -woba(r))), tuple(bench))
