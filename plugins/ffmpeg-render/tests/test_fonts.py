"""The shipped font roster, the name resolution of libass and the fonts commands."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from builders import requires_ffmpeg
from ffkit.assfile import STYLES_FILE, AssWriter, StyleError, StyleSheet
from ffkit.captionwords import Word
from ffkit.cards import CardCutter, CardWriter, place
from ffkit.cli import main
from ffkit.fontfile import FontFace, font_files, read_faces
from ffkit.fonts import (
    FONTS_DIR,
    ROSTER_FILE,
    FontFolder,
    FontGuard,
    ass_font_names,
    isolated_env,
    last_event_end_s,
    load_roster,
    missing_codepoints,
)

COLUMNS = (
    "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
    "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
    "Alignment, MarginL, MarginR, MarginV, Encoding"
)
ASS_HEAD = """[Script Info]
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: {columns}
{styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
{events}
"""


def ass(font: str, text: str = "Привет") -> str:
    colours = "&H00FFFFFF,&H000000FF,&H00000000,&H00000000"
    style = f"Style: Cap,{font},80,{colours},0,0,0,0,100,100,0,0,1,4,0,2,90,90,600,1"
    event = f"Dialogue: 0,0:00:00.00,0:00:01.50,Cap,,0,0,0,,{text}"
    return ASS_HEAD.format(columns=COLUMNS, styles=style, events=event)


def call(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return main(list(argv), out, err), out.getvalue(), err.getvalue()


@pytest.fixture(scope="module")
def faces() -> dict[str, FontFace]:
    return {path.name: read_faces(path)[0] for path in font_files(FONTS_DIR)}


class TestShippedRoster:
    def test_the_folder_holds_exactly_the_files_of_the_roster(self) -> None:
        rows = json.loads(ROSTER_FILE.read_text(encoding="utf-8"))["faces"]
        assert sorted(p.name for p in FONTS_DIR.iterdir()) == sorted(row["file"] for row in rows)

    def test_every_hash_is_the_hash_of_its_file(self) -> None:
        for row in json.loads(ROSTER_FILE.read_text(encoding="utf-8"))["faces"]:
            assert (
                hashlib.sha256((FONTS_DIR / row["file"]).read_bytes()).hexdigest() == row["sha256"]
            )

    def test_every_font_covers_cyrillic_latin_digits_and_guillemets(
        self, faces: dict[str, FontFace]
    ) -> None:
        assert faces
        assert {name: missing_codepoints(face) for name, face in faces.items()} == {
            name: [] for name in faces
        }

    def test_no_font_is_variable(self) -> None:
        for path in font_files(FONTS_DIR):
            assert b"fvar" not in path.read_bytes()[:4096], path.name

    def test_names_weights_and_roster_agree(self, faces: dict[str, FontFace]) -> None:
        for face in load_roster().faces:
            shipped = faces[face.file]
            assert face.fontname in shipped.names
            assert face.weight == shipped.weight

    def test_a_font_name_asks_for_one_face(self) -> None:
        names = [face.fontname.lower() for face in load_roster().faces]
        assert len(names) == len(set(names))

    def test_reserved_name_fonts_ship_unmodified(self) -> None:
        rows = json.loads(ROSTER_FILE.read_text(encoding="utf-8"))["faces"]
        reserved = [row for row in rows if row["rfn"]]
        assert {"PT Sans", "PT Serif"} <= {row["family"] for row in reserved}
        for row in reserved:
            assert row["modified"] == {"instanced": False, "subset": False}
            assert row["sha256"] == row["source_sha256"]

    def test_the_licence_of_every_family_is_shipped(self) -> None:
        for row in json.loads(ROSTER_FILE.read_text(encoding="utf-8"))["faces"]:
            assert "SIL OPEN FONT LICENSE" in (ROSTER_FILE.parent / row["licence_file"]).read_text()

    def test_the_roster_stays_under_its_size_budget(self) -> None:
        total = sum(p.stat().st_size for p in FONTS_DIR.iterdir())
        assert total <= 15 * 1024 * 1024


class TestAssNames:
    def test_style_fonts_and_overrides_are_found_with_their_place(self) -> None:
        text = ass("Montserrat Black", "a {\\fnPT Sans Bold}b{\\fn}c")
        assert ass_font_names(text) == {
            "Montserrat Black": ["style Cap"],
            "PT Sans Bold": ["line 11"],
        }


class TestFontFolder:
    def test_a_name_matches_case_insensitively_on_the_full_name(self) -> None:
        folder = FontFolder(FONTS_DIR)
        assert folder.check(ass("montserrat BLACK")) == []

    def test_the_bare_family_of_an_instanced_weight_is_not_a_face(self) -> None:
        problems = FontFolder(FONTS_DIR).check(ass("Montserrat"))
        assert len(problems) == 1
        assert "'Montserrat'" in problems[0]

    def test_an_override_to_an_unknown_font_is_reported(self) -> None:
        problems = FontFolder(FONTS_DIR).check(ass("Montserrat Black", "{\\fnComic Sans}x"))
        assert [("Comic Sans" in each, "line" in each) for each in problems] == [(True, True)]

    def test_a_given_folder_replaces_the_shipped_one(self, tmp_path: Path) -> None:
        (tmp_path / "one.ttf").write_bytes((FONTS_DIR / "Montserrat-Black.ttf").read_bytes())
        folder = FontFolder(tmp_path)
        assert folder.check(ass("Montserrat Black")) == []
        assert len(folder.check(ass("Rubik Black"))) == 1


class TestFontsCommand:
    def test_the_list_groups_the_fonts_by_role(self) -> None:
        status, out, _ = call("fonts", "list")
        assert status == 0
        assert out.index("caption_heavy") < out.index("  Montserrat Black")
        assert "  PT Sans Bold" in out

    def test_a_clean_file_passes(self, tmp_path: Path) -> None:
        path = tmp_path / "a.ass"
        path.write_text(ass("Rubik Black"), encoding="utf-8")
        status, out, _ = call("fonts", "check", str(path))
        assert (status, out) == (0, "every font resolves\n")

    def test_a_missing_font_fails_and_names_it(self, tmp_path: Path) -> None:
        path = tmp_path / "a.ass"
        path.write_text(ass("Arial"), encoding="utf-8")
        status, _, err = call("fonts", "check", str(path))
        assert status == 1
        assert "'Arial'" in err

    def test_a_missing_file_is_reported_without_a_traceback(self, tmp_path: Path) -> None:
        status, _, err = call("fonts", "check", str(tmp_path / "none.ass"))
        assert status == 1
        assert "none.ass" in err


@pytest.fixture
def guard(tmp_path: Path) -> FontGuard:
    return FontGuard(env=isolated_env(tmp_path))


@requires_ffmpeg
class TestFontGuard:
    def test_the_last_event_sets_how_long_the_guard_renders(self) -> None:
        assert last_event_end_s(ass("Rubik Black")) == pytest.approx(1.7)

    def test_a_shipped_font_is_used_from_the_fonts_folder(
        self, tmp_path: Path, guard: FontGuard
    ) -> None:
        path = tmp_path / "a.ass"
        path.write_text(ass("Rubik Black"), encoding="utf-8")
        assert guard.problems(path, FONTS_DIR, 1.7) == []

    def test_a_silent_fallback_is_caught(self, tmp_path: Path, guard: FontGuard) -> None:
        path = tmp_path / "a.ass"
        path.write_text(ass("Montserrat Black", "{\\fnNo Such Font}x"), encoding="utf-8")
        problems = guard.problems(path, FONTS_DIR, 1.7)
        assert len(problems) == 1
        assert "No Such Font" in problems[0]

    def test_the_command_fails_on_a_fallback_the_static_check_cannot_see(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "a.ass"
        path.write_text(ass("Rubik Black", "{\\fnNo Such Font}x"), encoding="utf-8")
        status, _, err = call("fonts", "check", str(path), "--render")
        assert status == 1
        assert "No Such Font" in err


class TestFontsCheckIsolation:
    """A stand-in ffmpeg answers like libass would: a font in the HOME it runs under wins."""

    FAKE_FFMPEG = """#!/bin/sh
if [ -n "$(ls -A "$HOME/.local/share/fonts" 2>/dev/null)" ]; then
  echo "fontselect: (Rubik Black, 400, 0) -> $HOME/.local/share/fonts/Rubik[wght].ttf, 0, Rubik" >&2
else
  echo "fontselect: (Rubik Black, 400, 0) -> Rubik-Black, 0, Rubik-Black" >&2
fi
"""

    def test_a_user_font_of_a_shipped_family_does_not_fail_the_render_check(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bin_dir, home = tmp_path / "bin", tmp_path / "home"
        (home / ".local/share/fonts").mkdir(parents=True)
        (home / ".local/share/fonts/Rubik[wght].ttf").write_bytes(b"not a font")
        bin_dir.mkdir()
        (bin_dir / "ffmpeg").write_text(self.FAKE_FFMPEG, encoding="utf-8")
        (bin_dir / "ffmpeg").chmod(0o755)
        monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
        monkeypatch.setenv("HOME", str(home))
        path = tmp_path / "a.ass"
        path.write_text(ass("Rubik Black"), encoding="utf-8")
        status, out, err = call("fonts", "check", str(path), "--render")
        assert (status, err) == (0, "")
        assert "every font resolves" in out


class TestRosterStyles:
    def test_the_ad_safe_zone_sits_higher_than_the_default_and_titles_stay_in_the_top_third(
        self,
    ) -> None:
        zones = StyleSheet.load().safe_zones
        assert zones["caption_ad_safe"].margin_v >= 680 > zones["caption_default"].margin_v
        assert zones["title_top_third"].margin_v >= 270
        assert {zone.margin_h for zone in zones.values()} == {90}

    def test_a_style_takes_its_margins_from_its_zone_unless_it_sets_them(self) -> None:
        sheet = StyleSheet.load()
        assert sheet.get("caption_heavy_caps").margin_v == 600
        assert sheet.get("caption_heavy_caps_ad_safe").margin_v == 680
        assert sheet.get("label_handwritten").margin_v == 330
        assert sheet.get("label_handwritten").margin_h == 90

    def test_an_unknown_zone_is_named(self, tmp_path: Path) -> None:
        document = json.loads(STYLES_FILE.read_text(encoding="utf-8"))
        document["styles"]["caption"]["zone"] = "nowhere"
        path = tmp_path / "styles.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        with pytest.raises(StyleError, match="nowhere"):
            StyleSheet.load(path)

    def test_every_style_names_a_font_of_the_roster(self) -> None:
        sheet = StyleSheet.load()
        writer = AssWriter(sheet)
        for name in sheet.styles:
            writer.add(0, 1, name, "x")
        assert FontFolder(FONTS_DIR).check(writer.render()) == []

    def test_cards_keep_the_case_of_a_style_that_says_keep(self) -> None:
        sheet = StyleSheet.load()
        words = [Word("Hello,", 0.0, 0.3), Word("world.", 0.4, 0.7)]
        cards = CardCutter().cut(place(words, None))
        clean = CardWriter(sheet, sheet.get("caption_clean")).write(cards).render()
        heavy = CardWriter(sheet, sheet.get("caption_heavy_caps")).write(cards).render()
        assert "Hello" in clean
        assert "HELLO" in heavy

    def test_the_cards_command_accepts_a_roster_style(self, tmp_path: Path) -> None:
        words = tmp_path / "words.json"
        row = {"text": "yes", "start": 0, "end": 0.3, "probability": 0.9}
        words.write_text(json.dumps({"schema": "ffkit-words/1", "words": [row]}), encoding="utf-8")
        out = tmp_path / "c.ass"
        status, _, err = call(
            "captions", "cards", str(words), "--out", str(out), "--style", "caption_comic"
        )
        assert status == 0, err
        assert "Style: caption_comic,Rubik Black,108" in out.read_text(encoding="utf-8")
