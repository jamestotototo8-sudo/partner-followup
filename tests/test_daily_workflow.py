"""The scheduled workflow (.github/workflows/daily.yml) and the --summary option
it uses to post the daily job's digest to the GitHub Actions run summary.

GitHub shows whatever a step appends to the file named in $GITHUB_STEP_SUMMARY
as the run's summary page. These tests point --summary at a local file instead
and check that it receives exactly the digest the job published (or, when a
check fails, exactly the failure report), after anything already in the file.
The workflow file itself is checked as text: no YAML library is a dependency.
"""

import re
import shlex
from pathlib import Path

from partner_followup import daily_job
from partner_followup.cli import DEMO_FOLDER, main

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "daily.yml"
DAY = "2026-12-04"


def _workflow() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _run_line() -> str:
    lines = [l.strip() for l in _workflow().splitlines()
             if l.strip().startswith("run: python -m partner_followup daily")]
    assert len(lines) == 1
    return lines[0][len("run: "):]


# ---- --summary --------------------------------------------------------------

def test_summary_gets_the_published_digest_after_what_was_already_there(tmp_path):
    summary = tmp_path / "step_summary.md"
    summary.write_text("earlier step\n", encoding="utf-8")
    runs = tmp_path / "runs"
    assert main(["daily", "--out", str(runs), "--as-of", DAY, "--summary", str(summary)]) == 0
    digest = (runs / DAY / daily_job.DIGEST).read_text(encoding="utf-8")
    assert summary.read_text(encoding="utf-8") == "earlier step\n" + digest
    # What a reader of the run page sees first: the title, the demo label and the checks.
    assert digest.startswith(f"# Partner follow-up digest for {DAY}\n\n"
                             "Invented demo data: every figure in this digest is illustrative only.")
    assert "| contacts.csv | 25 | 25 | 0 | 0 | 25 (contacts) | ok |" in digest
    assert f"## Follow-ups due on {DAY}: 8" in digest


def test_summary_is_not_written_unless_asked(tmp_path):
    runs = tmp_path / "runs"
    assert main(["daily", "--out", str(runs), "--as-of", DAY]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["runs"]


def test_a_failed_check_puts_the_failure_report_in_the_summary(tmp_path, capsys):
    src = tmp_path / "source"
    src.mkdir()
    for name in ("partners.csv", "contacts.csv"):   # stages.csv left out
        (src / name).write_bytes((DEMO_FOLDER / name).read_bytes())
    summary = tmp_path / "step_summary.md"
    runs = tmp_path / "runs"
    code = main(["daily", "--source", str(src), "--out", str(runs), "--as-of", DAY,
                 "--summary", str(summary)])
    assert code == 1
    text = summary.read_text(encoding="utf-8")
    assert text == (runs / f"{DAY}.failed.md").read_text(encoding="utf-8")
    assert text.startswith(f"# Daily job for {DAY}: checks failed, nothing published")
    assert "stages.csv does not exist" in text
    assert not (runs / DAY).exists()


def test_a_malformed_date_is_refused_with_a_message(tmp_path, capsys):
    assert main(["daily", "--out", str(tmp_path / "runs"), "--as-of", "04/12/2026"]) == 1
    assert "--as-of must be a date written YYYY-MM-DD, not '04/12/2026'" in capsys.readouterr().err
    assert not (tmp_path / "runs").exists()


def test_the_workflow_command_run_locally_gives_the_same_summary_twice(tmp_path, monkeypatch):
    """Run the workflow's own command line, with $AS_OF and $GITHUB_STEP_SUMMARY
    filled in as GitHub would, twice; both summaries are the published digest."""
    texts = []
    for n in (1, 2):
        monkeypatch.chdir(tmp_path)
        summary = tmp_path / f"summary{n}.md"
        cmd = (_run_line().replace('"$AS_OF"', DAY)
               .replace('"$GITHUB_STEP_SUMMARY"', str(summary))
               .replace("--out runs", f"--out runs{n}"))
        argv = shlex.split(cmd)
        assert argv[:3] == ["python", "-m", "partner_followup"]
        assert main(argv[3:]) == 0
        texts.append(summary.read_text(encoding="utf-8"))
        assert texts[-1] == (tmp_path / f"runs{n}" / DAY / daily_job.DIGEST).read_text(
            encoding="utf-8")
    assert texts[0] == texts[1]


# ---- the workflow file ------------------------------------------------------

def test_workflow_runs_on_a_schedule_and_by_hand():
    text = _workflow()
    assert re.search(r'^\s+schedule:\n\s+- cron: "15 6 \* \* \*"', text, re.M)
    assert re.search(r"^\s+workflow_dispatch:", text, re.M)
    # Not on push or pull_request: that is ci.yml's job.
    assert not re.search(r"^\s+(push|pull_request):", text, re.M)


def test_workflow_uses_a_fixed_date_on_schedule_and_the_same_default_by_hand():
    text = _workflow()
    assert 'default: "2026-12-04"' in text
    assert "AS_OF: ${{ inputs.as_of || '2026-12-04' }}" in text
    assert '--as-of "$AS_OF"' in _run_line()
    # The input reaches the shell only through an environment variable, never
    # pasted into the script, so a crafted input cannot run commands.
    assert "${{ inputs" not in _run_line()


def test_workflow_uses_no_secrets_and_only_reads_the_repository():
    text = _workflow()
    assert "secrets." not in text and "GITHUB_TOKEN" not in text
    assert re.search(r"^permissions:\n  contents: read\n", text, re.M)
    assert "runs-on: ubuntu-latest" in text
    assert "--source" not in _run_line()   # the default source is the invented demo data


def test_workflow_posts_the_summary_and_uploads_the_outputs_even_on_failure():
    text = _workflow()
    assert '--summary "$GITHUB_STEP_SUMMARY"' in _run_line()
    assert "--out runs" in _run_line()
    upload = text[text.index("uses: actions/upload-artifact@v4") - 80:]
    assert "if: always()" in upload
    assert "path: runs/" in upload
    assert "if-no-files-found: error" in upload


def test_ci_still_runs_on_push_and_pull_request():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert re.search(r"^on:\n  push:\n  pull_request:\n", ci, re.M)


def test_readme_explains_the_summary_with_the_figures_the_job_gives(tmp_path):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "### Reading the scheduled run" in readme
    assert "**Daily job (demo data)**" in readme and "name: Daily job (demo data)" in _workflow()
    summary = tmp_path / "s.md"
    assert main(["daily", "--out", str(tmp_path / "runs"), "--as-of", DAY,
                 "--summary", str(summary)]) == 0
    data = summary.read_bytes()
    assert (data.count(b"\n"), len(data)) == (73, 3803)
    assert "73-line, 3,803-byte summary" in readme
