"""CHANGELOG.md against the package version and the git history.

The newest numbered heading must equal the version in pyproject.toml and __init__.py,
[Unreleased] must carry no date, every bullet under [Unreleased] and [1.0.0] must name
the pull request (or issue) that added it, and every merged pull request must be named.
When the full git history is available (not in a shallow CI checkout), the merge
commits, the date of the 0.1.0 foundation and the 1.0.0 date are read from git and
compared.
"""

import re
import subprocess
import tomllib
from pathlib import Path

import pytest

import partner_followup

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
HEADING = re.compile(r"^## \[(?P<name>[^\]]+)\](?: - (?P<date>\d{4}-\d{2}-\d{2}))?$", re.M)
# Pull requests #21 to #37 were merged before this changelog was rewritten; the
# foundation (0.1.0) went straight to main before any of them. All of them, and the
# issues after them, shipped in 1.0.0.
MERGED_PRS = set(range(21, 38))
RELEASE_ISSUES = {18, 19, 20}
PULL_REQUEST_SECTIONS = ("Unreleased", "1.0.0")


def sections() -> dict[str, str]:
    found = list(HEADING.finditer(CHANGELOG))
    out = {}
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(CHANGELOG)
        out[m.group("name")] = CHANGELOG[m.end():end]
    return out


def headings() -> list[tuple[str, str | None]]:
    return [(m.group("name"), m.group("date")) for m in HEADING.finditer(CHANGELOG)]


def bullets(text: str) -> list[str]:
    items, current = [], None
    for line in text.splitlines():
        if line.startswith("- "):
            current = [line[2:].strip()]
            items.append(current)
        elif line.startswith("  ") and current is not None:
            current.append(line.strip())
        else:
            current = None
    return [" ".join(parts) for parts in items]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout


def test_headings_are_unreleased_then_1_0_0_then_0_1_0():
    assert headings() == [("Unreleased", None), ("1.0.0", "2026-12-06"),
                          ("0.1.0", "2026-12-05")]


def test_unreleased_holds_only_changes_made_after_the_release():
    # Empty right after a release ("Nothing yet."); after that, bullets under the
    # Added, Changed and Fixed headings, each naming an issue numbered after #40,
    # the pull request that shipped 1.0.0.
    text = sections()["Unreleased"].strip()
    if text == "Nothing yet.":
        return
    assert set(re.findall(r"^### (.+)$", text, re.M)) <= {"Added", "Changed", "Fixed"}
    for item in bullets(text):
        numbers = [int(n) for n in re.findall(r"#(\d+)", item)]
        assert numbers and min(numbers) > 40, item


def test_version_is_1_0_0():
    assert partner_followup.__version__ == "1.0.0"



def test_latest_version_matches_pyproject_and_package():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    numbered = [name for name, _ in headings() if name != "Unreleased"]
    assert numbered[0] == pyproject["project"]["version"] == partner_followup.__version__


def test_every_heading_has_a_link_at_the_bottom():
    for name, _ in headings():
        assert re.search(rf"^\[{re.escape(name)}\]: https://github\.com/\S+$", CHANGELOG, re.M)


def test_released_sections_use_keep_a_changelog_groups():
    allowed = {"Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"}
    for name, body in sections().items():
        groups = re.findall(r"^### (.+)$", body, re.M)
        assert set(groups) <= allowed
        if name != "Unreleased":
            assert groups, name


def test_every_bullet_since_0_1_0_names_its_pull_request():
    for name in PULL_REQUEST_SECTIONS:
        for item in bullets(sections()[name]):
            assert re.search(r"\((?:#\d+|issue #\d+)\)$", item), item


def test_1_0_0_names_every_merged_pull_request_and_issue():
    body = sections()["1.0.0"]
    assert MERGED_PRS <= {int(n) for n in re.findall(r"\(#(\d+)\)", body)}
    assert RELEASE_ISSUES <= {int(n) for n in re.findall(r"\(issue #(\d+)\)", body)}


def test_release_notes_are_linked_and_exist():
    assert "[docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md)" in sections()["1.0.0"]
    assert (ROOT / "docs" / "RELEASE_NOTES.md").is_file()


def test_0_1_0_names_no_pull_request():
    assert not re.search(r"#\d+", sections()["0.1.0"])


def full_history() -> bool:
    try:
        return git("rev-parse", "--is-shallow-repository").strip() == "false"
    except (OSError, subprocess.CalledProcessError):
        return False


@pytest.mark.skipif(not full_history(), reason="needs the full git history")
def test_merged_pull_requests_match_git_history():
    """Every merge in git is in the changelog, by PR number or by its branch's issue."""
    log = git("log", "--merges", "--format=%s")
    merges = re.findall(r"^Merge pull request #(\d+) from [^/]+/issue-(\d+)-", log, re.M)
    assert MERGED_PRS <= {int(pr) for pr, _ in merges}
    since = "".join(sections()[name] for name in PULL_REQUEST_SECTIONS)
    for pr, issue in merges:
        assert f"(#{pr})" in since or f"(issue #{issue})" in since, pr


@pytest.mark.skipif(not full_history(), reason="needs the full git history")
def test_1_0_0_date_is_the_date_of_the_version_bump():
    """The 1.0.0 heading is dated the day the version was set to 1.0.0 in pyproject."""
    bumps = git("log", "-S", 'version = "1.0.0"', "--format=%ad", "--date=short",
                "--", "pyproject.toml").split()
    if not bumps:
        pytest.skip("the version bump is not committed yet")
    assert bumps[-1] == dict(headings())["1.0.0"]


@pytest.mark.skipif(not full_history(), reason="needs the full git history")
def test_0_1_0_date_is_the_foundation_commit_date():
    first_merge = git("log", "--merges", "--reverse", "--format=%H").split()[0]
    foundation = git("rev-parse", f"{first_merge}^1").strip()
    assert git("log", "-1", "--format=%ad", "--date=short", foundation).strip() == "2026-12-05"
    assert foundation.startswith("b1ef5d1")
    assert "[0.1.0]: https://github.com/jamestotototo8-sudo/partner-followup/tree/b1ef5d1" \
        in CHANGELOG
