"""scripts/screenshot_runs.py and the two images it writes into docs/.

The browser step needs Playwright and Chrome, so it is not run here. What is
tested is everything that decides what the pictures show: the markdown renderer
(on inputs worked out by hand), that the run-summary page is built from the
daily job's own --summary output with the workflow's flags, that the replay page
holds the committed full-log tables and nothing invented, and that the README
embeds both images with captions naming their data.
"""

import importlib.util
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "screenshot_runs.py"
README = ROOT / "README.md"
WORKFLOW = ROOT / ".github" / "workflows" / "daily.yml"

_spec = importlib.util.spec_from_file_location("screenshot_runs", SCRIPT)
shots = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shots)


# ---- markdown renderer -------------------------------------------------------

def test_table_becomes_header_and_body_rows():
    md = "| File | Rows |\n|---|---|\n| a.csv | 12 |\n| b.csv | 3 |\n"
    assert shots.md_to_html(md) == (
        "<table><thead><tr><th>File</th><th>Rows</th></tr></thead>"
        "<tbody><tr><td>a.csv</td><td>12</td></tr><tr><td>b.csv</td><td>3</td></tr></tbody></table>")


def test_headings_paragraphs_and_lists():
    md = "# Title\n\nfirst line\nsecond line\n\n## Part\n\n- `a.csv`\n- b\n"
    assert shots.md_to_html(md) == (
        "<h1>Title</h1>\n<p>first line second line</p>\n<h2>Part</h2>\n"
        "<ul><li><code>a.csv</code></li><li>b</li></ul>")


def test_text_is_escaped_and_arrows_survive():
    # partner names or reasons with < & > must show as text, not become markup
    out = shots.md_to_html("| Step | Why |\n|---|---|\n| a -> b | <script> & co |\n")
    assert "<td>a -&gt; b</td>" in out
    assert "<td>&lt;script&gt; &amp; co</td>" in out
    assert "<script>" not in out


def test_bold_is_rendered():
    assert shots.md_to_html("a **b** c") == "<p>a <strong>b</strong> c</p>"


# ---- run summary page ----------------------------------------------------------

def test_summary_uses_the_workflow_flags():
    run_line = next(l.strip() for l in WORKFLOW.read_text(encoding="utf-8").splitlines()
                    if l.strip().startswith("run: python -m partner_followup daily"))
    for flag in ("--as-of", "--out", "--summary"):
        assert flag in run_line
    assert shots.AS_OF in WORKFLOW.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def summary_md(tmp_path_factory):
    return shots.daily_summary(shots.AS_OF, tmp_path_factory.mktemp("shot"))


def test_summary_is_the_published_digest(summary_md, tmp_path_factory):
    work = tmp_path_factory.mktemp("again")
    shots.daily_summary(shots.AS_OF, work)
    digest = (work / "runs" / shots.AS_OF / "digest.md").read_text(encoding="utf-8")
    assert summary_md == digest


def test_summary_page_shows_the_figures_the_readme_quotes(summary_md):
    page = shots.summary_page(shots.AS_OF, summary_md)
    assert "<h2>Follow-ups due on 2026-12-04: 8</h2>" in page
    # the most overdue partner, its due date and business days overdue
    assert ("<td>Kestrel Launch Lab</td><td>kb</td><td>contacted</td><td>50</td>"
            "<td>2026-11-18</td><td>11</td>") in page
    # 8 follow-up rows: count the rows of the table under that heading
    queue = page.split("Follow-ups due on")[1].split("</table>")[0]
    assert queue.count("<tr>") == 1 + 8
    # reconciliation rows 12 = 12 + 0 + 0, 46 = 46 + 0 + 0, 25 = 25 + 0 + 0
    for row in ("<td>partners.csv</td><td>12</td><td>12</td><td>0</td><td>0</td>",
                "<td>stages.csv</td><td>46</td><td>46</td><td>0</td><td>0</td>",
                "<td>contacts.csv</td><td>25</td><td>25</td><td>0</td><td>0</td>"):
        assert row in page
    assert "Invented demo data" in page
    assert "rendered locally" in page


# ---- replay page -----------------------------------------------------------------

def test_replay_excerpt_keeps_title_and_named_sections_only():
    md = "# T\n\nnote\n\n## A\n\nx\n\n## B\n\ny\n\n## C\n\nz\n"
    assert shots.replay_excerpt(md, ("A", "C")) == "# T\n\nnote\n\n## A\n\nx\n\n## C\n\nz\n"
    with pytest.raises(ValueError):
        shots.replay_excerpt(md, ("A", "missing"))


def test_replay_page_is_the_committed_full_log_tables():
    committed = shots.REPLAY_FILE.read_text(encoding="utf-8")
    page = shots.replay_page(committed)
    assert "31509 applications, 239595 events" in page
    assert "not partnership data" in page
    assert ("<td>Conversion (matured cohort vs naive)</td><td>12</td><td>12</td>"
            "<td>0</td><td>0</td><td>0</td>") in page
    assert ("<td>Median time in stage (Kaplan-Meier vs naive)</td><td>12</td><td>9</td>"
            "<td>0</td><td>3</td><td>0</td>") in page
    # first and last cutoff rows, copied from results/replay_full.md
    assert "<td>2016-01-31</td><td>2194</td><td>6.75</td><td>0.00</td>" in page
    assert "<td>2016-12-31</td><td>31509</td><td>0.67</td><td>0.60</td>" in page
    # the per-step and per-cutoff detail tables are left out of the picture
    assert "Closer counts per step" not in page


# ---- the committed images and the README --------------------------------------------

def _png_size(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
    return struct.unpack(">II", head[16:24])


@pytest.mark.parametrize("name, width", [("run_summary.png", 1400), ("replay_table.png", 1100)])
def test_images_are_committed_pngs_at_the_script_width(name, width):
    w, h = _png_size(ROOT / "docs" / name)
    assert w == width
    assert h > 500


def test_readme_embeds_both_images_with_captions():
    text = README.read_text(encoding="utf-8")
    for name in ("run_summary.png", "replay_table.png"):
        assert f"](docs/{name})" in text
    assert "python scripts/screenshot_runs.py" in text
    summary_caption = text.split("](docs/run_summary.png)")[1].split("\n\n")[1]
    assert "invented" in summary_caption and "2026-12-04" in summary_caption
    replay_caption = text.split("](docs/replay_table.png)")[1].split("\n\n")[1]
    assert "31,509" in replay_caption and "loan applications" in replay_caption
