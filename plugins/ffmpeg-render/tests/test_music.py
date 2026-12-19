"""`ffkit music`: the Openverse search, the licence policy and record, `get`, and the fit check.
The network never runs: Openverse answers from a trimmed copy of a real response."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import urllib.request
import wave
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest
from builders import requires_ffmpeg
from ffkit import beats, music_openverse
from ffkit.cli import main
from ffkit.errors import MusicError
from ffkit.music_fit import MusicFit
from ffkit.music_licence import MusicShelf, TrackSource
from ffkit.music_openverse import Openverse, SearchQuery
from ffkit.probe import FfprobeProber

GOLDEN = Path(__file__).parent / "golden" / "openverse_audio.json"
FIRST_PAGE = GOLDEN.read_bytes()
RATE = 22050


class FakeNet:
    """Answers Openverse from the golden page and remembers every address asked for."""

    def __init__(self, audio: bytes = b"") -> None:
        self.urls: list[str] = []
        self.audio = audio

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        if "/v1/audio/?" in url:
            return FIRST_PAGE if "page=1" in url else b'{"page_count": 12, "results": []}'
        if "/v1/audio/" in url:
            wanted = url.rstrip("/").rsplit("/", 1)[1]
            for row in json.loads(FIRST_PAGE)["results"]:
                if row["id"] == wanted:
                    return json.dumps(row).encode()
        return self.audio


def query(**fields: object) -> SearchQuery:
    return SearchQuery(**{"text": "upbeat", "use": "commercial", **fields})  # type: ignore[arg-type]


def titles(net: FakeNet, **fields: object) -> list[str]:
    return [track.title for track in Openverse(net).search(query(**fields))]


def write_wav(path: Path, sound: np.ndarray) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes((sound * 32000).astype("<i2").tobytes())
    return path


def sine(seconds: float, amplitude: float = 0.3) -> np.ndarray:
    samples: np.ndarray = amplitude * np.sin(
        2 * np.pi * 220 * np.arange(int(seconds * RATE)) / RATE
    )
    return samples


def tone_wav(path: Path, seconds: float) -> Path:
    return write_wav(path, sine(seconds))


def source(**fields: object) -> TrackSource:
    base = {
        "provider": "incompetech",
        "page_url": "https://example.test/track",
        "track_id": "t1",
        "title": "A Track",
        "artist": "An Artist",
        "licence": "by",
        "licence_version": "4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "credit": '"A Track" by An Artist, CC BY 4.0',
    }
    return TrackSource(**{**base, **fields})  # type: ignore[arg-type]


class TestSearch:
    def test_the_address_asks_for_the_licences_of_the_use(self) -> None:
        net = FakeNet()
        Openverse(net).search(query(text="upbeat bright"))
        asked = parse_qs(urlparse(net.urls[0]).query)
        assert net.urls[0].startswith("https://api.openverse.org/v1/audio/?")
        assert asked["q"] == ["upbeat bright"]
        assert asked["license"] == ["cc0,pdm,by"]
        assert asked["category"] == ["music"]
        net = FakeNet()
        Openverse(net).search(query(use="personal", category="any"))
        asked = parse_qs(urlparse(net.urls[0]).query)
        assert "by-nc" in asked["license"][0]
        assert "nd" not in asked["license"][0]
        assert "category" not in asked

    def test_a_commercial_search_keeps_only_licences_that_clear_a_brand_account(self) -> None:
        found = Openverse(FakeNet()).search(query(min_s=0))
        assert {track.licence for track in found} == {"cc0", "by"}
        assert {track.provider for track in found} == {"freesound", "jamendo", "wikimedia_audio"}

    def test_personal_use_adds_share_alike_and_non_commercial_but_never_no_derivatives(
        self,
    ) -> None:
        found = Openverse(FakeNet()).search(query(use="personal", min_s=0))
        assert "by-sa" in {track.licence for track in found}
        assert not {track.licence for track in found} & {"by-nd", "by-nc-nd"}

    def test_a_length_window_drops_loops_and_clips(self) -> None:
        found = Openverse(FakeNet()).search(query(min_s=30))
        assert all(track.duration_s >= 30 for track in found)
        assert len(found) == 2
        assert Openverse(FakeNet()).search(query(min_s=30, max_s=100))[0].title == (
            "Kalimba Atmosphere"
        )

    def test_instrumental_keeps_only_tracks_the_provider_tagged_so(self) -> None:
        found = Openverse(FakeNet()).search(query(min_s=0, instrumental=True))
        assert [track.provider for track in found] == ["jamendo"]

    def test_a_track_carries_what_a_claim_needs(self) -> None:
        track = Openverse(FakeNet()).search(query(min_s=30))[0]
        assert track.attribution.startswith('"Kalimba Atmosphere" by Creator 1')
        assert (track.licence, track.licence_version) == ("cc0", "1.0")
        assert track.page_url.startswith("https://freesound.org/")
        assert track.bit_rate == 128000
        assert track.duration_s == pytest.approx(52.819)

    def test_a_throttled_answer_says_to_wait_and_does_not_retry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[str] = []

        def throttled(request: object, timeout: float) -> object:
            calls.append("asked")
            raise HTTPError("u", 429, "Too Many Requests", Message(), None)

        monkeypatch.setattr(urllib.request, "urlopen", throttled)
        with pytest.raises(MusicError, match=r"429.*wait"):
            Openverse().search(query())
        assert calls == ["asked"]

    def test_it_stops_paging_when_the_results_end(self) -> None:
        net = FakeNet()
        Openverse(net).search(query(limit=50))
        assert len(net.urls) == 2

    def test_jamendo_results_are_marked_personal_only_for_get_and_others_are_not(
        self, tmp_path: Path
    ) -> None:
        tracks = Openverse(FakeNet()).search(query(min_s=30))
        out = tmp_path / "found.json"
        music_openverse.write_results(out, query(min_s=30), tracks)
        marks = {r["provider"]: r["get"] for r in json.loads(out.read_text())["results"]}
        assert marks == {"jamendo": "personal only", "freesound": "ok"}

    def test_the_results_file_notes_the_licence_must_be_rechecked_and_is_never_overwritten(
        self, tmp_path: Path
    ) -> None:
        tracks = Openverse(FakeNet()).search(query(min_s=30))
        out = tmp_path / "found.json"
        music_openverse.write_results(out, query(min_s=30), tracks)
        document = json.loads(out.read_text())
        assert document["schema"] == "ffkit-music-results/1"
        assert "source page" in document["note"]
        assert [row["id"] for row in document["results"]] == [t.track_id for t in tracks]
        with pytest.raises(MusicError, match="never overwrites"):
            music_openverse.write_results(out, query(), tracks)


class TestLicencePolicy:
    @pytest.mark.parametrize("licence", ["by-nc", "by-nd", "by-sa", "by-nc-sa", "by-nc-nd"])
    def test_a_brand_account_refuses_everything_but_cc0_by_and_paid(
        self, licence: str, tmp_path: Path
    ) -> None:
        tone_wav(tmp_path / "a.wav", 1)
        with pytest.raises(MusicError, match=rf"{licence}.*commercial"):
            MusicShelf(tmp_path / "music", FfprobeProber()).admit(
                tmp_path / "a.wav", source(licence=licence), "commercial"
            )

    @pytest.mark.parametrize("licence", ["by-nd", "by-nc-nd"])
    def test_no_derivatives_is_refused_for_personal_use_too(
        self, licence: str, tmp_path: Path
    ) -> None:
        with pytest.raises(MusicError, match="derivative"):
            MusicShelf(tmp_path, FfprobeProber()).admit(
                tmp_path / "a.wav", source(licence=licence), "personal"
            )

    def test_non_commercial_is_fine_for_personal_use(self, tmp_path: Path) -> None:
        tone_wav(tmp_path / "a.wav", 1)
        shelf = MusicShelf(tmp_path / "music", FfprobeProber())
        assert shelf.admit(tmp_path / "a.wav", source(licence="by-nc"), "personal").is_file()

    def test_credit_and_certificate_are_required_where_the_licence_asks(
        self, tmp_path: Path
    ) -> None:
        shelf = MusicShelf(tmp_path, FfprobeProber())
        with pytest.raises(MusicError, match="credit line"):
            shelf.admit(tmp_path / "a.wav", source(credit=""), "commercial")
        with pytest.raises(MusicError, match="certificate"):
            shelf.admit(tmp_path / "a.wav", source(licence="paid"), "commercial")
        with pytest.raises(MusicError, match="terms page"):
            shelf.admit(
                tmp_path / "a.wav", source(licence="site-licence", licence_url=""), "commercial"
            )


@requires_ffmpeg
class TestRecord:
    def admit(self, tmp_path: Path, **fields: object) -> tuple[Path, Path]:
        song = tone_wav(tmp_path / "a.wav", 2)
        return song, MusicShelf(tmp_path / "music", FfprobeProber()).admit(
            song, source(**fields), "commercial"
        )

    def test_the_record_has_the_fields_a_claim_is_cleared_with(self, tmp_path: Path) -> None:
        song, record = self.admit(tmp_path)
        document = json.loads(record.read_text())
        assert record == tmp_path / "music" / "a.licence.json"
        assert document["schema"] == "ffkit-music-licence/1"
        assert document["licence"] == {
            "id": "by",
            "version": "4.0",
            "url": "https://creativecommons.org/licenses/by/4.0/",
        }
        assert document["credit_line"] == '"A Track" by An Artist, CC BY 4.0'
        assert document["use"] == "commercial"
        assert document["file"]["name"] == "a.wav"
        assert document["file"]["sha256"] == hashlib.sha256(song.read_bytes()).hexdigest()
        assert document["file"]["format"] == "wav"
        assert document["file"]["bit_rate"] == pytest.approx(352800, rel=0.01)
        assert document["downloaded_utc"].endswith("Z")
        assert document["used_in"] == []

    def test_the_song_is_copied_not_moved_and_nothing_is_overwritten(self, tmp_path: Path) -> None:
        song, _ = self.admit(tmp_path)
        assert song.is_file()
        assert (tmp_path / "music" / "a.wav").read_bytes() == song.read_bytes()
        with pytest.raises(MusicError, match="exists"):
            self.admit(tmp_path)

    def test_a_certificate_is_recorded_by_name_and_hash(self, tmp_path: Path) -> None:
        certificate = tmp_path / "cert.pdf"
        certificate.write_bytes(b"%PDF certificate")
        _, record = self.admit(tmp_path, licence="paid", certificate=certificate)
        found = json.loads(record.read_text())["certificate"]
        assert found == {
            "file": "cert.pdf",
            "sha256": hashlib.sha256(b"%PDF certificate").hexdigest(),
        }

    def test_uses_are_appended_and_the_rest_of_the_record_is_kept(self, tmp_path: Path) -> None:
        _, record = self.admit(tmp_path)
        shelf = MusicShelf(tmp_path / "music", FfprobeProber())
        shelf.note_use(record, "reel-one", "instagram")
        shelf.note_use(record, "reel-two", "tiktok")
        document = json.loads(record.read_text())
        assert [row["platform"] for row in document["used_in"]] == ["instagram", "tiktok"]
        assert document["title"] == "A Track"


@requires_ffmpeg
class TestGet:
    def wav_bytes(self, tmp_path: Path) -> bytes:
        return tone_wav(tmp_path / "t.wav", 2).read_bytes()

    def get(self, tmp_path: Path, net: FakeNet, track_id: str, use: str = "commercial") -> Path:
        shelf = MusicShelf(tmp_path / "music", FfprobeProber())
        return Openverse(net).get(track_id, use, shelf)

    def test_a_cc0_preview_is_downloaded_from_the_url_openverse_gave_and_recorded(
        self, tmp_path: Path
    ) -> None:
        net = FakeNet(self.wav_bytes(tmp_path))
        record = self.get(tmp_path, net, "6d6e2841-09cb-4efa-82cf-d1be88572978")
        document = json.loads(record.read_text())
        assert net.urls[-1] == "https://cdn.freesound.org/previews/271/271291_3986112-hq.mp3"
        assert document["provider"] == "freesound"
        assert document["licence"]["id"] == "cc0"
        assert document["file"]["name"].endswith(".mp3")
        assert (record.parent / document["file"]["name"]).read_bytes() == net.audio

    def test_the_record_holds_the_providers_id_beside_the_uuid(self, tmp_path: Path) -> None:
        net = FakeNet(self.wav_bytes(tmp_path))
        for row, provider_id in ((0, "271291"), (1, "625673")):
            ident = json.loads(FIRST_PAGE)["results"][row]["id"]
            document = json.loads(self.get(tmp_path, net, ident, use="personal").read_text())
            assert document["track_id"] == ident
            assert document["provider_id"] == provider_id

    def test_a_result_without_a_known_provider_page_has_no_provider_id(self) -> None:
        row = {**json.loads(FIRST_PAGE)["results"][0], "provider": "other"}
        row["foreign_landing_url"] = "x"
        assert music_openverse.parse_track(row).provider_id == ""
        row["foreign_identifier"] = "abc-9"
        assert music_openverse.parse_track(row).provider_id == "abc-9"

    def test_a_licence_that_does_not_fit_is_refused_before_anything_is_downloaded(
        self, tmp_path: Path
    ) -> None:
        net = FakeNet(b"audio")
        sa = next(
            t for t in Openverse(net).search(query(use="personal", min_s=0)) if t.licence == "by-sa"
        )
        net.urls.clear()
        with pytest.raises(MusicError, match="by-sa"):
            self.get(tmp_path, net, sa.track_id)
        assert all("storage.jamendo.com" not in url for url in net.urls)
        assert not (tmp_path / "music").exists()

    def test_jamendo_is_refused_for_commercial_use_before_any_download(
        self, tmp_path: Path
    ) -> None:
        net = FakeNet(b"audio")
        jamendo = next(t for t in Openverse(net).search(query(min_s=30)) if t.provider == "jamendo")
        net.urls.clear()
        with pytest.raises(MusicError, match=r"Jamendo.*non-commercial.*music add --licence paid"):
            self.get(tmp_path, net, jamendo.track_id)
        assert all("storage.jamendo.com" not in url for url in net.urls)
        assert not (tmp_path / "music").exists()

    def test_jamendo_stays_downloadable_for_personal_use(self, tmp_path: Path) -> None:
        net = FakeNet(tone_wav(tmp_path / "t.wav", 2).read_bytes())
        jamendo = next(
            t for t in Openverse(net).search(query(use="personal", min_s=30)) if t.licence == "by"
            and t.provider == "jamendo"
        )  # fmt: skip
        record = self.get(tmp_path, net, jamendo.track_id, use="personal")
        assert json.loads(record.read_text())["provider"] == "jamendo"

    def test_a_provider_without_an_api_is_never_downloaded_from(self, tmp_path: Path) -> None:
        row = json.loads(FIRST_PAGE)["results"][0] | {"provider": "pixabay", "id": "abcdef12"}
        asked: list[str] = []

        def fetch(url: str) -> bytes:
            asked.append(url)
            return json.dumps(row).encode()

        with pytest.raises(MusicError, match=r"pixabay.*by hand"):
            Openverse(fetch).get("abcdef12", "commercial", MusicShelf(tmp_path, FfprobeProber()))
        assert asked == ["https://api.openverse.org/v1/audio/abcdef12/"]


@requires_ffmpeg
class TestFit:
    def fit(self, path: Path, length: float, grid: Path | None = None) -> list[str]:
        # A grid file keeps these tests off the beat tracker, which is slow.
        if grid is None:
            grid = path.with_name("grid.json")
            beats = [0.5 * i for i in range(1, 30)]
            document = {"contract_version": "0.2.0", "beats_s": beats, "downbeats_s": beats[3::4]}
            grid.write_text(json.dumps(document))
        return MusicFit(FfprobeProber()).check(path, length, grid)

    def test_a_track_shorter_than_the_cut_is_reported_short_by_how_much(
        self, tmp_path: Path
    ) -> None:
        report = self.fit(tone_wav(tmp_path / "a.wav", 5), 12)
        assert any("short by 7.0 s" in line for line in report)

    def test_a_longer_track_says_how_much_is_spare(self, tmp_path: Path) -> None:
        report = self.fit(tone_wav(tmp_path / "a.wav", 20), 12)
        assert any("8.0 s spare" in line for line in report)

    def encode(self, tmp_path: Path, name: str, seconds: float, rate: str) -> Path:
        tone_wav(tmp_path / f"{name}.wav", seconds)
        out = tmp_path / f"{name}.mp3"
        wav = tmp_path / f"{name}.wav"
        argv = ["ffmpeg", "-v", "error", "-i", str(wav), "-b:a", rate, str(out)]
        subprocess.run(argv, check=True)
        return out

    def test_a_bit_rate_under_128_is_called_low_quality(self, tmp_path: Path) -> None:
        low = self.fit(self.encode(tmp_path, "a", 3, "96k"), 3)
        assert any("under 128: low quality" in line for line in low)
        plain = self.fit(tone_wav(tmp_path / "b.wav", 3), 3)
        assert not any("low quality" in line for line in plain)

    def test_a_full_length_160_kbps_file_is_not_called_a_preview(self, tmp_path: Path) -> None:
        report = self.fit(self.encode(tmp_path, "a", 40, "160k"), 30)
        assert not any("low quality" in line or "preview" in line for line in report)

    def test_a_short_file_of_a_longer_listed_track_is_a_preview(self, tmp_path: Path) -> None:
        song = self.encode(tmp_path, "a", 30, "160k")
        shelf = MusicShelf(tmp_path / "music", FfprobeProber())
        shelf.admit(song, source(listed_duration_s=120.0), "commercial")
        report = self.fit(tmp_path / "music" / "a.mp3", 20)
        assert any("30 s of a track listed at 120 s: typical of a preview" in x for x in report)

    def test_a_short_file_of_a_track_listed_at_that_length_is_not_a_preview(
        self, tmp_path: Path
    ) -> None:
        song = self.encode(tmp_path, "a", 30, "160k")
        shelf = MusicShelf(tmp_path / "music", FfprobeProber())
        shelf.admit(song, source(listed_duration_s=31.0), "commercial")
        assert not any("preview" in line for line in self.fit(tmp_path / "music" / "a.mp3", 20))

    def test_the_first_jump_in_loudness_is_reported_as_the_drop(self, tmp_path: Path) -> None:
        path = write_wav(tmp_path / "a.wav", np.concatenate([sine(8, 0.04), sine(8, 0.6)]))
        (found,) = [line for line in self.fit(path, 10) if "drop at" in line]
        assert float(found.split(" at ")[1].split(" s")[0]) == pytest.approx(8.0, abs=0.6)

    def test_two_seconds_of_leading_silence_do_not_make_a_drop(self, tmp_path: Path) -> None:
        swell = np.linspace(0.001, 1, int(2.5 * RATE)) * sine(2.5, 0.3)
        sound = np.concatenate([np.zeros(2 * RATE), swell, sine(12, 0.3)])
        path = write_wav(tmp_path / "a.wav", sound)
        assert any("no clear section change" in line for line in self.fit(path, 10))

    def test_a_fade_in_at_the_start_is_not_a_drop(self, tmp_path: Path) -> None:
        swell = np.linspace(0.001, 1, 3 * RATE) * sine(3, 0.5)
        path = write_wav(tmp_path / "a.wav", np.concatenate([swell, sine(9, 0.5)]))
        assert any("no clear section change" in line for line in self.fit(path, 10))

    def test_a_steady_track_has_no_section_change(self, tmp_path: Path) -> None:
        report = self.fit(tone_wav(tmp_path / "a.wav", 12), 10)
        assert any("no clear section change" in line for line in report)

    def test_tempo_and_the_downbeat_nearest_the_drop_come_from_the_song_analysis(
        self, tmp_path: Path
    ) -> None:
        path = write_wav(tmp_path / "a.wav", np.concatenate([sine(8, 0.04), sine(8, 0.6)]))
        report = self.fit(path, 10)
        assert any("120.0 bpm, 7 downbeats from 2.0 s" in line for line in report)
        assert any("drop at 8.0 s" in line and "snapped to a downbeat" in line for line in report)

    def test_a_track_without_a_beat_grid_is_reported_so_not_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def no_grid(*args: object, **kwargs: object) -> None:
            raise beats.BeatsError("too few beats")

        monkeypatch.setattr(beats, "choose_tracker", lambda wanted: "numpy")
        monkeypatch.setattr(beats, "analyse", no_grid)
        report = MusicFit(FfprobeProber()).check(tone_wav(tmp_path / "a.wav", 8), 8)
        assert any(line.startswith("tempo: no beat grid found") for line in report)
        assert any("loudness:" in line for line in report)


class TestBed:
    def fit(self, path: Path, length: float, drop_at: float) -> list[str]:
        beats_s = [0.5 * i for i in range(1, 100)]
        grid = path.with_name("grid.json")
        grid.write_text(
            json.dumps(
                {"contract_version": "0.2.0", "beats_s": beats_s, "downbeats_s": beats_s[3::4]}
            )
        )
        return MusicFit(FfprobeProber()).check(path, length, grid, drop_at)

    def track(self, tmp_path: Path, quiet: float = 20, loud: float = 30) -> Path:
        sound = np.concatenate([sine(quiet, 0.04), sine(loud, 0.6)])
        return write_wav(tmp_path / "a.wav", sound)

    def test_the_bed_starts_so_the_drop_lands_on_the_chosen_second(self, tmp_path: Path) -> None:
        report = self.fit(self.track(tmp_path), 15, 6)
        assert any("read from 14.00 s" in line and "drop at 20.0 s" in line for line in report)
        (entry,) = [line.split("beds entry: ")[1] for line in report if "beds entry" in line]
        assert json.loads(entry) == {
            "file": str(tmp_path / "a.wav"),
            "in_s": 14.0,
            "from_s": 0,
            "to_s": 15,
        }

    def test_fades_are_proposed_and_shortened_for_a_short_cut(self, tmp_path: Path) -> None:
        report = self.fit(self.track(tmp_path), 8, 1)
        assert any("in 0.5 s, out 2 s" in line for line in report)

    def test_a_drop_too_early_to_land_is_refused_with_the_earliest(self, tmp_path: Path) -> None:
        report = self.fit(self.track(tmp_path), 30, 25)
        assert any("too early to land on 25 s" in line and "earliest" in line for line in report)
        assert not any("beds entry" in line for line in report)

    def test_a_bed_longer_than_the_track_after_the_start_is_refused(self, tmp_path: Path) -> None:
        report = self.fit(self.track(tmp_path), 40, 6)
        assert any("leaves 36.0 s of track for a 40 s cut" in line for line in report)
        assert not any("beds entry" in line for line in report)

    def test_a_track_without_a_drop_has_no_bed(self, tmp_path: Path) -> None:
        report = self.fit(tone_wav(tmp_path / "a.wav", 20), 10, 3)
        assert any("no drop to land" in line for line in report)

    def test_a_drop_second_outside_the_cut_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(MusicError, match="--drop-at must lie within"):
            self.fit(self.track(tmp_path), 10, 12)


class TestMoodSearch:
    ROWS = json.loads(FIRST_PAGE)["results"]

    def asked(self) -> tuple[list[str], object]:
        """A fetch that answers each word with its own rows and remembers the words."""
        words: list[str] = []
        rows = self.ROWS
        by_word = {"upbeat": rows[1:3], "bright": [rows[2], rows[0]], "calm": rows[0:1]}

        def fetch(url: str) -> bytes:
            word = parse_qs(urlparse(url).query)["q"][0]
            words.append(word)
            rows = by_word.get(word.split()[-1], [])
            return json.dumps({"page_count": 1, "results": rows}).encode()

        return words, fetch

    def search(self, mood: str, text: str = "") -> tuple[list[str], list[str]]:
        words, fetch = self.asked()
        found = Openverse(fetch).search(query(text=text, mood=mood, use="personal"))  # type: ignore[arg-type]
        return words, [track.track_id for track in found]

    def test_a_two_word_mood_is_two_queries_merged_by_rank_without_repeats(self) -> None:
        words, ids = self.search("upbeat bright")
        assert words == ["upbeat", "bright"]
        assert ids == [self.ROWS[1]["id"], self.ROWS[2]["id"], self.ROWS[0]["id"]]

    def test_the_other_search_words_stay_in_every_query(self) -> None:
        words, _ = self.search("upbeat bright", text="piano")
        assert words == ["piano upbeat", "piano bright"]

    def test_a_long_mood_is_cut_to_three_words_and_three_requests(self) -> None:
        words, _ = self.search("upbeat bright calm warm")
        assert words == ["upbeat", "bright", "calm"]

    def test_one_mood_word_is_one_plain_query(self) -> None:
        words, ids = self.search("upbeat", text="piano")
        assert words == ["piano upbeat"]
        assert ids == [self.ROWS[1]["id"], self.ROWS[2]["id"]]

    def test_a_throttled_word_stops_the_search_with_the_wait(self) -> None:
        def throttled(url: str) -> bytes:
            raise MusicError("api.openverse.org answered 429, too many requests: wait a minute")

        with pytest.raises(MusicError, match="429"):
            Openverse(throttled).search(query(mood="upbeat bright"))


class TestCommand:
    def call(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        return main(list(argv), out, err), out.getvalue(), err.getvalue()

    def test_search_writes_the_results_and_tells_the_licence_is_to_be_rechecked(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(music_openverse, "http_get", FakeNet())
        out = tmp_path / "r.json"
        code, stdout, _ = self.call(
            "music", "search", "--mood", "upbeat", "--use", "commercial", "--out", str(out)
        )
        assert code == 0
        assert str(out) in stdout
        assert "re-check the licence on the source page" in stdout
        assert len(json.loads(out.read_text())["results"]) == 2

    def test_a_search_needs_a_use_and_a_query(self, tmp_path: Path) -> None:
        assert (
            self.call("music", "search", "--mood", "x", "--out", str(tmp_path / "r.json"))[0] == 2
        )
        code, _, err = self.call(
            "music", "search", "--use", "personal", "--out", str(tmp_path / "r.json")
        )
        assert code == 1
        assert "--mood or --query" in err

    def test_add_refuses_a_licence_that_does_not_fit_with_the_reason(self, tmp_path: Path) -> None:
        tone_wav(tmp_path / "a.wav", 1)
        code, _, err = self.call(
            "music", "add", str(tmp_path / "a.wav"), "--source-url", "https://example.test/a",
            "--licence", "by-nc", "--use", "commercial", "--music-dir", str(tmp_path / "m"),
        )  # fmt: skip
        assert code == 1
        assert "by-nc" in err
