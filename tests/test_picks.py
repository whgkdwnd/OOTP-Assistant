from ootp_assistant.ui.picks import Picks


def test_add_remove_and_keep_after_restart(tmp_path):
    file = tmp_path / "added.json"
    p = Picks(file)
    p.add("A.lg", "2B", 5); p.add("A.lg", "2B", 7); p.add("A.lg", "2B", 5); p.add("B.lg", "2B", 9)
    p.remove("A.lg", "2B", 7); p.remove("A.lg", "SS", 1)
    again = Picks(file)
    assert (again.of("A.lg"), again.of("B.lg"), again.of("C.lg")) == ({"2B": (5,)}, {"2B": (9,)}, {})


def test_unknown_save_is_not_written(tmp_path):
    file = tmp_path / "added.json"
    p = Picks(file)
    p.add("unknown", "2B", 5)
    assert p.of("unknown") == {"2B": (5,)}
    assert Picks(file).of("unknown") == {}


def test_bad_file_and_no_file(tmp_path):
    file = tmp_path / "added.json"
    for text in ("", "[]", '{"A.lg": 3}', '{"A.lg": {"2B": ["x"]}}'):
        file.write_text(text)
        assert Picks(file).of("A.lg") == {}
    p = Picks(None)
    p.add("A.lg", "2B", 5)
    assert p.of("A.lg") == {"2B": (5,)}


def test_set_replaces_and_clears(tmp_path):
    file = tmp_path / "added.json"
    p = Picks(file)
    p.set("A.lg", "타순 2B", 5); p.set("A.lg", "타순 2B", 7); p.add("A.lg", "2B", 1)
    assert Picks(file).lineup("A.lg") == {"2B": 7}
    p.set("A.lg", "타순 2B", None)
    assert Picks(file).lineup("A.lg") == {} and Picks(file).of("A.lg") == {"2B": (1,)}
