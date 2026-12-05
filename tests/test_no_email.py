"""The app must never send email. Check that no code path could."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile(r"\b(smtplib|SMTP|sendmail|email\.mime|EmailMessage|send_message|yagmail|sendgrid|mailgun)\b")


def test_no_mail_sending_code_in_the_project():
    files = list((ROOT / "src").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
    assert files
    hits = [f"{p.relative_to(ROOT)}:{i}" for p in files
            for i, line in enumerate(p.read_text().splitlines(), 1) if FORBIDDEN.search(line)]
    assert hits == []


def test_dependencies_include_no_mail_library():
    text = (ROOT / "pyproject.toml").read_text().lower()
    for name in ("sendgrid", "yagmail", "mailgun", "smtp"):
        assert name not in text
