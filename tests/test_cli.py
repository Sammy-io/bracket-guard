import builtins

import cli


def test_decision_ignores_powershell_bom(monkeypatch):
    monkeypatch.setattr(builtins, "input", lambda *_: "﻿a")
    assert cli.ask_decision() == ("approved", None)


def test_decision_closed_input_rejects_with_message(monkeypatch, capsys):
    def closed(*_):
        raise EOFError
    monkeypatch.setattr(builtins, "input", closed)
    assert cli.ask_decision()[0] == "rejected"
    assert "Nothing was sent" in capsys.readouterr().out


def test_audio_input_is_copied_and_missing_file_is_a_clean_error(tmp_path, capsys):
    src = tmp_path / "note.wav"
    src.write_bytes(b"RIFF" + b"\0" * 2000)
    copy = cli._copy_input(str(src), "Voice note")
    assert copy and copy != str(src) and src.exists()          # the reader deletes the copy, not your file
    assert cli._copy_input(None, "Voice note") is None
    assert cli._copy_input(str(tmp_path / "gone.wav"), "Voice note") is False
    assert "Voice note not found" in capsys.readouterr().out
    assert cli.main(["--audio", str(tmp_path / "gone.wav"), "--db", str(tmp_path / "x.db")]) == 2
