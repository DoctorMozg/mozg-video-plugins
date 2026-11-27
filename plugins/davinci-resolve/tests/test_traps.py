"""The traps ledger: schema checks, canonical text, rendered reference files, the shipped data."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from dvrkit.api_classes import BANNED_REASONS, ApiClassTable, classify_by_rule
from dvrkit.reference_contents import TOC_END, TOC_START
from dvrkit.traps import (
    DEFAULT_LEDGER,
    DOMAINS,
    SEVERITIES,
    SKILLS_DIR,
    LedgerError,
    Trap,
    dump_traps,
    load_traps,
    main,
    outdated,
    parse_traps,
    plan_render,
    render_domain,
    skill_folder,
)
from ledger_factory import CHECKED, ledger_text, make_checked, make_entry, parse_one


class TestParse:
    def test_reads_every_field(self) -> None:
        trap = parse_traps(
            ledger_text(make_checked(hook="G2", evidence=["a", "b"], symbol="Quit", id="quit-x"))
        )[0]

        assert trap.id == "quit-x"
        assert trap.domain == "render"
        assert trap.symbol == "Quit"
        assert trap.severity == "silent"
        assert trap.status == "WORKAROUND"
        assert trap.evidence == ("a", "b")
        assert [(b.version, b.verdict) for b in trap.builds] == [("21.1.1.10", "confirmed")]
        assert trap.hook == "G2"

    def test_empty_ledger_is_valid(self) -> None:
        assert parse_traps("[]") == ()

    @pytest.mark.parametrize("status", ["SOLVED", "WORKAROUND", "QUIRK"])
    def test_verified_status_with_a_build_is_valid(self, status: str) -> None:
        assert parse_traps(ledger_text(make_checked(status=status)))[0].status == status

    @pytest.mark.parametrize("builds", [[], CHECKED])
    def test_ui_only_may_or_may_not_name_a_build(self, builds: list[dict[str, str]]) -> None:
        assert parse_one(status="UI-ONLY", builds=builds).status == "UI-ONLY"

    def test_gone_verdict_is_valid(self) -> None:
        trap = parse_traps(
            ledger_text(make_checked(builds=[{"version": "22.0", "verdict": "gone"}]))
        )[0]

        assert trap.builds[0].verdict == "gone"


INVALID_TEXT = [
    pytest.param("", "is empty", id="empty"),
    pytest.param("   ", "is empty", id="blank"),
    pytest.param(" padded", "one trimmed line", id="leading-space"),
    pytest.param("padded ", "one trimmed line", id="trailing-space"),
    pytest.param("two\nlines", "one trimmed line", id="newline"),
    pytest.param("café", "must be ASCII", id="non-ascii"),
    pytest.param(5, "must be a string", id="number"),
    pytest.param(None, "must be a string", id="null"),
]


class TestParseRejects:
    @pytest.mark.parametrize("field", ["symbol", "reality", "recommendation"])
    @pytest.mark.parametrize(("value", "message"), INVALID_TEXT)
    def test_text_field(self, field: str, value: object, message: str) -> None:
        with pytest.raises(LedgerError, match=f"render-demo: {field} .*{message}"):
            parse_one(**{field: value})

    @pytest.mark.parametrize(
        ("field", "limit"),
        [("id", 48), ("symbol", 80), ("reality", 400), ("recommendation", 300)],
    )
    def test_text_over_the_limit(self, field: str, limit: int) -> None:
        value = "a" * (limit + 1)

        with pytest.raises(LedgerError, match=f"the limit is {limit}"):
            parse_one(**{field: value})

    def test_text_at_the_limit_is_valid(self) -> None:
        assert len(parse_one(reality="a" * 400).reality) == 400

    @pytest.mark.parametrize("identifier", ["Render-Demo", "render_demo", "render--x", "-x", "x-"])
    def test_id_must_be_a_slug(self, identifier: str) -> None:
        with pytest.raises(LedgerError, match="kebab-case slug"):
            parse_one(id=identifier)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("domain", "rendering"),
            ("severity", "bad"),
            ("status", "FIXED"),
            ("domain", None),
            ("severity", ["crash"]),
        ],
    )
    def test_choice_field(self, field: str, value: object) -> None:
        with pytest.raises(LedgerError, match=f"render-demo: {field} .* is not one of"):
            parse_one(**{field: value})

    def test_duplicate_id(self) -> None:
        with pytest.raises(LedgerError, match="render-demo: the id is used twice"):
            parse_traps(ledger_text(make_entry(), make_entry(symbol="Other")))

    @pytest.mark.parametrize("key", ["id", "hook", "builds", "evidence"])
    def test_missing_key(self, key: str) -> None:
        entry = make_entry()
        del entry[key]

        with pytest.raises(LedgerError, match=rf"traps\[0\].*missing \['{key}'\]"):
            parse_traps(ledger_text(entry))

    def test_unexpected_key(self) -> None:
        with pytest.raises(LedgerError, match=r"unexpected \['title'\]"):
            parse_traps(ledger_text(make_entry(title="x")))

    @pytest.mark.parametrize("raw", ["not json", "{}", '"text"', "null", "[1]", "[[]]"])
    def test_wrong_shape_of_the_file(self, raw: str) -> None:
        with pytest.raises(LedgerError):
            parse_traps(raw)

    def test_nesting_too_deep_to_read_is_a_ledger_error(self) -> None:
        with pytest.raises(LedgerError, match="not valid JSON"):
            parse_traps("[" * 200_000)

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            ('[{"id": "a", "id": "b"}]', "the key 'id' appears twice in one object"),
            ('[{"severity": NaN}]', "NaN is not a finite JSON number"),
            ('[{"severity": -Infinity}]', "-Infinity is not a finite JSON number"),
            ('[{"n": 1' + "0" * 400 + "}]", r"100000000000\.\.\. \(401 characters\) is not"),
        ],
        ids=["key-twice", "nan", "minus-infinity", "huge-int"],
    )
    def test_loose_json_is_a_ledger_error_before_any_entry_is_read(
        self, text: str, reason: str
    ) -> None:
        with pytest.raises(LedgerError, match=f"^the ledger is not valid JSON: {reason}"):
            parse_traps(text)

    def test_the_shipped_ledger_reads_strictly(self, plugin_root: Path) -> None:
        assert parse_traps((plugin_root / "data" / "traps.json").read_text("utf-8"))

    def test_entry_position_is_named_before_the_id_is_known(self) -> None:
        with pytest.raises(LedgerError, match=r"traps\[1\]: must be an object"):
            parse_traps(json.dumps([make_entry(), "text"]))


class TestParseRejectsEvidenceBuildsAndHook:
    @pytest.mark.parametrize("evidence", [[], "text", None, [""], [3], ["fine", " "]])
    def test_evidence(self, evidence: object) -> None:
        with pytest.raises(LedgerError, match="evidence"):
            parse_one(evidence=evidence)

    def test_evidence_item_over_the_limit(self) -> None:
        with pytest.raises(LedgerError, match=r"evidence\[1\] is 241 characters"):
            parse_one(evidence=["ok", "e" * 241])

    @pytest.mark.parametrize(
        "builds",
        [
            "21.1",
            [{"version": "21.1.1.10"}],
            [{"version": "21.1.1.10", "verdict": "confirmed", "note": "x"}],
            ["21.1.1.10"],
        ],
    )
    def test_build_shape(self, builds: object) -> None:
        with pytest.raises(LedgerError, match="builds"):
            parse_traps(ledger_text(make_checked(builds=builds)))

    @pytest.mark.parametrize("version", ["21", "21.1.1.10.2", "v21.1", "21.x", ""])
    def test_build_version(self, version: str) -> None:
        builds = [{"version": version, "verdict": "confirmed"}]

        with pytest.raises(LedgerError, match="builds"):
            parse_traps(ledger_text(make_checked(builds=builds)))

    def test_build_verdict(self) -> None:
        builds = [{"version": "21.1", "verdict": "works"}]

        with pytest.raises(LedgerError, match=r"verdict 'works' is not one of"):
            parse_traps(ledger_text(make_checked(builds=builds)))

    def test_build_version_twice(self) -> None:
        builds = [*CHECKED, {"version": "21.1.1.10", "verdict": "gone"}]

        with pytest.raises(LedgerError, match="names a version twice"):
            parse_traps(ledger_text(make_checked(builds=builds)))

    @pytest.mark.parametrize("hook", ["G0", "G15", "g1", 1, ""])
    def test_hook_must_be_a_guard_rule(self, hook: object) -> None:
        with pytest.raises(LedgerError, match="hook"):
            parse_one(hook=hook)

    def test_untested_with_a_build(self) -> None:
        with pytest.raises(LedgerError, match="UNTESTED means no build was checked"):
            parse_one(builds=CHECKED)

    @pytest.mark.parametrize("status", ["SOLVED", "WORKAROUND", "QUIRK"])
    def test_verified_status_needs_a_build(self, status: str) -> None:
        with pytest.raises(LedgerError, match=f"{status} claims a check"):
            parse_one(status=status)


class TestLoad:
    def test_reads_a_file(self, tmp_path: Path) -> None:
        path = tmp_path / "traps.json"
        path.write_text(ledger_text(make_entry()), encoding="utf-8")

        assert [trap.id for trap in load_traps(path)] == ["render-demo"]

    def test_missing_file_is_a_ledger_error(self, tmp_path: Path) -> None:
        with pytest.raises(LedgerError, match="cannot read the ledger"):
            load_traps(tmp_path / "absent.json")

    def test_file_that_is_not_text_is_a_ledger_error(self, tmp_path: Path) -> None:
        path = tmp_path / "traps.json"
        path.write_bytes(b"\xff\xfe[]")

        with pytest.raises(LedgerError, match="cannot read the ledger"):
            load_traps(path)


class TestDump:
    def test_orders_by_domain_then_severity_then_id(self) -> None:
        entries = [
            make_entry(id="render-b", severity="quirk"),
            make_entry(id="render-a", severity="quirk"),
            make_entry(id="render-c", severity="crash"),
            make_entry(id="media-pool-x", domain="media-pool", severity="quirk"),
            make_entry(id="python-x", domain="python", severity="silent"),
        ]

        text = dump_traps(parse_traps(ledger_text(*entries)))

        assert [item["id"] for item in json.loads(text)] == [
            "python-x",
            "media-pool-x",
            "render-c",
            "render-a",
            "render-b",
        ]

    def test_round_trip_keeps_every_field(self) -> None:
        traps = parse_traps(
            ledger_text(make_checked(hook="G2", evidence=["a", "b"]), make_entry(id="render-two"))
        )

        assert parse_traps(dump_traps(traps)) == tuple(sorted(traps, key=lambda t: t.id))

    def test_text_is_laid_out_as_the_json_formatter_does(self) -> None:
        text = dump_traps(parse_traps(ledger_text(make_entry())))

        assert text.endswith("]\n")
        assert '\n    "evidence": [\n      "sweep 2026-10-17: render"\n    ],\n' in text
        assert '"builds": [],' in text
        assert text == json.dumps(json.loads(text), indent=2) + "\n"

    def test_dumping_twice_gives_the_same_text(self) -> None:
        once = dump_traps(parse_traps(ledger_text(make_entry())))

        assert dump_traps(parse_traps(once)) == once


class TestRender:
    def traps(self) -> tuple[Trap, ...]:
        return parse_traps(
            ledger_text(
                make_entry(id="render-quirk", severity="quirk", symbol="Quirky"),
                make_checked(id="render-crash", severity="crash", symbol="Boom", hook="G2"),
                make_entry(id="timeline-x", domain="timeline"),
            )
        )

    def test_domain_without_entries_renders_nothing(self) -> None:
        assert render_domain("audio", self.traps()) is None

    def test_unknown_domain_is_an_error(self) -> None:
        with pytest.raises(ValueError, match="'sound' is not one of"):
            render_domain("sound", self.traps())

    def test_entries_come_in_severity_order_and_only_for_the_domain(self) -> None:
        text = render_domain("render", self.traps())

        assert text is not None
        assert text.startswith("# Traps: render\n")
        assert "timeline-x" not in text
        assert text.index("## render-crash: Boom") < text.index("## render-quirk: Quirky")

    def test_each_entry_shows_what_an_agent_needs(self) -> None:
        text = render_domain("render", self.traps()) or ""

        assert (
            "## render-crash: Boom\n\n"
            "Severity: crash. Status: WORKAROUND. Builds: 21.1.1.10 confirmed. Guard: G2.\n"
            "Happens: It answers True or False and never says which key it refused.\n"
            "Do: Apply the keys one at a time.\n"
            "Evidence: sweep 2026-10-17: render\n"
        ) in text

    def test_untested_entry_has_no_builds_and_no_guard(self) -> None:
        text = render_domain("render", self.traps()) or ""

        assert "Severity: quirk. Status: UNTESTED.\n" in text

    def test_several_pieces_of_evidence_are_joined(self) -> None:
        traps = parse_traps(ledger_text(make_entry(evidence=["one", "two"])))

        assert "Evidence: one; two\n" in (render_domain("render", traps) or "")

    def test_file_ends_with_one_newline_and_has_no_trailing_space(self) -> None:
        text = render_domain("render", self.traps()) or ""

        assert text.endswith("\n")
        assert not text.endswith("\n\n")
        assert all(line == line.rstrip() for line in text.splitlines())

    def test_header_names_the_severity_order(self) -> None:
        text = render_domain("render", self.traps()) or ""

        assert f"Order: {', '.join(SEVERITIES)}." in text


def render_traps(count: int) -> tuple[Trap, ...]:
    """Traps of the render domain, each 7 lines of the file under its 5-line header."""
    entries = [make_entry(id=f"render-e{n:02d}", symbol=f"Sym{n:02d}") for n in range(count)]
    return parse_traps(ledger_text(*entries))


def listed(count: int) -> str:
    """The items the block of `render_traps(count)` holds, one per trap in file order."""
    return "".join(f"- render-e{n:02d}: Sym{n:02d}\n" for n in range(count))


class TestRenderedContents:
    def test_a_rendering_is_counted_without_the_block_it_would_get(self) -> None:
        # 13 traps render to 96 lines; their 20-line block would carry the file past 100.
        text = render_domain("render", render_traps(13)) or ""

        assert len(text.splitlines()) == 96
        assert TOC_START not in text

    def test_a_long_rendering_opens_with_its_traps_in_file_order(self) -> None:
        text = render_domain("render", render_traps(14)) or ""
        items = listed(14)

        assert f"build was checked.\n\n{TOC_START}\n\n## Contents\n\n{items}" in text
        assert f"{items}\n{TOC_END}\n\n## render-e00: Sym00\n" in text

    def test_the_block_does_not_list_its_own_heading(self) -> None:
        text = render_domain("render", render_traps(14)) or ""

        assert text.count("## Contents") == 1
        assert "- Contents" not in text


@pytest.fixture
def skills_dir(tmp_path: Path) -> Path:
    for domain in ("render", "timeline"):
        folder = skill_folder(domain, tmp_path / "skills")
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")
    return tmp_path / "skills"


@pytest.fixture
def ledger_file(tmp_path: Path) -> Path:
    path = tmp_path / "traps.json"
    entries = [
        make_entry(),
        make_entry(id="timeline-x", domain="timeline"),
        make_entry(id="audio-x", domain="audio"),
    ]
    path.write_text(ledger_text(*entries), encoding="utf-8")
    return path


class Cli:
    def __init__(self, ledger: Path, skills: Path) -> None:
        self.base = ["--ledger", str(ledger), "--skills-dir", str(skills)]

    def run(self, *flags: str) -> int:
        return main([*self.base, *flags])


@pytest.fixture
def cli(ledger_file: Path, skills_dir: Path) -> Cli:
    return Cli(ledger_file, skills_dir)


def target(skills: Path, domain: str) -> Path:
    return skill_folder(domain, skills) / "references" / "traps.md"


class TestPlan:
    def test_only_domains_with_a_skill_and_entries_are_planned(
        self, ledger_file: Path, skills_dir: Path
    ) -> None:
        plan = plan_render(load_traps(ledger_file), skills_dir)

        assert sorted(plan.files) == [target(skills_dir, "render"), target(skills_dir, "timeline")]
        assert plan.pending == ("audio",)
        assert plan.stale == ()

    def test_file_of_a_skill_whose_domain_has_no_entries_is_stale(
        self, ledger_file: Path, skills_dir: Path
    ) -> None:
        folder = skill_folder("fusion", skills_dir)
        (folder / "references").mkdir(parents=True)
        (folder / "SKILL.md").write_text("x", encoding="utf-8")
        (folder / "references" / "traps.md").write_text("old", encoding="utf-8")

        plan = plan_render(load_traps(ledger_file), skills_dir)

        assert plan.stale == (folder / "references" / "traps.md",)

    def test_folder_without_skill_file_is_not_a_skill(
        self, ledger_file: Path, tmp_path: Path
    ) -> None:
        (tmp_path / "bare" / "resolve-render").mkdir(parents=True)

        plan = plan_render(load_traps(ledger_file), tmp_path / "bare")

        assert plan.files == {}
        assert "render" in plan.pending


class TestCli:
    def test_write_creates_the_files_and_names_the_waiting_domains(
        self, cli: Cli, skills_dir: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert cli.run() == 0

        assert (
            target(skills_dir, "render").read_text(encoding="utf-8").startswith("# Traps: render")
        )
        assert target(skills_dir, "timeline").is_file()
        assert not (skills_dir / "resolve-audio").exists()
        assert capsys.readouterr().out == "wrote 2 of 2 files; no skill yet for audio\n"

    def test_second_write_changes_nothing(
        self, cli: Cli, skills_dir: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cli.run()
        capsys.readouterr()

        assert cli.run() == 0
        assert capsys.readouterr().out.startswith("wrote 0 of 2 files")

    def test_check_passes_after_a_write(self, cli: Cli) -> None:
        cli.run()

        assert cli.run("--check") == 0

    def test_check_fails_and_writes_nothing_when_a_file_is_missing(
        self, cli: Cli, skills_dir: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert cli.run("--check") == 1

        assert not target(skills_dir, "render").exists()
        assert f"traps drift: {target(skills_dir, 'render')}" in capsys.readouterr().err

    def test_check_fails_when_a_file_was_edited_by_hand(
        self, cli: Cli, skills_dir: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cli.run()
        target(skills_dir, "render").write_text("edited", encoding="utf-8")
        capsys.readouterr()

        assert cli.run("--check") == 1
        assert str(target(skills_dir, "render")) in capsys.readouterr().err

    def test_write_repairs_the_hand_edit(self, cli: Cli, skills_dir: Path) -> None:
        cli.run()
        target(skills_dir, "render").write_text("edited", encoding="utf-8")

        assert cli.run() == 0
        assert cli.run("--check") == 0

    def test_file_that_is_not_text_counts_as_drift(self, cli: Cli, skills_dir: Path) -> None:
        cli.run()
        target(skills_dir, "render").write_bytes(b"\xff\xfe")

        assert cli.run("--check") == 1

    def test_stale_file_stops_the_write_before_anything_is_written(
        self, cli: Cli, skills_dir: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        folder = skill_folder("fusion", skills_dir)
        (folder / "references").mkdir(parents=True)
        (folder / "SKILL.md").write_text("x", encoding="utf-8")
        (folder / "references" / "traps.md").write_text("old", encoding="utf-8")

        assert cli.run() == 1

        assert not target(skills_dir, "render").exists()
        assert "has no entries in the ledger; remove it" in capsys.readouterr().err
        assert (folder / "references" / "traps.md").read_text(encoding="utf-8") == "old"

    def test_stale_file_fails_the_check(self, cli: Cli, skills_dir: Path) -> None:
        cli.run()
        folder = skill_folder("fusion", skills_dir)
        (folder / "references").mkdir(parents=True)
        (folder / "SKILL.md").write_text("x", encoding="utf-8")
        (folder / "references" / "traps.md").write_text("old", encoding="utf-8")

        assert cli.run("--check") == 1

    @pytest.mark.parametrize("flags", [[], ["--check"]])
    def test_broken_ledger_exits_2_and_says_where(
        self, tmp_path: Path, skills_dir: Path, flags: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text(ledger_text(make_entry(severity="bad")), encoding="utf-8")

        assert Cli(broken, skills_dir).run(*flags) == 2
        assert "render_traps: render-demo: severity 'bad' is not one of" in capsys.readouterr().err

    def test_missing_ledger_exits_2(self, tmp_path: Path, skills_dir: Path) -> None:
        assert Cli(tmp_path / "none.json", skills_dir).run() == 2


class TestScript:
    def test_runs_as_a_program_without_the_package_on_the_path(
        self, ledger_file: Path, skills_dir: Path, plugin_root: Path
    ) -> None:
        script = plugin_root / "scripts" / "render_traps.py"
        command = [sys.executable, "-I", str(script), "--ledger", str(ledger_file)]
        command += ["--skills-dir", str(skills_dir)]

        written = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
        checked = subprocess.run(
            [*command, "--check"], capture_output=True, text=True, timeout=60, check=False
        )

        assert (written.returncode, written.stderr) == (0, "")
        assert (checked.returncode, checked.stdout, checked.stderr) == (0, "", "")
        assert target(skills_dir, "render").is_file()


@pytest.fixture(scope="module")
def shipped() -> tuple[Trap, ...]:
    return load_traps()


def head_of(trap: Trap) -> str:
    return trap.symbol.split()[0]


class TestShippedLedger:
    def test_text_is_canonical(self, shipped: tuple[Trap, ...]) -> None:
        assert DEFAULT_LEDGER.read_text(encoding="utf-8") == dump_traps(shipped)

    def test_reference_files_of_written_skills_match_the_ledger(
        self, shipped: tuple[Trap, ...]
    ) -> None:
        plan = plan_render(shipped, SKILLS_DIR)

        assert outdated(plan) == []
        assert plan.stale == ()

    def test_every_domain_has_a_skill_folder_name(self) -> None:
        names = [skill_folder(domain, Path("skills")).name for domain in DOMAINS]

        assert len(set(names)) == len(DOMAINS)
        assert all(name.startswith("resolve-") for name in names)

    def test_symbols_that_read_as_api_calls_are_real_names(
        self, shipped: tuple[Trap, ...], table: ApiClassTable
    ) -> None:
        unknown = [
            f"{trap.id}: {head_of(trap)}"
            for trap in shipped
            if classify_by_rule(head_of(trap)) and table.class_of(head_of(trap)) is None
        ]

        assert unknown == []

    def test_every_banned_name_has_a_guard_entry(self, shipped: tuple[Trap, ...]) -> None:
        guarded = {head_of(trap) for trap in shipped if trap.hook == "G2"}

        assert sorted(set(BANNED_REASONS) - guarded) == []

    def test_deleting_is_covered_by_a_guard_entry(self, shipped: tuple[Trap, ...]) -> None:
        assert any(trap.hook == "G1" for trap in shipped)

    def test_text_of_entries_is_not_machine_specific(self, shipped: tuple[Trap, ...]) -> None:
        texts = [f"{t.reality} {t.recommendation} {' '.join(t.evidence)}" for t in shipped]

        assert [text for text in texts if "/home/" in text or "/Users/" in text] == []
