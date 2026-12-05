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
