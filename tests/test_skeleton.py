"""Build step 1: the repo layout from CLAUDE.md exists and secrets stay out of git."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

LAYOUT = [
    "CLAUDE.md", "README.md", "requirements.txt", ".env.example", "app.py", "cli.py",
    "data/README.md", "core/tariffs.py", "core/forecast.py", "core/options.py", "core/db.py",
    "tools/meter_reader.py", "tools/weather.py", "tools/registry.py",
    "channels/base.py", "channels/web.py", "channels/whatsapp.py",
    "agent/loop.py", "agent/prompts.py", "reports/report.py",
    "docs/STATUS.md", "docs/technical-description.md",
]


def test_layout_exists():
    missing = [p for p in LAYOUT if not (ROOT / p).exists()]
    assert not missing, f"missing from layout: {missing}"


def test_env_is_gitignored():
    ignored = (ROOT / ".gitignore").read_text().split()
    for pattern in (".env", "*.db", "__pycache__/"):
        assert pattern in ignored


def test_env_example_has_only_empty_values():
    for line in (ROOT / ".env.example").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            key, _, value = line.partition("=")
            assert value.strip() == "", f"{key} must be empty in .env.example"
