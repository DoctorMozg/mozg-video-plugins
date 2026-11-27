"""`dvr-voice`: embeds each scripted voice line of a manifest, and each lip-sync take, and compares
it with the reference lines of its character. Warn-only: the report says which lines drift."""

from __future__ import annotations

import logging
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from dvrkit.cli_io import MAX_JSON_BYTES, json_text, read_bounded_text, write_new_text
from dvrkit.manifest import ManifestChecker
from dvrkit.strict_json import loads_strict
from dvrkit.transcribe import require_new_file
from dvrkit.transcribe_check import (
    CheckRefused,
    Line,
    LinePlanner,
    Separation,
    first_failure,
)
from dvrkit.vocals import write_new_wav
from dvrkit.voice_embedding import NoSpeechError, Window
from dvrkit.voice_identity import (
    LOW_CONFIDENCE_S,
    SIMILARITY_MIN,
    Reference,
    VoiceJudge,
    VoiceScore,
)

logger = logging.getLogger("dvrkit.voice_check")

# The planner wants a language for the words of a line; a timbre check never reads them.
PLANNER_LANGUAGE = "en"

# Where the voice of a line was taken from: its voice file, its take as it plays, or its take
# with the voice drawn out of the sound under it.
Source = str
VOICE_FILE: Source = "voice file"
TAKE: Source = "take"
SEPARATED_TAKE: Source = "separated take"


@dataclass(frozen=True)
class LineResult:
    """A line, whose voice it is meant to be, and how close it sounds."""

    label: str
    stem_id: str
    speaker: str
    source: Source
    score: VoiceScore


@dataclass(frozen=True)
class NotChecked:
    """A line that was not compared, and why."""

    subject: str
    reason: str


@dataclass(frozen=True)
class VoiceOutcome:
    references: tuple[Reference, ...]
    results: tuple[LineResult, ...]
    not_checked: tuple[NotChecked, ...]

    @property
    def drifting(self) -> tuple[LineResult, ...]:
        return tuple(result for result in self.results if result.score.code is not None)

    def as_document(self) -> dict[str, object]:
        """The report as JSON: the bar, each reference, each line and what was left out."""
        return {
            "threshold": SIMILARITY_MIN,
            "low_confidence_s": LOW_CONFIDENCE_S,
            "references": [
                {
                    "speaker": ref.speaker,
                    "files": [str(path) for path in ref.files],
                    "speech_s": [round(seconds, 2) for seconds in ref.speech_s],
                }
                for ref in self.references
            ],
            "lines": [
                {
                    "label": item.label,
                    "stem_id": item.stem_id,
                    "speaker": item.speaker,
                    "source": item.source,
                    "similarity": round(item.score.similarity, 4),
                    "speech_s": round(item.score.speech_s, 2),
                    "confidence": "low" if item.score.low_confidence else "ok",
                    "finding": item.score.code,
                }
                for item in self.results
            ],
            "not_checked": [
                {"subject": item.subject, "reason": item.reason} for item in self.not_checked
            ],
        }


class VoiceCheck:
    """Compares the lines of one manifest with the references given for its speakers; the judge,
    which loads a model, is made only when there is something to compare."""

    def __init__(
        self,
        checker: ManifestChecker,
        judge: Callable[[], VoiceJudge],
        separation: Callable[[], Separation] | None = None,
    ) -> None:
        self._checker = checker
        self._make_judge = judge
        self._make_separation = separation
        self._separation: Separation | None = None

    def run(
        self, manifest: Path, references: Mapping[str, Sequence[Path]], out: Path
    ) -> VoiceOutcome:
        require_new_file(out)
        text = read_bounded_text(manifest, "the manifest", MAX_JSON_BYTES)
        report = self._checker.check_text(text)
        if report.failed:
            raise CheckRefused(
                f"the manifest {manifest} fails its checks, so its lines are not compared: "
                f"{first_failure(report)}"
            )
        document = self._checker.lifted(cast("Mapping[str, object]", loads_strict(text)))
        lines, unheard = LinePlanner(document, manifest.parent, PLANNER_LANGUAGE).plan()
        not_checked = [NotChecked(item.subject, item.reason) for item in unheard]
        speakers = _speakers(document)
        wanted, skipped = self._split(lines, speakers, references)
        not_checked += skipped
        refs: dict[str, Reference] = {}
        results: list[LineResult] = []
        if wanted:
            judge = self._make_judge()
            for speaker in sorted({speaker for _, speaker in wanted}):
                refs[speaker] = judge.reference(speaker, references[speaker])
            results, failed = self._compare(judge, wanted, refs)
            not_checked += failed
        outcome = VoiceOutcome(tuple(refs.values()), tuple(results), tuple(not_checked))
        write_new_text(out, json_text(outcome.as_document()))
        logger.info(
            "wrote %s: %d line(s) compared, %d drifting", out, len(results), len(outcome.drifting)
        )
        return outcome

    @staticmethod
    def _split(
        lines: Sequence[Line],
        speakers: Mapping[str, str],
        references: Mapping[str, Sequence[Path]],
    ) -> tuple[list[tuple[Line, str]], list[NotChecked]]:
        wanted: list[tuple[Line, str]] = []
        skipped: list[NotChecked] = []
        for line in lines:
            subject = f"stem {line.stem.stem_id}"
            speaker = speakers.get(line.stem.stem_id)
            if line.route != "take":
                skipped.append(NotChecked(subject, "is sung, and a singing voice is not compared"))
            elif speaker is None:
                skipped.append(NotChecked(subject, "names no speaker_id"))
            elif speaker not in references:
                skipped.append(NotChecked(subject, f"has no reference line for speaker {speaker}"))
            else:
                wanted.append((line, speaker))
        return wanted, skipped

    def _compare(
        self, judge: VoiceJudge, wanted: Sequence[tuple[Line, str]], refs: Mapping[str, Reference]
    ) -> tuple[list[LineResult], list[NotChecked]]:
        results: list[LineResult] = []
        failed: list[NotChecked] = []
        with tempfile.TemporaryDirectory(prefix="dvr-voice-") as folder:
            for number, (line, speaker) in enumerate(wanted):
                media, window, source = self._voice_of(line, Path(folder) / f"voice-{number}.wav")
                try:
                    score = judge.score(refs[speaker], media, window)
                except NoSpeechError as error:
                    failed.append(NotChecked(f"stem {line.stem.stem_id}", str(error)))
                    continue
                results.append(LineResult(line.label, line.stem.stem_id, speaker, source, score))
        return results, failed

    def _voice_of(self, line: Line, scratch: Path) -> tuple[Path, Window | None, Source]:
        """The file and window to embed: a lip-sync take is separated first when a separator was
        given, since the room and music under its speech are no part of the voice."""
        if not line.stem.lip_sync:
            return line.media, line.window, VOICE_FILE
        if self._make_separation is None:
            return line.media, line.window, TAKE
        self._separation = self._separation or self._make_separation()
        write_new_wav(scratch, self._separation.vocal(line.media, line.window))
        return scratch, None, SEPARATED_TAKE


def _speakers(document: Mapping[str, object]) -> dict[str, str]:
    """The speaker_id of each voice stem that names one, by stem id."""
    found: dict[str, str] = {}
    for entry in cast("list[Mapping[str, object]]", document["stems"]):
        voice = entry.get("voice")
        speaker = voice.get("speaker_id") if isinstance(voice, Mapping) else None
        if isinstance(speaker, str) and speaker.strip():
            found[str(entry["stem_id"])] = speaker
    return found
