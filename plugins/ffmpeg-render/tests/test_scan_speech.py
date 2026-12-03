"""`ffkit scan` on speech footage: word reading, word placement, and the ranking that leads with
what is said, on synthetic words and synthetic motion."""

from __future__ import annotations

import json
from itertools import pairwise
from pathlib import Path

import pytest
from builders import requires_ffmpeg
from test_scan import call, make_known_clip

pytest.importorskip("numpy")

import numpy as np
from ffkit.scandata import ScanError, ScanFile
from ffkit.scansignal import Candidate, Peak, Phrase, Settings
from ffkit.scanspeech import (
    EMPTY,
    SpeechSettings,
    Vocabulary,
    available_languages,
    choose_mode,
    detect_language,
    load_vocabulary,
    pick_vocabulary,
    place_words,
    rank_hybrid,
    rank_speech,
    same_stem,
    speech_share,
)
from ffkit.scantranscript import Word, read_transcript

STEP = 0.1
COUNT = 400
SETTINGS = Settings()
SPEECH = SpeechSettings()
EN = load_vocabulary("en")
RU = load_vocabulary("ru")


def say(text: str, start: float, each: float = 0.4) -> list[Word]:
    """The words of `text`, each `each` s long with 0.05 s between them."""
    words = []
    for token in text.split():
        words.append(Word(token, round(start, 3), round(start + each, 3)))
        start += each + 0.05
    return words


def rank(
    words: list[Word],
    keywords: tuple[str, ...] = (),
    motion: np.ndarray | None = None,
    spread: np.ndarray | None = None,
    cuts: list[float] | None = None,
    vocab: Vocabulary = EN,
) -> list[Candidate]:
    return rank_speech(
        words,
        np.zeros(COUNT) if motion is None else motion,
        np.zeros(COUNT) if spread is None else spread,
        STEP,
        cuts or [],
        40.0,
        keywords,
        vocab,
        SETTINGS,
        SPEECH,
        5,
    )


def hybrid(
    words: list[Word],
    peaks: list[Peak],
    keywords: tuple[str, ...] = (),
    spread: np.ndarray | None = None,
    top: int = 5,
) -> list[Candidate]:
    motion = np.zeros(COUNT)
    for peak in peaks:
        motion[int(peak.t / STEP)] = peak.strength
    return rank_hybrid(
        words,
        peaks,
        motion,
        np.zeros(COUNT) if spread is None else spread,
        np.zeros(COUNT),
        STEP,
        [],
        40.0,
        [],
        keywords,
        EN,
        SETTINGS,
        SPEECH,
        top,
    )


class TestReadTranscript:
    def test_word_json_gives_words_and_phrases_split_at_long_gaps(self, tmp_path: Path) -> None:
        path = tmp_path / "w.json"
        spoken = [
            {"text": " hello", "start": 1.0, "end": 1.4, "probability": 0.9},
            {"text": "there", "start": 1.5, "end": 1.9, "probability": 0.9},
            {"text": "bye", "start": 5.0, "end": 5.3, "probability": 0.9},
        ]
        path.write_text(json.dumps({"schema": "ffkit-words/1", "language": "en", "words": spoken}))
        transcript = read_transcript(path)
        assert [w.text for w in transcript.words or []] == ["hello", "there", "bye"]
        assert transcript.phrases == [Phrase(1.0, 1.9), Phrase(5.0, 5.3)]

    def test_another_words_schema_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "w.json"
        path.write_text(json.dumps({"schema": "ffkit-words/9", "words": []}))
        with pytest.raises(ScanError, match="ffkit-words/9"):
            read_transcript(path)

    def test_a_word_ending_before_it_starts_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "w.json"
        path.write_text(json.dumps({"words": [{"text": "a", "start": 2, "end": 1}]}))
        with pytest.raises(ScanError, match="word 0"):
            read_transcript(path)

    def test_cues_keep_their_text_and_have_no_words_of_their_own(self, tmp_path: Path) -> None:
        path = tmp_path / "t.srt"
        path.write_text("1\n00:00:01,000 --> 00:00:03,000\nlook at this lamp\n")
        transcript = read_transcript(path)
        assert transcript.words is None
        assert transcript.phrases[0].text == "look at this lamp"

    def test_the_language_of_a_word_file_is_kept(self, tmp_path: Path) -> None:
        path = tmp_path / "w.json"
        path.write_text(
            json.dumps({"language": "de", "words": [{"text": "hallo", "start": 1, "end": 2}]})
        )
        assert read_transcript(path).language == "de"


