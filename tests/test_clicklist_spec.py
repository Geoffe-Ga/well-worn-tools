"""The clicklist skill's spec rules: each guard fails when broken, and the example passes."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from clicklist_kit import spec
from conftest import CLICKLIST_DIR

SKILL = CLICKLIST_DIR.parent


@pytest.fixture
def example() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((SKILL / "references/example-spec.json").read_text(encoding="utf-8"))
    return data


def problems(data: Any) -> list[str]:
    with pytest.raises(spec.SpecError) as err:
        spec.validate(data)
    return err.value.problems


def test_example_is_valid(example: dict[str, Any]) -> None:
    assert spec.validate(example) == []


def test_not_an_object() -> None:
    assert problems([]) == ["spec: must be a JSON object"]


def test_every_step_needs_a_product_link(example: dict[str, Any]) -> None:
    del example["sections"][0]["steps"][0]["product"]
    assert any("every step links to its product" in p for p in problems(example))


def test_step_product_must_name_a_known_product(example: dict[str, Any]) -> None:
    example["sections"][0]["steps"][0]["product"]["product"] = "jira"
    assert any("must name an id from spec.products" in p for p in problems(example))


def test_step_product_label_is_optional_but_doc_label_is_not(
    example: dict[str, Any],
) -> None:
    example["sections"][0]["steps"][0]["product"].pop("label", None)
    spec.validate(example)
    del example["sections"][0]["steps"][0]["doc"]["label"]
    assert any(p.endswith("doc.label: required") for p in problems(example))


def test_sections_need_official_docs(example: dict[str, Any]) -> None:
    example["sections"][1]["docs"] = []
    assert any("cite the product's official docs" in p for p in problems(example))


def test_sections_need_a_dated_crossref(example: dict[str, Any]) -> None:
    example["sections"][1]["crossrefs"] = []
    assert any("cross-check with a dated how-to" in p for p in problems(example))
    ref = {"label": "x", "url": "https://example.com/x", "agrees": True}
    example["sections"][1]["crossrefs"] = [ref]
    assert any("crossrefs[0].date" in p for p in problems(example))
    ref["date"] = "2026-03"
    del ref["agrees"]
    assert any("crossrefs[0].agrees" in p for p in problems(example))


def test_stale_crossref_warns_and_fresh_does_not(example: dict[str, Any]) -> None:
    example["sections"][0]["crossrefs"][0]["date"] = "2024-01"
    warnings = spec.validate(example)
    assert len(warnings) == 1 and "over 18 months old" in warnings[0]
    example["sections"][0]["crossrefs"][0]["date"] = "2025-07-01"
    assert spec.validate(example) == []


@pytest.mark.parametrize(
    "url",
    [
        "http://docs.github.com/x",
        "docs.github.com/x",
        "https://a b.com",
        None,
        "https://evil.example\\@docs.github.com/",
        "https://user@docs.github.com/",
    ],
)
def test_links_must_be_clean_https(example: dict[str, Any], url: Any) -> None:
    example["sections"][0]["docs"][0]["url"] = url
    assert any("docs[0].url" in p for p in problems(example))


def test_duplicate_ids_are_refused(example: dict[str, Any]) -> None:
    example["sections"][1]["steps"][0]["id"] = example["sections"][0]["steps"][0]["id"]
    assert any("steps[0].id: unique id" in p for p in problems(example))
    example["sections"][1]["id"] = example["sections"][0]["id"]
    assert any("sections[1].id: duplicate id" in p for p in problems(example))


def test_bad_top_level_fields(example: dict[str, Any]) -> None:
    example["slug"] = "ends-with-a-line-break\n"
    example["verified"] = "Dec 2"
    example["title"] = ""
    example["products"] = []
    example["prerequisites"] = [""]
    found = problems(example)
    for needle in (
        "spec.slug",
        "spec.verified",
        "spec.title",
        "spec.products",
        "prerequisites[0]",
    ):
        assert any(needle in p for p in found), needle


def test_step_count_limits(example: dict[str, Any]) -> None:
    example["sections"][0]["steps"] = []
    assert any("1 to 25 steps" in p for p in problems(example))


def test_text_limits(example: dict[str, Any]) -> None:
    example["sections"][0]["steps"][0]["text"] = "x" * 401
    assert any("over 400 characters" in p for p in problems(example))


@pytest.mark.parametrize(
    "secret",
    [
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "ghp_" + "a" * 36,
        "xoxb-" + "1234567890-abc",
        "sk_live_" + "a" * 24,
        "-----BEGIN RSA PRIVATE KEY-----",
        "sk-ant-" + "a" * 30,
        "Bearer " + "a" * 30,
    ],
)
def test_credentials_are_refused(example: dict[str, Any], secret: str) -> None:
    example["sections"][0]["steps"][0]["detail"] = f"paste {secret} here"
    found = problems(example)
    assert any("steps[0].detail: looks like a credential" in p for p in found)
    assert all(secret not in p for p in found), "the message must not echo the secret"


def test_answers_shape(example: dict[str, Any]) -> None:
    sha = spec.note_sha("Which team?")
    example["answers"] = {
        "turn-on": [
            {
                "note_sha": sha,
                "answered": "2026-12-02",
                "question": "Which team?",
                "answer": "Platform.",
                "sources": [],
            }
        ],
        "way-back": [{"note_sha": sha, "answered": "2026-12-02", "answer": None}],
    }
    spec.validate(example)
    example["answers"]["nope"] = []
    assert any("spec.answers.nope: unknown section id" in p for p in problems(example))
    del example["answers"]["nope"]
    example["answers"]["turn-on"][0]["note_sha"] = "xyz"
    assert any("note_sha" in p for p in problems(example))
    example["answers"] = []
    assert any("spec.answers: must be an object" in p for p in problems(example))


def test_verified_entry_shape(example: dict[str, Any]) -> None:
    example["sections"][0]["docs"][0]["verified"] = {"on": "today"}
    found = problems(example)
    assert any("verified: on: YYYY-MM-DD" in p for p in found)
    assert any("verified.how: required" in p for p in found)


def test_iter_links_covers_every_kind(example: dict[str, Any]) -> None:
    example["answers"] = {
        "turn-on": [
            {
                "note_sha": "0" * 12,
                "answered": "2026-12-02",
                "question": "q",
                "answer": "a",
                "sources": [{"label": "s", "url": "https://example.com/source", "expect": ["s"]}],
            }
        ]
    }
    found = spec.iter_links(example)
    kinds = {link["kind"] for link in found}
    assert kinds == {"product", "docs", "crossref", "source"}
    product = next(link for link in found if link["where"] == "product github")
    assert product["auth"] is True
    assert spec.step_ids(example) == ["enable", "scan", "verify-code", "download-codes", "store-codes"]


def test_note_sha_ignores_outer_whitespace() -> None:
    assert spec.note_sha("  hi\n") == spec.note_sha("hi")
    assert spec.note_sha("hi") != spec.note_sha("hi!")


def test_step_product_links_default_to_auth(example: dict[str, Any]) -> None:
    example["sections"][0]["steps"][0]["product"].pop("auth")
    found = spec.iter_links(example)
    step = next(lk for lk in found if lk["where"] == "step enable")
    assert step["auth"] is True
    docs = next(lk for lk in found if lk["kind"] == "docs")
    assert docs["auth"] is False


@pytest.mark.parametrize("bad", ["2026-13-45", "2026-02-30", "02-12-2026"])
def test_impossible_dates_are_refused(example: dict[str, Any], bad: str) -> None:
    example["verified"] = bad
    assert any("spec.verified: a real date" in p for p in problems(example))


def test_future_and_out_of_order_dates_are_refused(example: dict[str, Any]) -> None:
    example["verified"] = "2999-01-01"
    assert any("spec.verified: is in the future" in p for p in problems(example))
    example["verified"] = "2026-12-28"
    example["sections"][0]["crossrefs"][0]["date"] = "2026-13"
    assert any("crossrefs[0].date: a real" in p for p in problems(example))
    example["sections"][0]["crossrefs"][0]["date"] = "2027-01"
    assert any("crossrefs[0].date: is after spec.verified" in p for p in problems(example))


def test_section_with_no_agreeing_crossref_warns(example: dict[str, Any]) -> None:
    example["sections"][1]["crossrefs"][0]["agrees"] = False
    warnings = spec.validate(example)
    assert any("no cross-check agrees" in w for w in warnings)


@pytest.mark.parametrize("bad", [["github"], {"id": "github"}, 7])
def test_wrong_type_product_id_is_reported_not_raised(example: dict[str, Any], bad: Any) -> None:
    example["sections"][0]["steps"][0]["product"]["product"] = bad
    assert any("must name an id from spec.products" in p for p in problems(example))


@pytest.mark.parametrize(
    ("patch", "where"),
    [
        ({"answers": {"turn-on": {"a": 1}}}, "spec.answers.turn-on: must be a list"),
        ({"prerequisites": "admin access"}, "spec.prerequisites: must be a list"),
    ],
)
def test_wrong_type_lists_are_reported(example: dict[str, Any], patch: dict[str, Any], where: str) -> None:
    example.update(patch)
    assert where in problems(example)


def test_wrong_type_answer_sources_are_reported(example: dict[str, Any]) -> None:
    example["answers"] = {
        "turn-on": [
            {
                "note_sha": "0" * 12,
                "answered": "2026-12-02",
                "question": "q",
                "answer": "a",
                "sources": "https://example.com",
            }
        ]
    }
    assert "spec.answers.turn-on[0].sources: must be a list" in problems(example)


@pytest.mark.parametrize(
    ("answers", "where"),
    [
        ({"turn-on": None}, "spec.answers.turn-on: must be a list"),
        (
            {
                "turn-on": [
                    {
                        "note_sha": "0" * 12,
                        "answered": "2026-12-02",
                        "answer": None,
                        "sources": None,
                    }
                ]
            },
            "spec.answers.turn-on[0].sources: must be a list",
        ),
    ],
)
def test_null_lists_are_reported_not_crashed_on(example: dict[str, Any], answers: dict[str, Any], where: str) -> None:
    example["answers"] = answers
    assert where in problems(example)


def test_prerequisites_null_is_reported(example: dict[str, Any]) -> None:
    example["prerequisites"] = None
    assert "spec.prerequisites: must be a list" in problems(example)
    del example["prerequisites"]
    spec.validate(example)


def test_the_skill_stands_on_its_own() -> None:
    """Start Green Stay Green puts it into new apps, where most other skills are missing."""
    others = {path.parent.name for path in SKILL.parent.glob("*/SKILL.md")} - {SKILL.name}
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`/?([a-z0-9-]+)`", text)) | set(re.findall(r"\(use ([a-z-]+)\)", text))
    assert named & others == set()


def test_the_page_about_the_format_names_every_field() -> None:
    page = (SKILL / "references/spec-format.md").read_text(encoding="utf-8")
    code = (CLICKLIST_DIR / "clicklist_kit/spec.py").read_text(encoding="utf-8")
    read = set(re.findall(r'\.get\(\s*"([a-z_]+)"', code)) | set(re.findall(r'text\(\w+, "([a-z_]+)"', code))
    assert len(read) > 15
    assert {field for field in read if field not in page} == set()
