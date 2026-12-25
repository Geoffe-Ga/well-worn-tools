"""The copied picks end in a line that shows nothing was cut off on the way."""

from __future__ import annotations

import re
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "decide-design"
LAST_LINE = "End of my picks."


def test_the_example_page_copies_the_closing_line_last() -> None:
    page = (SKILL / "assets" / "example-sample-book.html").read_text(encoding="utf-8")
    body = re.search(r"function spec\(\)\{(.+?)\n return t;\}", page, re.DOTALL)
    assert body is not None
    assert body[1].endswith(f"\\n\\n{LAST_LINE}\\n`;")


def test_the_reference_shows_the_closing_line_last() -> None:
    text = (SKILL / "references" / "page-architecture.md").read_text(encoding="utf-8")
    block = text.split("`spec()` produces:")[1].split("```")[1]
    assert block.rstrip().endswith(f"\n\n{LAST_LINE}")


def test_the_skill_names_the_closing_line() -> None:
    assert LAST_LINE in (SKILL / "SKILL.md").read_text(encoding="utf-8")
