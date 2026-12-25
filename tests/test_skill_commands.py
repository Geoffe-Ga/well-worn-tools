"""Tests that the skills run in a session where GitHub's GraphQL commands are refused."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
# The skills that were moved to App Goblin's helper. The others still use GitHub's own commands.
MOVED = [
    "address-feedback",
    "await-claude-review",
    "ci-debugging",
    "comprehensive-pr-review",
    "flare",
    "git-workflow",
    "scan-issue-writer",
    "spec-decomposition",
    "stay-green",
]
# These two run no GitHub command of their own.
USES_GITHUB = [name for name in MOVED if name not in {"comprehensive-pr-review", "stay-green"}]
HELPER = '"${CLAUDE_PLUGIN_ROOT}/scripts/github.py"'
FALLBACK = "references/without-the-helper.md"
REFUSED = re.compile(r"\bgh (?!api\b)[a-z]+|graphql", re.IGNORECASE)


@pytest.mark.parametrize("name", MOVED)
def test_a_moved_skill_has_no_refused_command(name: str) -> None:
    found = [
        f"{page.relative_to(SKILLS)}:{number}: {line.strip()}"
        for page in sorted((SKILLS / name).rglob("*.md"))
        for number, line in enumerate(page.read_text(encoding="utf-8").splitlines(), start=1)
        if REFUSED.search(line)
    ]
    assert found == []


@pytest.mark.parametrize("name", USES_GITHUB)
def test_a_moved_skill_works_with_and_without_the_helper(name: str) -> None:
    skill = SKILLS / name
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    assert HELPER in text
    assert f"]({FALLBACK})" in text
    assert "gh api" in (skill / FALLBACK).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["address-feedback", "await-claude-review"])
def test_waiting_never_sleeps_in_a_loop(name: str) -> None:
    """A loop costs money while nothing happens, and it ends with the session."""
    text = " ".join(page.read_text(encoding="utf-8") for page in (SKILLS / name).rglob("*.md"))
    assert not re.search(r"\bevery ~?\d+ ?s\b|\bsleep \d|\bwhile (?:true|!|\[)|\buntil \[", text)


@pytest.mark.parametrize(
    "line", ["gh pr merge 5", "`gh issue list`", "gh run view", "gh api graphql", "a GraphQL query"]
)
def test_the_guard_knows_a_refused_command(line: str) -> None:
    assert REFUSED.search(line)


@pytest.mark.parametrize("line", ["gh api repos/o/r/pulls", "through pull requests", "gh-pages"])
def test_the_guard_lets_other_words_through(line: str) -> None:
    assert not REFUSED.search(line)


def test_flare_leads_to_app_goblins_script() -> None:
    """The page takes the place of steps 4 to 7, so the skill has to name it before step 1."""
    skill = (SKILLS / "flare" / "SKILL.md").read_text(encoding="utf-8")
    page = (SKILLS / "flare" / "references/in-app-goblin.md").read_text(encoding="utf-8")
    before_the_steps = skill.split("### Step 1")[0]
    assert "](references/in-app-goblin.md) in place of steps 4 to 7" in before_the_steps
    commands = re.findall(r'"\$\{CLAUDE_PLUGIN_ROOT\}/scripts/flare\.py" (\w+)', page)
    assert commands == ["near", "file", "again", "ask", "answer"]


def test_the_example_of_a_report_is_whole() -> None:
    """The script takes no other parts than these, and the page explains the ones that need it."""
    page = (SKILLS / "flare" / "references/in-app-goblin.md").read_text(encoding="utf-8")
    draft = json.loads(page.split("```json\n")[1].split("\n```")[0])
    explained = set(re.findall(r"^- \*\*`(\w+)`\*\*", page, re.MULTILINE))
    assert explained - {"related", "filed", "first", "before"} <= set(draft)