class TestPlaceWords:
    def test_words_of_a_cue_stay_inside_it_in_order(self) -> None:
        words = place_words([Phrase(10.0, 14.0, "one two three four")], [])
        assert [w.text for w in words] == ["one", "two", "three", "four"]
        assert words[0].start >= 10.0
        assert words[-1].end <= 14.0
        assert all(a.end <= b.start + 1e-9 for a, b in pairwise(words))

    def test_words_skip_the_silence_inside_a_cue(self) -> None:
        words = place_words([Phrase(10.0, 20.0, "aaaa bbbb cccc dddd")], [(14.0, 18.0)])
        assert not any(14.0 < w.start < 18.0 or 14.0 < w.end < 18.0 for w in words)
        assert words[-1].end <= 20.0


class TestChooseMode:
    def test_speech_over_most_of_the_source_picks_speech(self) -> None:
        assert choose_mode("auto", [Phrase(0, 60)], 100.0, SPEECH) == "speech"

    def test_a_little_speech_stays_on_motion(self) -> None:
        assert choose_mode("auto", [Phrase(0, 5)], 100.0, SPEECH) == "motion"

    def test_no_transcript_means_motion_and_a_forced_speech_is_refused(self) -> None:
        assert choose_mode("auto", [], 100.0, SPEECH) == "motion"
        with pytest.raises(ScanError, match="needs a transcript"):
            choose_mode("speech", [], 100.0, SPEECH)

    def test_the_share_counts_overlapping_phrases_once(self) -> None:
        assert speech_share([Phrase(0, 10), Phrase(5, 15)], 30.0) == pytest.approx(0.5)


class TestStems:
    def test_inflected_forms_match_and_unrelated_words_do_not(self) -> None:
        assert same_stem("garden", "gardens")
        assert same_stem("лампа", "лампу")
        assert not same_stem("garden", "garbage")


class TestLanguage:
    def test_the_shipped_lists_are_found(self) -> None:
        assert {"en", "ru"} <= set(available_languages())

    def test_the_language_is_detected_from_the_words(self) -> None:
        assert detect_language(say("look at this one and then that one here", 1.0)) == "en"
        assert (
            detect_language(
                say(
                    "вот это я на была",
                    1.0,
                )
            )
            == "ru"
        )

    def test_words_no_list_matches_give_no_language(self) -> None:
        assert detect_language(say("zzz qqq xxx www", 1.0)) is None

    def test_the_parameter_beats_the_transcript_beats_detection(self) -> None:
        english = say("look at this one and then that one", 1.0)
        assert pick_vocabulary("ru", "en", english)[0] == "ru"
        assert pick_vocabulary(None, "en-GB", [])[0] == "en"
        assert pick_vocabulary(None, None, english)[0] == "en"

    def test_none_and_an_undetected_language_use_no_list(self) -> None:
        assert pick_vocabulary("none", "en", []) == (None, EMPTY)
        assert pick_vocabulary(None, None, say("zzz qqq xxx www", 1.0)) == (None, EMPTY)

    def test_an_unknown_language_says_how_to_add_one(self) -> None:
        with pytest.raises(ScanError, match=r"data/speech_words/xx\.json"):
            pick_vocabulary("xx", None, [])

    def test_a_list_is_used_for_its_own_language(self) -> None:
        words = say("вот такая лампа", 20.0)
        ranked = rank(words, ("лампа",), vocab=RU)
        assert any(r.startswith("keyword") for r in ranked[0].reasons)


