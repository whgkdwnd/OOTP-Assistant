from ootp_assistant.config import Rules, Settings, load_settings


def test_creates_default_file(tmp_path):
    path = tmp_path / "settings.toml"
    assert load_settings(path) == (Settings(), None)
    assert path.exists()
    assert load_settings(path) == (Settings(), None)


def test_reads_changes_and_keeps_other_defaults(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_text('hotkey = "F4"\n[rules]\nfarm_ops = 0.9\n', encoding="utf-8")
    settings, warning = load_settings(path)
    assert (settings.hotkey, settings.rules, warning) == ("F4", Rules(farm_ops=0.9), None)


def test_broken_settings_file_uses_defaults_with_warning(tmp_path):
    path = tmp_path / "settings.toml"
    for text in ("hotkey = ", 'hotkey = "Q"', "[rules]\nprior_pa = 'a'", "[rules]\nnope = 1",
                 "[rules]\nprior_pa = -1", "rules = 3"):
        path.write_text(text, encoding="utf-8")
        settings, warning = load_settings(path)
        assert settings == Settings(), text
        assert "기본값" in warning
        assert path.read_text(encoding="utf-8") == text  # 사용자가 고칠 수 있게 그대로 둔다
