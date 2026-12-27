"""Tests for scope-slider/scripts/build.py: sheet validation, theming and rendering."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import scope_build as sb

EXAMPLE = sb.SKILL_DIR / "references" / "example-sheet.json"
SCHEMA = sb.SKILL_DIR / "references" / "schema.md"
NEED = {"id": "daily-job", "from": 2, "at": 2, "why": "It runs every day."}
Mutation = Callable[[dict[str, Any]], object]


def _sheet() -> dict[str, Any]:
    sheet: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    return sheet


def _problems(sheet: object) -> list[str]:
    with pytest.raises(sb.SheetError) as exc:
        sb.validate(sheet)
    problems: list[str] = exc.value.problems
    return problems


def _render(sheet: dict[str, Any]) -> str:
    sb.validate(sheet)
    page: str = sb.render(sheet, sb.TEMPLATE.read_text(encoding="utf-8"))
    return page


def test_example_sheet_is_valid() -> None:
    sb.validate(_sheet())


def test_top_level_must_be_object() -> None:
    assert _problems([]) == ["sheet: top level must be a JSON object"]


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda s: s.update(typo=1), "sheet: unknown key 'typo'"),
        (lambda s: s.update(id="Bad ID"), "sheet: 'id' must be lowercase"),
        (lambda s: s.update(id="trailing-newline\n"), "sheet: 'id' must be lowercase"),
        (lambda s: s.pop("stage"), "sheet: 'stage' must be one of planned, built"),
        (lambda s: s.pop("ask"), "sheet: 'ask' must be a non-empty string"),
        (lambda s: s.update(unit="  "), "sheet: 'unit' must be a non-empty string"),
        (lambda s: s.update(summary=3), "sheet: 'summary' must be a non-empty string"),
        (lambda s: s.update(unsure="x"), "sheet: 'unsure' must be a list of strings"),
        (lambda s: s.update(first=0), "sheet: 'first' must be a whole number, 1 or more"),
        (lambda s: s.update(first=True), "sheet: 'first' must be a whole number, 1 or more"),
        (lambda s: s.update(features=[]), "sheet: 'features' must be a non-empty list"),
        (lambda s: s["features"].append("x"), "features[5]: must be an object"),
        (lambda s: s["features"].append(s["features"][0]), "features[5]: duplicate feature id 'delivery-queue'"),
    ],
)
def test_sheet_problems(mutate: Mutation, expected: str) -> None:
    sheet = _sheet()
    mutate(sheet)
    assert any(p.startswith(expected) for p in _problems(sheet)), _problems(sheet)


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda f: f.update(id="Not Valid"), "'id' must be lowercase"),
        (lambda f: f.update(colour="red"), "unknown key 'colour'"),
        (lambda f: f.pop("basis"), "'basis' must be a non-empty string"),
        (lambda f: f.update(now=0), "'now' must be a stop from 1 to 5"),
        (lambda f: f.update(now=6), "'now' must be a stop from 1 to 5"),
        (lambda f: f.update(now=True), "'now' must be a stop from 1 to 5"),
        (lambda f: f.update(origin="wished"), "'origin' must be one of asked, implied, surfaced"),
        (lambda f: f.update(origin="asked"), "needs the 'quote' that asks for it"),
        (lambda f: f.update(asked=2), "'asked' must be 1"),
        (lambda f: f.update(refs=[1]), "'refs' must be a list of strings"),
        (lambda f: f.update(pick=0), "'pick' must be a stop from 1 to 5"),
        (lambda f: f.update(pick=None), "'pick' must be a stop from 1 to 5"),
        (lambda f: f.update(needs={}), "'needs' must be a list"),
        (lambda f: f.update(needs=["daily-job"]), "needs[0]: must be an object"),
        (lambda f: f.update(needs=[{**NEED, "form": 2}]), "needs[0]: unknown key 'form'"),
        (lambda f: f.update(needs=[{**NEED, "why": " "}]), "needs[0]: 'why' must be a non-empty string"),
        (lambda f: f.update(needs=[{**NEED, "from": 0}]), "needs[0]: 'from' must be a stop from 1 to 5"),
        (lambda f: f.update(needs=[{**NEED, "at": 1}]), "needs[0]: 'at' must be a stop from 2 to 5"),
        (lambda f: f.update(needs=[{**NEED, "at": 6}]), "needs[0]: 'at' must be a stop from 2 to 5"),
        (lambda f: f.update(needs=[{**NEED, "id": "gone"}]), "'needs' names 'gone', which is not another feature"),
        (lambda f: f.update(needs=[{**NEED, "id": "delivery-queue"}]), "'needs' names 'delivery-queue', which is not"),
        (lambda f: f["levels"].pop(), "'levels' needs exactly 5 stops"),
        (lambda f: f["levels"].__setitem__(1, "x"), ".levels[1]: must be an object"),
        (lambda f: f["levels"][3].pop("scope"), ".levels[3]: 'scope' must be a non-empty string"),
        (lambda f: f["levels"][3].update(note="x"), ".levels[3]: unknown key 'note'"),
        (lambda f: f["levels"][0].update(size=-1), ".levels[0]: 'size' must be a number, 0 or more"),
        (lambda f: f["levels"][1].update(size="9"), ".levels[1]: 'size' must be a number, 0 or more"),
        (lambda f: f["levels"][1].update(size=float("nan")), ".levels[1]: 'size' must be a number, 0 or more"),
        (lambda f: f["levels"][4].update(size=float("inf")), ".levels[4]: 'size' must be a number, 0 or more"),
        (lambda f: f["levels"][2].update(size=19), ".levels[2]: a bigger stop cannot be smaller"),
    ],
)
def test_feature_problems(mutate: Mutation, expected: str) -> None:
    sheet = _sheet()
    mutate(sheet["features"][0])
    assert any(expected in p for p in _problems(sheet)), _problems(sheet)


def test_equal_sizes_and_many_features_are_allowed() -> None:
    sheet = _sheet()
    feature = sheet["features"][0]
    for level in feature["levels"]:
        level["size"] = 7.5
    sheet["features"] = [{**feature, "id": f"f{i}"} for i in range(60)]
    sb.validate(sheet)


def test_every_problem_is_listed_at_once() -> None:
    sheet = _sheet()
    sheet["title"] = ""
    sheet["features"][0]["now"] = 9
    sheet["features"][1]["asked"] = 9
    assert len(_problems(sheet)) == 4  # the title, both stops, and asked != 1 on a surfaced feature


@pytest.mark.parametrize(
    ("secret", "kind"),
    [
        ("ghp_" + "a1B2" * 10, "GitHub token"),
        ("sk-ant-" + "a1B2" * 10, "AI provider key"),
        ("sk_live_" + "a1B2" * 5, "Stripe key"),
        ("AKIA" + "A1B2" * 4, "AWS access key id"),
        ("postgres://app:" + "hunter2" + "@db.example.com/main", "URL with a password"),
        ("-----BEGIN " + "PRIVATE KEY-----", "private key block"),
    ],
)
def test_credential_is_refused_and_never_repeated(secret: str, kind: str) -> None:
    sheet = _sheet()
    sheet["features"][0]["levels"][0]["scope"] = f"uses {secret}"
    problems = _problems(sheet)
    assert problems == [
        f"sheet.features[0].levels[0].scope: looks like a credential ({kind}); remove it from the sheet"
    ]


@pytest.mark.parametrize(
    ("theme", "expected"),
    [
        ("dark", "theme: must be an object"),
        ({"bogus": 1}, "theme: unknown key 'bogus'"),
        ({"light": []}, "theme.light: must be an object"),
        ({"light": {"nope": "#fff"}}, "theme.light: unknown token 'nope'"),
        ({"dark": {"bg": "red;}body{x:y"}}, "theme.dark.bg: not a plain CSS color"),
        ({"dark": {"bg": "#000}x{"}}, "theme.dark.bg: not a plain CSS color"),
        ({"fonts": []}, "theme.fonts: must be an object"),
        ({"fonts": {"hand": "Comic"}}, "theme.fonts: unknown role 'hand'"),
        ({"fonts": {"body": "x;}</style>"}}, "theme.fonts.body: not a plain font stack"),
        ({"fontsUrl": "https://evil.example/x.css"}, "theme.fontsUrl: must be"),
        ({"radius": "8vw"}, "theme.radius: must be a length"),
    ],
)
def test_theme_rejects_unsafe_or_unknown_values(theme: object, expected: str) -> None:
    sheet = _sheet()
    sheet["theme"] = theme
    assert any(p.startswith(expected) for p in _problems(sheet)), _problems(sheet)


def test_theme_reaches_the_page_but_not_its_data() -> None:
    sheet = _sheet()
    sheet["theme"] = {
        "source": "DESIGN.md",
        "light": {"bg": "#ffffff"},
        "dark": {"bg": "#000000"},
        "fonts": {"body": "Inter, sans-serif"},
        "fontsUrl": "https://fonts.googleapis.com/css2?family=Inter&display=swap",
        "radius": "8px",
    }
    page = _render(sheet)
    assert ":root { --bg: #ffffff; --font-body: Inter, sans-serif; --radius: 8px; }" in page
    assert '@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg: #000000; } }' in page
    assert ':root[data-theme="dark"] { --bg: #000000; }' in page
    assert '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter&amp;display=swap">' in page
    assert "DESIGN.md" not in page.split('type="application/json">')[1]


def test_unthemed_page_makes_no_network_request() -> None:
    page = _render(_sheet())
    assert "<link" not in page
    assert re.findall(r"""(?:src|href)=|url\(|@import|https?://""", page) == []


def test_sheet_text_cannot_break_out_or_expand_a_marker() -> None:
    sheet = _sheet()
    sheet["title"] = "<b>__SCOPE_DATA__</b>"
    sheet["ask"] = "</script><script>alert(1)</script><!--"
    page = _render(sheet)
    assert "<title>&lt;b&gt;__SCOPE_DATA__&lt;/b&gt;</title>" in page
    assert "<script>alert(1)" not in page
    embedded = page.split('type="application/json">')[1].split("</script>")[0]
    assert json.loads(embedded) == sheet


def test_page_is_plain_ascii_whatever_the_sheet_says() -> None:
    sheet = _sheet()
    sheet["title"] = "Café"
    sheet["ask"] = "Größe → 5"
    page = _render(sheet)
    assert page.isascii()
    assert "<title>Caf&#233;</title>" in page


def test_template_with_a_missing_marker_is_refused() -> None:
    with pytest.raises(RuntimeError, match="exactly once"):
        sb.render(_sheet(), "<title>__SCOPE_TITLE__</title>")


def test_schema_documents_every_field() -> None:
    documented = set(re.findall(r"^\| `(\w+)` \|", SCHEMA.read_text(encoding="utf-8"), re.MULTILINE))
    sheet_keys = sb.SHEET_KEYS | sb.FEATURE_KEYS | sb.NEED_KEYS | sb.LEVEL_KEYS
    assert documented == sheet_keys | sb.FORECAST_KEYS | sb.DAYS_KEYS | sb.MONTHLY_KEYS


def test_main_writes_the_page_next_to_the_sheet(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = tmp_path / "sheet.json"
    src.write_text(json.dumps(_sheet()), encoding="utf-8")
    assert sb.main([str(src)]) == 0
    assert capsys.readouterr().out.strip() == str(tmp_path / "sheet.html")
    assert "Due Date Reminders" in (tmp_path / "sheet.html").read_text(encoding="utf-8")


def test_main_reports_invalid_sheet(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = tmp_path / "sheet.json"
    src.write_text(json.dumps({"id": "x"}), encoding="utf-8")
    assert sb.main([str(src), "--out", str(tmp_path / "o.html")]) == 1
    assert "problem(s):" in capsys.readouterr().err
    assert not (tmp_path / "o.html").exists()


@pytest.mark.parametrize("content", [None, b"{not json", b"\xff\xfe{"])
def test_main_reports_an_unreadable_sheet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes | None
) -> None:
    src = tmp_path / "sheet.json"
    if content is not None:
        src.write_bytes(content)
    assert sb.main([str(src)]) == 1
    assert "Could not read" in capsys.readouterr().err


FORECAST: dict[str, Any] = {
    "days": {"low": 0.5, "high": 1},
    "monthly": [{"id": "db", "name": "A database", "low": 0, "high": 5, "why": "It stays on."}],
    "basis": ["Five finished epics."],
}


def _forecast(mutate: Mutation = lambda _: None) -> dict[str, Any]:
    """Return the example with a forecast, and one stop that uses what costs money."""
    sheet = _sheet()
    sheet["forecast"] = json.loads(json.dumps(FORECAST))
    sheet["features"][0]["levels"][1]["uses"] = ["db"]
    mutate(sheet)
    return sheet


@pytest.mark.parametrize(
    "mutate",
    [
        lambda s: None,
        lambda s: s["forecast"].pop("days"),
        lambda s: s["forecast"]["days"].update(low=1),
        lambda s: s["forecast"]["monthly"][0].update(always=True, low=5),
        lambda s: s.update(forecast={"basis": ["Too little to go on."]}) or s["features"][0]["levels"][1].pop("uses"),
    ],
)
def test_a_forecast_can_leave_out_what_nobody_knows(mutate: Mutation) -> None:
    sb.validate(_forecast(mutate))


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda s: s.update(forecast=[]), "forecast: must be an object"),
        (lambda s: s["forecast"].update(typo=1), "forecast: unknown key 'typo'"),
        (lambda s: s["forecast"].pop("basis"), "forecast: 'basis' must say what it rests on"),
        (lambda s: s["forecast"].update(basis=[]), "forecast: 'basis' must say what it rests on"),
        (lambda s: s["forecast"].update(basis=[" "]), "forecast: 'basis' must say what it rests on"),
        (lambda s: s["forecast"].update(days=3), "forecast.days: needs 'low' and 'high', more than 0"),
        (lambda s: s["forecast"]["days"].update(typo=1), "forecast.days: unknown key 'typo'"),
        (lambda s: s["forecast"]["days"].update(low=0), "forecast.days: needs 'low' and 'high', more than 0"),
        (lambda s: s["forecast"]["days"].update(low=2), "forecast.days: needs 'low' and 'high', more than 0"),
        (lambda s: s["forecast"]["days"].update(low=True), "forecast.days: needs 'low' and 'high', more than 0"),
        (lambda s: s["forecast"]["days"].update(high=float("inf")), "forecast.days: needs 'low' and 'high'"),
        (lambda s: s["forecast"]["days"].update(high=float("nan")), "forecast.days: needs 'low' and 'high'"),
        (lambda s: s["forecast"].update(monthly={}), "forecast: 'monthly' must be a list"),
        (lambda s: s["forecast"]["monthly"].append(1), "forecast.monthly[1]: must be an object"),
        (lambda s: s["forecast"]["monthly"][0].update(typo=1), "forecast.monthly[0]: unknown key 'typo'"),
        (lambda s: s["forecast"]["monthly"][0].pop("why"), "forecast.monthly[0]: 'why' must be a non-empty string"),
        (
            lambda s: s["forecast"]["monthly"][0].update(low=-1),
            "forecast.monthly[0]: needs 'low' and 'high', 0 or more",
        ),
        (lambda s: s["forecast"]["monthly"][0].update(always="yes"), "forecast.monthly[0]: 'always' must be true or"),
        (lambda s: s["forecast"]["monthly"][0].update(id="A B"), "forecast.monthly[0]: 'id' must be lowercase"),
        (lambda s: s["forecast"]["monthly"].append(FORECAST["monthly"][0]), "forecast.monthly[1]: duplicate id 'db'"),
        (
            lambda s: s["features"][0]["levels"][2].update(uses=["redis"]),
            "features[0].levels[2]: 'uses' must be a list",
        ),
        (lambda s: s["features"][0]["levels"][2].update(uses="db"), "features[0].levels[2]: 'uses' must be a list"),
        (lambda s: s["features"][0]["levels"][2].update(uses=[["db"]]), "features[0].levels[2]: 'uses' must be a list"),
        (lambda s: s.pop("forecast"), "features[0].levels[1]: 'uses' must be a list of ids from forecast.monthly"),
    ],
)
def test_a_wrong_forecast_is_named(mutate: Mutation, expected: str) -> None:
    assert any(problem.startswith(expected) for problem in _problems(_forecast(mutate)))


def test_the_schema_shows_a_forecast_that_works() -> None:
    shown = re.search(r'"forecast": (\{.*?\n\})\n```', SCHEMA.read_text(encoding="utf-8"), re.DOTALL)
    assert shown
    sb.validate(_sheet() | {"forecast": json.loads(shown[1])})
