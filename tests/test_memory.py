from ootp_assistant.game.memory import Memory, decode_text


def test_decodes_korean_escape():
    assert decode_text(b"\x01ae40\x01\x00zz") == "김"


def test_decodes_plain_and_mixed_text():
    assert decode_text(b"KIA \x01d0c0,c774\x01!\x00") == "KIA 타이!"
    assert decode_text(b"Lopez\x00") == "Lopez"


def test_text_read_does_not_cross_into_unreadable_page():
    page = b"x" * 4090 + b"abc\x00zz"
    mem = Memory(lambda a, n: page[a - 0x10000:a - 0x10000 + n] if a + n <= 0x11000 else None)
    assert mem.text(0x10000 + 4090) == "abc"


def test_vector_with_absurd_count_is_empty():
    mem = Memory(lambda a, n: b"\xff" * n)
    assert mem.vector(0x10000, 100) == []
