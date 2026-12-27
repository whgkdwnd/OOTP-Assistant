"""앱 전체가 공유하는 데이터 타입."""
from __future__ import annotations

import datetime
from dataclasses import astuple, dataclass


class _Addable:
    def __add__(self, other):
        return type(self)(*(a + b for a, b in zip(astuple(self), astuple(other), strict=True)))

    def __sub__(self, other):
        return type(self)(*(a - b for a, b in zip(astuple(self), astuple(other), strict=True)))


@dataclass(frozen=True)
class BattingLine(_Addable):
    pa: int = 0
    ab: int = 0
    h: int = 0
    d: int = 0
    t: int = 0
    hr: int = 0
    bb: int = 0
    k: int = 0
    hp: int = 0
    sf: int = 0

    @property
    def ops(self) -> float | None:
        reached = self.ab + self.bb + self.hp + self.sf
        if not self.ab or not reached:
            return None
        bases = self.h + self.d + 2 * self.t + 3 * self.hr
        return (self.h + self.bb + self.hp) / reached + bases / self.ab


@dataclass(frozen=True)
class PitchingLine(_Addable):
    outs: int = 0
    er: int = 0
    ha: int = 0
    bb: int = 0
    k: int = 0
    g: int = 0
    gs: int = 0

    @property
    def era(self) -> float | None:
        return self.er * 27 / self.outs if self.outs else None


Line = BattingLine | PitchingLine


@dataclass(frozen=True)
class Player:
    id: int
    name: str
    age: int
    position: int  # 1=P 2=C 3=1B 4=2B 5=3B 6=SS 7=LF 8=CF 9=RF 10=DH
    on_first_team: bool
    active: bool
    injured: bool
    first: Line | None  # 올해 KBO 정규시즌
    farm: Line | None  # 올해 산하 리그 정규시즌
    club_id: int = 0  # 소속 1군 구단. 2군 선수도 모구단 ID


@dataclass(frozen=True)
class LeagueTotals:
    batting: BattingLine
    pitching: PitchingLine


@dataclass(frozen=True)
class Snapshot:
    save_key: str
    date: datetime.date
    team_id: int
    team_name: str
    players: tuple[Player, ...]
    first_league: LeagueTotals
    farm_league: LeagueTotals
    rivals: tuple[Player, ...] = ()  # 다른 KBO 구단의 1군과 2군 선수
    clubs: tuple[tuple[int, str], ...] = ()  # 선수가 있는 KBO 구단의 (ID, 이름)
    rivals_ok: bool = True  # False면 다른 구단의 기록이 이상해서 비워두었다
