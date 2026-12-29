"""The clicklist skill's commands end to end, with a stand-in for the network."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from clicklist_kit import cli, links, render, spec
from conftest import CLICKLIST_DIR

EXAMPLE = CLICKLIST_DIR.parent / "references/example-spec.json"
SLUG = "github-two-factor"
NOTE = "Skipped the scan. Can I print the codes instead?"
STATE: dict[str, Any] = {
    "artifact": "clicklist",
    "slug": SLUG,
    "steps": {"enable": "done", "scan": "deferred", "store-codes": "wontdo"},
    "notes": {"way-back": NOTE},
    "comments": "Smooth.",
    "saved_at": "2026-12-28T21:14:03.000Z",
}


def fake_fetch(dead: str = "") -> Callable[..., links.Fetched]:
    """Every page has every word of the example, except the dead one."""

    def fetch(url: str, timeout: float = 20.0) -> links.Fetched:
        if url == dead:
            return links.Fetched(404, url, "Not here")
        return links.Fetched(200, url, "A page", "", EXAMPLE.read_text(encoding="utf-8"))

    return fetch


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    work = tmp_path / "work"
    work.mkdir()
    (work / "spec.json").write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(links, "fetch", fake_fetch())
    monkeypatch.setenv("CLICKLIST_HOME", str(tmp_path / "home"))
    return work


@pytest.fixture
def checked(folder: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """The example with a passing link report."""
    assert run("links", folder) == 0
    capsys.readouterr()
    return folder


def run(*argv: object) -> int:
    return cli.main([str(arg) for arg in argv])


def message(state: dict[str, Any]) -> str:
    """What Copy for Claude makes."""
    return f'/clicklist sync {SLUG}\n\nMy progress on "x":\n\n```json\n{json.dumps(state, indent=2)}\n```\n'


def bring_in(folder: Path, text: str, *flags: str) -> int:
    pasted = folder / "pasted.txt"
    pasted.write_text(text, encoding="utf-8")
    return run("import", folder, pasted, *flags)


def saved(folder: Path) -> dict[str, Any]:
    state: dict[str, Any] = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    return state


def in_page(folder: Path) -> tuple[Any, Any]:
    return render.unpack((folder / "page.html").read_text(encoding="utf-8"))


def edit_spec(folder: Path, change: Callable[[dict[str, Any]], object]) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    change(data)
    (folder / "spec.json").write_text(json.dumps(data), encoding="utf-8")
    return data


# ---- validate, links and build ---------------------------------------------


def test_validate_takes_the_folder_or_the_file(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("validate", folder) == run("validate", folder / "spec.json") == 0
    assert "2 sections, 5 steps" in capsys.readouterr().out


def test_validate_reports_every_problem(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (folder / "spec.json").write_text('{"title": ""}', encoding="utf-8")
    assert run("validate", folder) == 1
    err = capsys.readouterr().err
    assert "spec.title: required" in err and "spec.products" in err


def test_a_missing_or_broken_spec_is_a_clean_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("validate", tmp_path) == 1
    assert "no spec.json" in capsys.readouterr().err
    (tmp_path / "spec.json").write_text("{nope", encoding="utf-8")
    assert run("validate", tmp_path) == 1
    assert "cannot read" in capsys.readouterr().err


def test_a_page_needs_checked_links(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("build", folder) == 1
    assert "there is no link report" in capsys.readouterr().err
    assert run("links", folder) == 0
    assert "5 of 5 links pass" in capsys.readouterr().out
    assert run("build", folder) == 0
    assert capsys.readouterr().out.strip() == str(folder / "page.html")


def test_a_dead_link_stops_the_build(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    dead = "https://sekin.in/secure-your-github-account-turn-on-2fa-and-add-passkeys-safely/"
    monkeypatch.setattr(links, "fetch", fake_fetch(dead))
    assert run("links", folder) == 1
    out = capsys.readouterr().out
    assert "FAIL broken" in out and "in section way-back cross-check" in out and "never drop a step" in out
    assert run("build", folder) == 1
    assert "some links failed" in capsys.readouterr().err


def test_a_new_address_needs_a_new_check_and_new_words_do_not(checked: Path) -> None:
    edit_spec(checked, lambda s: s.update(summary="Said another way."))
    assert run("build", checked) == 0
    edit_spec(checked, lambda s: s["products"][0].update(url="https://github.com/settings/profile"))
    assert run("build", checked) == 1


# ---- the page ----------------------------------------------------------------


def test_text_cannot_break_out_of_the_page(checked: Path) -> None:
    title = "</script><script>alert(1)</script> __CLICKLIST_DATA__ <!-- \u2028 é"
    data = edit_spec(checked, lambda s: s.update(title=title))
    assert run("build", checked) == 0
    page = (checked / "page.html").read_text(encoding="utf-8")
    assert page.isascii()
    assert page.count("</script>") == 2 and "alert(1)</script>" not in page
    assert "<title>&lt;/script&gt;" in page
    assert in_page(checked) == (data, None)


def test_the_page_says_how_its_links_were_checked() -> None:
    verdicts = ["ok", "anchor-missing", "signin", "verified", "verified"]
    report = {"checked_at": "2026-12-28T10:00:00+00:00", "results": [{"verdict": v} for v in verdicts]}
    summary = render.link_summary(report)
    assert summary == {"checked_at": report["checked_at"], "total": 5, "ok": 2, "signin": 1, "verified": 2}


# ---- progress ------------------------------------------------------------------


def test_pasted_progress_comes_back_on_the_next_page(checked: Path) -> None:
    assert bring_in(checked, message(STATE)) == 0
    assert run("build", checked) == 0
    _, state = in_page(checked)
    assert {**state, "saved_at": None} == {**STATE, "saved_at": None}
    # The reader's own time, so that what they ticked after copying still wins on the page.
    assert state["saved_at"] == "2026-12-28T21:14:03.000+00:00"


def test_progress_can_come_from_standard_input_and_without_a_message(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(STATE)))
    assert run("import", folder, "-") == 0
    assert saved(folder)["steps"] == STATE["steps"]


def test_a_note_with_a_fence_does_not_cut_the_message_short(folder: Path) -> None:
    note = "It printed:\n```json\n{}\n```\nIs that right?"
    assert bring_in(folder, message({**STATE, "notes": {"way-back": note}})) == 0
    assert saved(folder)["notes"]["way-back"] == note


@pytest.mark.parametrize("when", [None, "yesterday", "2026-12-28T21:14:03", "2999-01-01T00:00:00Z"])
def test_a_time_that_cannot_be_used_becomes_now(folder: Path, when: str | None) -> None:
    before = cli._now().isoformat(timespec="milliseconds")
    assert bring_in(folder, message({**STATE, "saved_at": when})) == 0
    assert before <= saved(folder)["saved_at"] <= cli._now().isoformat(timespec="milliseconds")


def test_an_older_copy_does_not_replace_newer_progress(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    older = {**STATE, "steps": {}, "saved_at": "2026-12-27T09:00:00Z"}
    assert bring_in(folder, message(STATE)) == 0
    assert bring_in(folder, message(older)) == 1
    assert "pass --replace" in capsys.readouterr().err
    assert saved(folder)["steps"] == STATE["steps"]
    # The same progress again is no conflict, whatever its date.
    assert bring_in(folder, message({**STATE, "saved_at": older["saved_at"]})) == 0
    assert bring_in(folder, message(STATE)) == 0
    assert bring_in(folder, message(older), "--replace") == 0
    assert saved(folder)["steps"] == {}


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("I ticked everything", "not JSON"),
        ("[]", "not progress from a clicklist"),
        (json.dumps({**STATE, "slug": "other"}), "a different clicklist"),
        (json.dumps({**STATE, "steps": ["enable"]}), "steps must be an object"),
        (json.dumps({**STATE, "steps": {"enable": "finished"}}), "bad step entry"),
        (json.dumps({**STATE, "steps": {"../x": "done"}}), "bad step entry"),
        (json.dumps({**STATE, "notes": "none"}), "notes must be an object"),
        (json.dumps({**STATE, "notes": {"way-back": 3}}), "bad note entry"),
        (json.dumps({**STATE, "notes": {"way-back": "x" * 20_001}}), "over 20000 characters"),
        (json.dumps({**STATE, "comments": None}), "comments must be text"),
    ],
)
def test_what_is_not_progress_is_refused(folder: Path, text: str, why: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert bring_in(folder, text) == 1
    assert why in capsys.readouterr().err
    assert not (folder / "state.json").exists()


def test_a_key_pasted_into_the_notes_never_reaches_the_page(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    key = "ghp_" + "a" * 36
    assert bring_in(folder, message({**STATE, "notes": {"way-back": f"It gave me {key}"}})) == 1
    err = capsys.readouterr().err
    assert "progress.notes.way-back: looks like a credential (GitHub token)" in err and key not in err
    assert not (folder / "state.json").exists()


def test_pending_lists_skipped_steps_and_open_notes(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("pending", folder) == 0
    assert "0 of 5 done" in capsys.readouterr().out
    bring_in(folder, message(STATE))
    capsys.readouterr()
    assert run("pending", folder) == 0
    out, err = capsys.readouterr()
    assert "1 of 5 done, 1 deferred, 1 won't do, 2 to do" in out
    assert "deferred: 1.2 Scan the QR code" in out and "won't do: 2.2 Put the codes" in out
    assert f"note [NEEDS REPLY] section=way-back note_sha={spec.note_sha(NOTE)}\n   | {NOTE}" in out
    assert "comments:\n   | Smooth." in out
    assert "1 note(s) need a reply" in err


@pytest.mark.parametrize("answer", ["Yes, a printed copy works.", None])
def test_an_answered_note_stops_needing_a_reply(
    folder: Path, answer: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    entry = {"note_sha": spec.note_sha(NOTE), "answered": "2026-12-28", "question": NOTE, "answer": answer}
    edit_spec(folder, lambda s: s.update(answers={"way-back": [entry]}))
    bring_in(folder, message(STATE))
    capsys.readouterr()
    assert run("pending", folder, "--json") == 0
    summary = json.loads(capsys.readouterr().out)
    assert [section["needs_reply"] for section in summary["sections"]] == [False, False]


# ---- getting a folder back ---------------------------------------------------


def test_a_page_gives_its_folder_back(checked: Path, tmp_path: Path) -> None:
    bring_in(checked, message(STATE))
    run("build", checked)
    assert run("unpack", checked / "page.html") == 0
    back = tmp_path / "home" / SLUG
    assert json.loads((back / "spec.json").read_text(encoding="utf-8")) == json.loads(
        (checked / "spec.json").read_text(encoding="utf-8")
    )
    assert saved(back) == saved(checked)
    # Its links have to be checked again before it can be built.
    assert run("build", back) == 1


def test_unpack_keeps_local_edits_and_newer_progress(checked: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run("build", checked)
    page = checked / "page.html"
    edit_spec(checked, lambda s: s.update(summary="Edited here."))
    assert run("unpack", page, "--dir", checked) == 1
    assert "pass --replace" in capsys.readouterr().err
    assert run("unpack", page, "--dir", checked, "--replace") == 0

    bring_in(checked, message(STATE))
    run("build", checked)
    newer = {**STATE, "steps": {"enable": "done", "scan": "done"}, "saved_at": "2026-12-28T22:00:00Z"}
    bring_in(checked, message(newer))
    assert run("unpack", page, "--dir", checked) == 0
    assert saved(checked)["steps"] == newer["steps"]


def test_unpack_refuses_a_page_that_leads_out_of_its_folder(
    checked: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run("build", checked)
    page = checked / "page.html"
    page.write_text(page.read_text(encoding="utf-8").replace(f'"slug": "{SLUG}"', '"slug": "../../out"'))
    assert run("unpack", page) == 1
    assert "spec.slug" in capsys.readouterr().err
    assert not (tmp_path / "out").exists() and not (tmp_path / "home").exists()


@pytest.mark.parametrize(
    ("page", "why"),
    [
        ("<p>Hello</p>", "not a page that this skill built"),
        ('<script type="application/json" id="clicklist-data">{</script>', "its data is damaged"),
        ('<script type="application/json" id="clicklist-data">[]</script>', "not a page that this skill built"),
    ],
)
def test_unpack_refuses_other_pages(tmp_path: Path, page: str, why: str, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "page.html").write_text(page, encoding="utf-8")
    assert run("unpack", tmp_path / "page.html") == 1
    assert why in capsys.readouterr().err


# ---- the script as the skill runs it --------------------------------------------


def test_the_script_runs_alone_and_leaves_nothing_behind(folder: Path) -> None:
    script = CLICKLIST_DIR / "clicklist.py"
    before = {path for path in CLICKLIST_DIR.rglob("*") if "__pycache__" in path.parts}
    done = subprocess.run(
        [sys.executable, "-I", script, "validate", folder], capture_output=True, text=True, check=True
    )
    assert done.stdout == "spec ok: 2 sections, 5 steps\n"
    assert {path for path in CLICKLIST_DIR.rglob("*") if "__pycache__" in path.parts} == before


def test_the_skill_names_only_commands_that_exist() -> None:
    page = (CLICKLIST_DIR.parent / "SKILL.md").read_text(encoding="utf-8")
    named = set(re.findall(r"^ *CL ([a-z-]+) ", page, re.MULTILINE)) | set(re.findall(r"`CL ([a-z-]+) ", page))
    assert named == {"validate", "links", "build", "import", "pending", "unpack"}
    for command in named:
        with pytest.raises(SystemExit) as stop:
            run(command, "--help")
        assert stop.value.code == 0
