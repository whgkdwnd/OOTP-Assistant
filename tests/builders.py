"""추천 테스트용 선수. 리그 평균은 OPS .750, ERA 4.50이다."""
from datetime import date
from itertools import count

from ootp_assistant.models import BattingLine, LeagueTotals, PitchingLine, Player, Snapshot

POS = {"P": 1, "C": 2, "1B": 3, "2B": 4, "3B": 5, "SS": 6, "LF": 7, "CF": 8, "RF": 9, "DH": 10}
_ids = count(1)


class Bat(BattingLine):
    """OPS를 직접 정할 수 있는 기록."""
    fixed = None

    @property
    def ops(self):
        return self.fixed


def batting(pa, ops):
    line = Bat(pa=pa, ab=pa)
    object.__setattr__(line, "fixed", ops)
    return line


def pitching(ip, era, g=4, gs=0):
    outs = round(ip * 3)
    return PitchingLine(outs=outs, er=era * outs / 27, g=g, gs=gs)


def player(pos, line, first=True, name=None, **kw):
    id = next(_ids)
    base = dict(id=id, name=name or f"선수{id}", age=25, position=POS[pos], on_first_team=first, active=first,
                injured=False, first=line if first else None, farm=None if first else line)
    return Player(**(base | kw))


def up(pos, pa=100, ops=1.100, **kw):
    return player(pos, batting(pa, ops), first=False, **kw)


def down(pos, pa=100, ops=.400, **kw):
    return player(pos, batting(pa, ops), **kw)


AVERAGE = LeagueTotals(batting(1000, .750), pitching(1000, 4.5))


def snapshot(*players, first=AVERAGE, farm=AVERAGE):
    return Snapshot("A.lg", date(2026, 4, 17), 1, "KIA", players, first, farm)