class TestSpeechRanking:
    def test_a_named_thing_outranks_chatter_with_stronger_motion(self) -> None:
        named = say("look at this lamp", 20.0)
        chatter = say("well this is it", 30.0)
        motion = np.zeros(COUNT)
        motion[300:304] = 1.0
        ranked = rank(named + chatter, ("lamp",), motion=motion)
        assert ranked[0].start < 21.0 < ranked[0].end
        assert "keyword: lamp" in ranked[0].reasons
        assert len(ranked) == 2
        assert ranked[1].score < ranked[0].score

    def test_words_that_drove_a_candidate_are_named_in_its_details(self) -> None:
        ranked = rank(say("look at this lamp", 20.0), ("lamp",))
        assert "lamp" in ranked[0].details["words"]
        assert ranked[0].details["mode"] == "speech"
        assert any("this" in r and "lamp" in r for r in ranked[0].reasons)

    def test_a_phrase_of_stop_words_is_not_a_candidate(self) -> None:
        assert rank(say("and but or the of to", 20.0)) == []

    def test_with_no_word_list_only_keywords_and_long_words_count(self) -> None:
        words = say("look at this lamp", 20.0)
        reasons = rank(words, ("lamp",), vocab=EMPTY)[0].reasons
        assert "keyword: lamp" in reasons
        assert not any(r.startswith("cue") for r in reasons)

    def test_a_cue_phrase_beats_a_cue_free_phrase_of_the_same_length(self) -> None:
        ranked = rank(say("look at this lamp", 10.0) + say("then it was fine", 20.0))
        assert ranked[0].start < 11.0

    def test_a_word_said_again_nearby_gets_the_repetition_reason(self) -> None:
        words = say("lamp here", 10.0) + say("lamp again", 14.0)
        assert any("repeated" in r for c in rank(words) for r in c.reasons)

    def test_shake_costs_the_same_phrase_score_and_motion_does_not_pay_for_it(self) -> None:
        words = say("look at this lamp", 20.0)
        busy = np.zeros(COUNT)
        busy[200:240] = 1.0
        calm = rank(words, ("lamp",), motion=busy)[0].score
        shaken = rank(words, ("lamp",), motion=busy, spread=np.full(COUNT, 0.5))[0]
        assert shaken.score < calm - 0.1
        assert any("penalised" in r for r in shaken.reasons)

    def test_a_visual_change_after_the_cue_raises_the_score(self) -> None:
        words = say("look at this lamp", 20.0)
        reveal = np.zeros(COUNT)
        reveal[205:215] = 0.8
        flat = rank(words, ("lamp",))[0].score
        shown = rank(words, ("lamp",), motion=reveal)[0]
        assert shown.score > flat
        assert any("visual change" in r for r in shown.reasons)

    def test_a_window_never_starts_or_ends_inside_a_word(self) -> None:
        words = say("look at this lamp it has been here for years and we like it very much", 20.0)
        for candidate in rank(words, ("lamp",)):
            for word in words:
                assert not word.start + 1e-6 < candidate.start < word.end - 1e-6
                assert not word.start + 1e-6 < candidate.end < word.end - 1e-6

    def test_windows_are_one_to_six_seconds_and_never_cross_a_cut(self) -> None:
        words = say("look at this lamp " * 6, 9.0)
        ranked = rank(words, ("lamp",), cuts=[12.0])
        assert ranked
        for c in ranked:
            assert 1.0 - 1e-6 <= c.end - c.start <= 6.0 + 1e-6
            assert not c.start < 12.0 < c.end

    def test_a_second_mention_of_a_listed_item_ranks_below_a_new_item(self) -> None:
        words = (
            say("look at this lamp", 5.0)
            + say("look at this lamp", 15.0)
            + say("look at this chair", 25.0)
        )
        ranked = rank(words, ("lamp", "chair"))
        starts = [round(c.start) for c in ranked]
        assert starts[:2] == [5, 25]
        repeated = ranked[2]
        assert repeated.details["rank_score"] == pytest.approx(repeated.score * 0.7)

    def test_the_speech_candidate_lies_where_the_cue_word_is(self) -> None:
        words = say("then look at lamp", 10.0) + say("then look at shade", 30.0)
        assert rank(words, ("shade",))[0].start > 25.0


