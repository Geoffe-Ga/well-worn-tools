"""The pages for a chat without code fit the pages that code builds."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
PAGE = "references/without-code.md"


def _read(skill: str, page: str) -> str:
    return (SKILLS / skill / page).read_text(encoding="utf-8")


@pytest.mark.parametrize("skill", ["decide", "scope-slider"])
def test_the_skill_leads_to_its_page(skill: str) -> None:
    text = _read(skill, "SKILL.md")
    assert re.search(rf"\*\*If you can't run code here,\*\* .*\]\({re.escape(PAGE)}\)", text)


def test_the_example_has_the_parts_that_the_page_copies() -> None:
    """A session with code reads it like any pasted block, so a wrong name would stop it."""
    page = _read("decide", PAGE)
    template = _read("decide", "assets/template.html")
    example = page.split("````markdown\n")[1].split("\n````")[0]
    start = example.split("\n", 1)[0]
    data = json.loads(example.split("```json\n")[1].split("\n```")[0])

    assert start == f"<!-- decide-answers sheet={data['sheet']} -->"
    assert "<!-- decide-answers sheet=" in template
    listed = re.findall(r"^\d+\. \*\*.+\*\* \(`([a-z0-9-]+)`\): ", example, re.MULTILINE)
    assert listed == [answer["id"] for answer in data["answers"]]
    for answer in data["answers"]:
        assert {*answer} - {"for_now"} == {"id", "status", "choice", "other", "notes"}
        assert ("for_now" in answer) == (answer["choice"] == ["__defer"])


def test_a_remark_about_the_whole_project_has_its_own_place() -> None:
    """It comes after the data, so a script hands it back and never reads it as an answer."""
    after = _read("decide", PAGE).split("\n```\n\n## Small choices I made\n")[1].split("\n````")[0]
    assert "\n## What they said about the whole project\n\n- " in after
    assert "What they said about the whole project binds all of the work." in _read("decide", "SKILL.md")


def test_the_example_shows_all_five_sizes() -> None:
    page = _read("scope-slider", PAGE)
    sizes = re.findall(r"^- \*\*(\w+), \d+:\*\*", page, re.MULTILINE)
    assert sizes == ["Skeletal", "Lean", "Solid", "Thorough", "Bloated"]
