import sys

from tradingbot import __main__ as m


def test_gate_command_runs(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BOT_DB", str(tmp_path / "t.db"))
    monkeypatch.setattr(sys, "argv", ["x", "gate", "--db", str(tmp_path / "t.db")])
    m.main()
    assert "Strategies" in capsys.readouterr().out
