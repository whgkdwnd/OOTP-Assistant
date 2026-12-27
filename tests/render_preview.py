"""예시 데이터로 창을 그려 이미지로 저장한다. 사용법: python tests/render_preview.py 폴더"""
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "src")]

from PySide6.QtGui import QFontInfo, QFontMetricsF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from builders import batting, down, pitching, player, snapshot, up  # noqa: E402
from ootp_assistant.config import Rules  # noqa: E402
from ootp_assistant.diagnose import Diagnosis, Ranked, Standing, Target, Weakness  # noqa: E402
from ootp_assistant.recommend import recommend  # noqa: E402
from ootp_assistant.store import Recent  # noqa: E402
from ootp_assistant.ui.style import font  # noqa: E402
from ootp_assistant.ui.window import DIAGNOSIS, OverlayWindow  # noqa: E402
from ootp_assistant.worker import Result  # noqa: E402


def pitcher(name, ip, era, g, gs, first=True):
    return player("P", pitching(ip, era, g, gs), first=first, name=name)


def result(players, recents=None, demoted=None, day=date(2026, 6, 17), **kw):
    snap = replace(snapshot(*players), team_name="KIA 타이거즈", date=day,
                   clubs=((1, "KIA"), (3, "두산"), (4, "LG"), (5, "한화")))
    return Result(snap, recommend(snap, recents or {}, Rules()), recents or {}, demoted or {}, **({"needs_name": False} | kw))


def mid_season():
    a, b = down("1B", 117, .580, name="최태완"), up("1B", 145, 1.050, name="정해원")
    c = down("2B", 134, .469, name="로드리게스 데이비슨")
    d = replace(up("SS", 139, 1.116, name="양정율"), first=batting(3, .0))
    slump, watch = down("CF", 200, .850, name="김호령"), up("RF", 12, 1.200, name="김지용")
    players = [a, b, c, d, pitcher("황동하", 32, 7.2, 7, 7), pitcher("홍민규", 44 + 2 / 3, 2.1, 8, 8, False),
               pitcher("곽도규", 6 + 1 / 3, 12.79, 6, 0), pitcher("손우석", 6, 0, 5, 0, False), slump, watch]
    for name, pos, pa, ops, hurt in (("김선빈", "2B", 180, .610, False), ("윤도현", "2B", 60, .540, True),
                                     ("김태군", "C", 150, .700, False), ("나성범", "RF", 210, .880, False),
                                     ("최형우", "DH", 220, .850, False), ("김도영", "3B", 230, 1.010, False)):
        players.append(player(pos, batting(pa, ops), name=name, injured=hurt))
    players = [replace(p, club_id=1) for p in players]
    lines = {a: batting(40, .41), b: batting(44, 1.2), c: batting(0, None), d: batting(50, 1.1), slump: batting(40, .5)}
    found = diagnosis()
    made = result(players, {p.id: Recent(line, 14) for p, line in lines.items()}, {d.id: 12}, diagnosis=found)
    rivals = tuple(t.player for w in found.weaknesses for t in w.rival_first + w.rival_farm)
    return replace(made, snap=replace(made.snap, rivals=rivals))


def diagnosis():
    def s(ops, rank):
        return Standing(batting(100, ops), rank, 10)

    def t(name, pa, ops, club, first, peers=0, blocked=False):
        return Target(replace(player("2B", batting(pa, ops), first=first, name=name), club_id=club), .1, peers, blocked)

    second = Weakness("2B", "진짜 약점", s(.520, 9), s(.610, 8), (t("박민수", 88, .910, 1, False),),
                      (t("김철수", 150, .860, 3, True, 2), t("최영호", 140, .845, 5, True, 1)),
                      (t("이준호", 95, .980, 4, False, 0, True), t("강민재", 80, .940, 5, False),
                       t("로드리게스 데이비슨", 70, .925, 3, False, 0, True)))
    bullpen = Weakness("RP", "일시 부진", Standing(pitching(40, 6.8), 10, 10), Standing(pitching(200, 4.1), 4, 10), (), (), ())
    middle = [("SP", 7, 6), ("C", 6, 7), ("LF", 6, 5), ("DH", 5, 6), ("RF", 5, 4), ("1B", 4, 5)]
    strong = [("3B", 1, 1), ("CF", 2, 3), ("SS", 3, 4)]
    return Diagnosis((second, bullpen), tuple(Ranked(n, s(.9, r), s(.9, q)) for n, r, q in strong), 14, True,
                     tuple(Ranked(n, s(.75, r), s(.75, q)) for n, r, q in middle))


def early_season(**kw):
    return result([down("1B", 17, .180, name="최태완"), up("1B", 45, 1.050, name="정해원"),
                   pitcher("황동하", 12, 9., 3, 3), pitcher("홍민규", 14 + 2 / 3, 0, 2, 2, False)],
                  day=date(2026, 4, 17), **kw)


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    for strong in (False, True):
        made = font(14, strong)
        info, metrics = QFontInfo(made), QFontMetricsF(made)
        widths = [round(metrics.horizontalAdvance(t), 2) for t in ("111", "000", "가나다")]
        print(app.platformName(), info.family(), info.styleName(), info.weight(), widths, app.devicePixelRatio())
        assert info.family().startswith("Pretendard") and widths[0] == widths[1], "글꼴이 적용되지 않음"
    for name, shown, tab in (("entry", mid_season(), None), ("diagnosis", mid_season(), DIAGNOSIS),
                             ("base", mid_season(), DIAGNOSIS), ("added", mid_season(), DIAGNOSIS), ("early", early_season(), None), ("name", early_season(needs_name=True), None)):
        window = OverlayWindow()
        window.show_result(shown)
        if tab:
            window.choose_tab(tab)
        if name == "base":
            window._choose_base("2B", next(p.id for p in shown.snap.players if p.name.startswith("로드리게스")))
        if name == "added":
            snap = shown.snap
            for wanted in ("이준호", "양정율"):
                window._picks.add(snap.save_key, "2B", next(p.id for p in snap.players + snap.rivals if p.name == wanted))
            window._render()
            window.add_box().button.click()
            window.add_box().field.setText("김")
        window.show()
        app.processEvents()
        window.grab().save(str(folder / f"{name}.png"))
        window.hide()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