class TestHybridRanking:
    NAME = say("look at this lamp", 20.0)

    def test_a_peak_just_after_a_name_outranks_a_stronger_peak_elsewhere(self) -> None:
        peaks = [Peak(22.0, 21.8, 0.5, "motion"), Peak(35.0, 34.8, 0.95, "motion")]
        ranked = hybrid(self.NAME, peaks, ("lamp",))
        assert ranked[0].start < 22.0 < ranked[0].end
        assert any("follows 'lamp'" in r for r in ranked[0].reasons)
        assert any("motion peak" in r for r in ranked[0].reasons)
        assert ranked[0].details["peak_t"] == 22.0
        anchor = ranked[0].details["speech_anchor"]
        assert anchor["text"] == "lamp"
        assert 20 <= anchor["time"] < 22
        assert ranked[0].details["score_adjustments"]["reveal_bonus"] > 0

    def test_a_peak_long_after_the_name_gets_no_boost(self) -> None:
        peaks = [Peak(27.0, 26.8, 0.5, "motion"), Peak(35.0, 34.8, 0.95, "motion")]
        ranked = hybrid(self.NAME, peaks, ("lamp",))
        assert not any("follows" in r for c in ranked for r in c.reasons)
        assert ranked[0].start > 30.0

    def test_shake_is_not_penalised_where_the_peak_follows_a_name(self) -> None:
        peaks = [Peak(22.0, 21.8, 0.5, "motion")]
        calm = hybrid(self.NAME, peaks, ("lamp",))[0]
        shaken = hybrid(self.NAME, peaks, ("lamp",), spread=np.full(COUNT, 0.5))[0]
        assert shaken.score == pytest.approx(calm.score)
        assert not any("penalised" in r for r in shaken.reasons)

    def test_shake_far_from_any_name_is_still_penalised(self) -> None:
        peaks = [Peak(35.0, 34.8, 0.9, "motion")]
        shaken = hybrid(self.NAME, peaks, ("lamp",), spread=np.full(COUNT, 0.5))
        far = next(c for c in shaken if c.start > 30.0)
        assert any("penalised" in r for r in far.reasons)

    def test_a_keyword_phrase_without_motion_is_still_listed(self) -> None:
        ranked = hybrid(self.NAME, [], ("lamp",))
        assert ranked
        assert "lamp" in ranked[0].details["words"]

    def test_a_weak_phrase_without_motion_is_not_listed(self) -> None:
        assert hybrid(say("then it was quite pretty", 20.0), []) == []


@requires_ffmpeg
class TestSpeechScanEndToEnd:
    def test_a_forced_speech_scan_keeps_the_schema_and_names_the_words(
        self, tmp_path: Path
    ) -> None:
        clip = make_known_clip(tmp_path / "known.mp4")
        srt = tmp_path / "t.srt"
        srt.write_text("1\n00:00:01,200 --> 00:00:02,800\nlook at this lamp\n")
        status, _, err = call(
            "scan",
            str(clip),
            "--out",
            str(tmp_path / "out"),
            "--transcript",
            str(srt),
            "--mode",
            "speech",
            "--keywords",
            "lamp",
        )
        assert status == 0, err
        scan = ScanFile.read(tmp_path / "out" / "known.scan.json")
        assert scan.extra["mode"] == "speech"
        assert scan.extra["language"] == "en"
        assert scan.candidates
        assert all("words" in c for c in scan.candidates)
        assert scan.candidates[0]["words"]
        assert (tmp_path / "out" / "known.sheets" / "cand-01.jpg").is_file()


@requires_ffmpeg
class TestDefaultMode:
    def test_speech_over_the_whole_clip_does_not_switch_the_default_off_motion(
        self, tmp_path: Path
    ) -> None:
        clip = make_known_clip(tmp_path / "known.mp4")
        srt = tmp_path / "t.srt"
        srt.write_text("1\n00:00:00,100 --> 00:00:02,900\nlook at this lamp\n")
        status, _, err = call(
            "scan", str(clip), "--out", str(tmp_path / "out"), "--transcript", str(srt)
        )
        assert status == 0, err
        assert ScanFile.read(tmp_path / "out" / "known.scan.json").extra["mode"] == "motion"
