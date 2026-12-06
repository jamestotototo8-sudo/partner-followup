"""The README architecture diagram and module table must match the code.

Rules checked here, all read from the source rather than typed in:

- every module in src/partner_followup/ has a row in the module table, with
  one sentence, and a box in the mermaid diagram;
- every import between two modules is an arrow between their boxes;
- every arrow between two module boxes is such an import, except arrows
  touching `db`, where data passes through the database instead;
- every box an arrow names is defined with a label, so a typo cannot add a
  stray empty box.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "partner_followup"
README = (ROOT / "README.md").read_text(encoding="utf-8")


def node_id(module: str) -> str:
    """Box id for a module: its name without surrounding underscores (__main__ -> main)."""
    return module.strip("_")


MODULES = sorted(p.stem for p in PACKAGE.glob("*.py"))


def imports_between_modules() -> set[tuple[str, str]]:
    """(used, user) pairs for every relative import inside the package.

    `from . import __version__` reads package metadata from __init__.py and is
    left out: the diagram shows how the program works, not where its version
    number lives.
    """
    pairs = set()
    for module in MODULES:
        tree = ast.parse((PACKAGE / f"{module}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.ImportFrom) and node.level == 1):
                continue
            names = [node.module.split(".")[0]] if node.module else [a.name for a in node.names]
            for name in names:
                if name in MODULES and name != "__init__":
                    pairs.add((name, module))
    return pairs


def architecture_section() -> str:
    start = README.index("## Architecture\n")
    return README[start:README.index("\n## ", start + 1)]


def mermaid_block() -> str:
    found = re.findall(r"```mermaid\n(.*?)```", architecture_section(), flags=re.S)
    assert len(found) == 1, "the Architecture section should hold exactly one mermaid diagram"
    return found[0]


NODE_DEF = re.compile(r"^\s*(\w+)\s*(\[\(|\[|\(\(|\(|\{)\"[^\"]*\"")
EDGE = re.compile(r"\s*-->\s*(?:\|[^|]*\|\s*)?")


def parse_diagram(text: str) -> tuple[set[str], set[tuple[str, str]]]:
    """Return the defined box ids and the (from, to) arrows, expanding `a --> b & c`."""
    defined, edges = set(), set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("flowchart", "subgraph", "end", "%%")):
            continue
        if "-->" in line:
            parts = EDGE.split(line)
            groups = [[n.strip() for n in part.split("&")] for part in parts]
            for left, right in zip(groups, groups[1:]):
                edges.update((a, b) for a in left for b in right)
            continue
        match = NODE_DEF.match(line)
        assert match, f"unrecognised diagram line: {line!r}"
        defined.add(match.group(1))
    return defined, edges


def table_rows() -> dict[str, str]:
    rows = {}
    for line in architecture_section().splitlines():
        match = re.match(r"^\| `([^`]+)\.py` \| (.+) \|$", line)
        if match:
            assert match.group(1) not in rows, f"{match.group(1)}.py is listed twice"
            rows[match.group(1)] = match.group(2)
    return rows


def test_parser_reads_a_hand_written_diagram():
    text = '''flowchart TB
    subgraph s["S"]
        a["A"]
        b[("B")]
    end
    c["C"]
    a -->|label| b & c
    c --> a
'''
    defined, edges = parse_diagram(text)
    assert defined == {"a", "b", "c"}
    assert edges == {("a", "b"), ("a", "c"), ("c", "a")}


def test_every_module_has_one_table_row_with_one_sentence():
    rows = table_rows()
    assert sorted(rows) == MODULES
    for module, text in rows.items():
        assert text.endswith("."), f"{module}.py: the description should be a sentence"
        assert text.count(". ") == 0, f"{module}.py: the description should be one sentence"


def test_every_module_is_a_box_in_the_diagram():
    defined, _ = parse_diagram(mermaid_block())
    missing = [m for m in MODULES if m != "__init__" and node_id(m) not in defined]
    assert missing == []


def test_every_arrow_names_a_defined_box():
    defined, edges = parse_diagram(mermaid_block())
    used = {n for edge in edges for n in edge}
    assert used - defined == set()


def test_every_import_is_an_arrow():
    _, edges = parse_diagram(mermaid_block())
    missing = sorted(
        (used, user) for used, user in imports_between_modules()
        if (node_id(used), node_id(user)) not in edges and (node_id(user), node_id(used)) not in edges
    )
    assert missing == [], f"imports with no arrow in the README diagram: {missing}"


def test_arrows_between_modules_are_imports_or_go_through_the_database():
    _, edges = parse_diagram(mermaid_block())
    boxes = {node_id(m): m for m in MODULES}
    imports = {(node_id(a), node_id(b)) for a, b in imports_between_modules()}
    extra = sorted(
        (a, b) for a, b in edges
        if a in boxes and b in boxes and "db" not in (a, b)
        and (a, b) not in imports and (b, a) not in imports
    )
    assert extra == [], f"arrows in the README diagram with no import behind them: {extra}"


@pytest.mark.parametrize("module", ["metrics", "censoring", "replay", "daily_job"])
def test_the_issue_modules_are_covered(module):
    defined, edges = parse_diagram(mermaid_block())
    assert module in defined
    assert any(module in edge for edge in edges)


def test_import_scan_finds_known_imports():
    pairs = imports_between_modules()
    # Checked by reading the files: replay imports bpi_stages, db imports
    # metrics.create_views, cli imports daily_job inside cmd_daily.
    assert ("bpi_stages", "replay") in pairs
    assert ("metrics", "db") in pairs
    assert ("daily_job", "cli") in pairs
    assert ("cli", "__main__") in pairs
