"""최근 성적으로 우리 팀의 약점을 찾고 보강 후보를 고른다. 게임과 화면을 모르는 순수 함수만 둔다."""
from dataclasses import dataclass

from .config import Rules
from .models import BattingLine, Line, PitchingLine, Player, Snapshot
from .recommend import POSITIONS, better, enough, min_gap, rate, role, role_of, sample_size, score, season_line
from .store import LeagueRecent

ROLES = ("SP", "RP", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH")
REAL, SEASON, SLUMP = "진짜 약점", "시즌 약점", "일시 부진"
CLUBS = 10
MIN_STARTS = 3  # 다른 포지션 선수가 이만큼 선발로 나왔으면 그 자리 선수로 본다
MIN_CLUBS = 6  # 10개 구단 중 5개 이상의 기록이 부족하면 순위를 매기지 않는다


@dataclass(frozen=True)
class Standing:
    line: Line
    rank: int
    clubs: int  # 순위를 매긴 구단 수


@dataclass(frozen=True)
class Target:
    player: Player
    gap: float  # 우리 주전보다 보정 성적이 좋은 정도
    peers: int  # 그 구단 1군에서 기준을 넘는 같은 역할의 선수 수
    blocked: bool  # 2군 선수인데 그 구단 1군에 더 나은 선수가 있다


@dataclass(frozen=True)
class Weakness:
    role: str
    kind: str
    recent: Standing | None
    season: Standing | None
    own_farm: tuple[Target, ...]
    rival_first: tuple[Target, ...]
    rival_farm: tuple[Target, ...]
    has_regular: bool = True  # 후보와 비교할 우리 1군 선수가 있다


@dataclass(frozen=True)
class Ranked:
    """약점이 아닌 포지션의 순위."""
    role: str
    recent: Standing | None
    season: Standing | None


@dataclass(frozen=True)
class Diagnosis:
    weaknesses: tuple[Weakness, ...] = ()
    strengths: tuple[Ranked, ...] = ()
    days: int = 0  # 최근 기록의 실제 기간. 0이면 아직 수집 중
    ranked: bool = False  # 순위를 매긴 역할이 하나라도 있다
    others: tuple[Ranked, ...] = ()  # 약점도 강점도 아닌 포지션. 순위가 낮은 순


def _share(limit: int, clubs: int) -> int:
    """10개 구단 기준인 약점·강점 범위를 실제로 순위를 매긴 구단 수에 맞춘다."""
    return max(1, limit * clubs // CLUBS)


def kind(now: int | None, season: int | None, now_clubs: int, season_clubs: int, rules: Rules) -> str | None:
    """최근 순위와 시즌 순위로 약점의 종류를 정한다. 약점이 아니면 None."""
    weak_season = season is not None and season > season_clubs - _share(rules.weak_clubs, season_clubs)
    if now is None:
        return SEASON if weak_season else None
    if now <= now_clubs - _share(rules.weak_clubs, now_clubs):
        return None
    return REAL if weak_season else SLUMP


def _standings(snap: Snapshot, lines: dict[int, Line], rules: Rules) -> dict[str, Standing]:
    """역할별 우리 팀의 리그 순위. 주 포지션이 같은 선수들의 KBO 기록을 구단별로 합친다."""
    totals: dict[str, dict[int, Line]] = {}
    for p in snap.players + snap.rivals:
        if line := lines.get(p.id):
            clubs = totals.setdefault(role_of(p.position, p.first), {})
            empty = PitchingLine() if isinstance(line, PitchingLine) else BattingLine()
            clubs[p.club_id] = clubs.get(p.club_id, empty) + line
    out = {}
    for name, clubs in totals.items():
        rated = {club: line for club, line in clubs.items()
                 if enough(line, rules.min_pa, rules.min_ip) and rate(line) is not None}
        mine = rated.get(snap.team_id)
        if mine and len(rated) >= MIN_CLUBS:
            ahead = sum(better(mine, rate(line), rate(mine)) > 0 for line in rated.values())
            out[name] = Standing(mine, ahead + 1, len(rated))
    return out


def starts_at(p: Player, name: str) -> int:
    """올해 KBO에서 그 포지션에 선발로 나온 경기 수."""
    return next((n for position, n in p.starts if POSITIONS.get(position) == name), 0) if p.position != 1 else 0


class Market:
    """역할별 우리 1군 선수와, 그 선수보다 나은 보강 후보."""

    def __init__(self, snap: Snapshot, rules: Rules):
        self._team, self._rules = snap.team_id, rules
        everyone = snap.players + snap.rivals
        self._scores = {p.id: s for p in everyone if (s := score(p, snap, rules)) is not None}
        self._ours = [p for p in snap.players if p.on_first_team and p.id in self._scores]
        self._by_role: dict[str, list[Player]] = {}
        for p in everyone:
            if p.id in self._scores:
                self._by_role.setdefault(role(p), []).append(p)

    def regulars(self, name: str) -> tuple[Player, ...]:
        """우리 1군 선수. 그 자리에 선발로 많이 나온 순, 같으면 시즌 타석(이닝) 순이라 첫 번째가 주전이다."""
        found = [p for p in self._ours if role(p) == name or starts_at(p, name) >= MIN_STARTS]
        return tuple(sorted(found, key=lambda p: (-starts_at(p, name), -sample_size(p.first), p.id)))

    def gap(self, base: Player, p: Player) -> float | None:
        """p의 보정 성적이 base보다 좋은 정도. 비교할 기록이 없으면 None."""
        if base.id not in self._scores or p.id not in self._scores:
            return None
        return better(base.first, self._scores[p.id], self._scores[base.id])

    def targets(self, name: str, base: Player) -> tuple[tuple[Target, ...], tuple[Target, ...], tuple[Target, ...]]:
        """base보다 뚜렷하게 나은 (우리 2군, 상대 1군, 상대 2군) 선수."""
        rules, scores = self._rules, self._scores

        def gap(p: Player) -> float:
            return better(base.first, scores[p.id], scores[base.id])

        proven = [p for p in self._by_role.get(name, ())
                  if not p.injured and enough(season_line(p), rules.min_pa, rules.min_ip)]
        good = [p for p in proven if gap(p) >= min_gap(p, rules)]

        def target(p: Player) -> Target:
            first_team = [q for q in proven if q.on_first_team and q.club_id == p.club_id]
            blocked = not p.on_first_team and any(better(q.first, scores[q.id], scores[p.id]) > 0 for q in first_team)
            return Target(p, gap(p), sum(q in good for q in first_team), blocked)

        def pick(own: bool, on_first: bool) -> tuple[Target, ...]:
            found = [target(p) for p in good if (p.club_id == self._team) == own and p.on_first_team == on_first]
            if not own:  # 내줄 여유가 있어 보이는 구단의 선수를 먼저 본다
                found.sort(key=lambda t: (not (t.peers >= 2 if on_first else t.blocked), -t.gap, t.player.id))
            else:
                found.sort(key=lambda t: (-t.gap, t.player.id))
            return tuple(found[:rules.max_targets])

        return pick(True, False), pick(False, True), pick(False, False)


def diagnose(snap: Snapshot, recent: LeagueRecent | None, rules: Rules) -> Diagnosis:
    everyone = snap.players + snap.rivals
    season = _standings(snap, {p.id: p.first for p in everyone if p.first}, rules)
    now = _standings(snap, recent.lines, rules) if recent else {}
    market = Market(snap, rules)
    weaknesses, strengths, others = [], [], []
    for name in ROLES:
        r, s = now.get(name), season.get(name)
        found = kind(r and r.rank, s and s.rank, r.clubs if r else 0, s.clubs if s else 0, rules)
        if found:
            regulars = market.regulars(name)
            own_farm, rival_first, rival_farm = market.targets(name, regulars[0]) if regulars else ((), (), ())
            if found == SLUMP:  # 트레이드까지 서두를 근거가 약하다
                rival_first = rival_farm = ()
            weaknesses.append(Weakness(name, found, r, s, own_farm, rival_first, rival_farm,
                                       bool(regulars)))
        elif r and r.rank <= _share(rules.strong_clubs, r.clubs):
            strengths.append(Ranked(name, r, s))
        elif r or s:
            others.append(Ranked(name, r, s))
    order = (REAL, SEASON, SLUMP)
    weaknesses.sort(key=lambda w: (order.index(w.kind), -(w.recent or w.season).rank))
    strengths.sort(key=lambda s: s.recent.rank)
    others.sort(key=lambda o: -(o.recent or o.season).rank)
    return Diagnosis(tuple(weaknesses), tuple(strengths), recent.days if recent else 0, bool(season or now),
                     tuple(others))
