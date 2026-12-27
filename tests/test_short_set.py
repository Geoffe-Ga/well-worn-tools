"""Tests for the short set: the skills that Start Green Stay Green puts into every new app.

They have to stand on their own there, so none may lean on a skill outside the set.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
SHORT_SET = [
    "address-feedback",
    "await-claude-review",
    "ci-debugging",
    "drain",
    "max-quality-no-shortcuts",
    "stay-green",
]
# About 3,500 tokens. A longer page is most likely teaching what the model can do already.
MOST_CHARACTERS = 14_000
# Skills, workflows and scripts in other repos point to these places by number.
CITED_STEPS = {
    "address-feedback": ["Step 1", "Step 1A", "Step 2", "Step 4", "Step 5", "Step 6", "Step 7"],
    "await-claude-review": ["Step 1", "Step 4"],
}


def read(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def named_skills(text: str) -> set[str]:
    """Return every skill of this repo that a page names in backticks."""
    existing = {path.parent.name for path in SKILLS.glob("*/SKILL.md")}
    return existing & set(re.findall(r"`/?([a-z0-9-]+)`", text))


@pytest.mark.parametrize("name", SHORT_SET)
def test_it_leans_only_on_the_short_set(name: str) -> None:
    optional = {"flare"} if "`flare` where it's installed" in read(name) else set()
    assert named_skills(read(name)) - optional <= set(SHORT_SET)


@pytest.mark.parametrize("name", SHORT_SET)
def test_it_stays_short(name: str) -> None:
    assert len(read(name)) < MOST_CHARACTERS


@pytest.mark.parametrize(("name", "steps"), CITED_STEPS.items())
def test_the_steps_that_others_cite_are_still_there(name: str, steps: list[str]) -> None:
    headings = re.findall(r"^### (Step \w+):", read(name), re.MULTILINE)
    assert set(steps) <= set(headings)


def test_a_drain_covers_a_merge_only_in_the_persons_own_words() -> None:
    """A list that a session made itself could cover any PR, and nobody would have asked."""
    step = read("address-feedback").partition("### Step 7:")[2].partition("**Nobody asked")[0]

    assert "only when their own message names its issue, or plainly includes it" in step
    assert "A list that you or another session made from their message doesn't" in step


def test_a_decision_sheet_keeps_out_what_was_read_in_private() -> None:
    """A sheet lands in a repo, and a repo can be opened to everyone later."""
    page = read("decide")
    assert "facts that you read in the user's private repos or documents out of it" in page
    assert "ask before you write it down" in page


def test_drain_calls_every_other_skill_of_the_set() -> None:
    assert named_skills(read("drain")) == {*SHORT_SET, "flare"} - {"drain"}


def test_only_drain_answers_to_a_drain() -> None:
    """Two skills with the same trigger would leave the choice to chance."""
    claims = [
        path.parent.name
        for path in SKILLS.glob("*/SKILL.md")
        if re.search(r'Use when [^.]*"drain', path.read_text(encoding="utf-8").split("---\n")[1])
    ]
    assert claims == ["drain"]
