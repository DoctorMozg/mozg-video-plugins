"""What the dvr-probe command tests share: a fake ffprobe that answers by file name, and plans."""

from __future__ import annotations

import copy
import io
import json
import subprocess
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from dvrkit.probe import MediaProber
from dvrkit.probe_cli import PROG, execute, parse_args
from dvrkit.strict_json import loads_strict
from manifest_docs import Doc, manifest, shot
from probe_docs import (
    FakeFfprobe,
    Reply,
    audio_stream,
    completed,
    printed,
    probe_document,
    video_stream,
)

TAGGED = {"color_primaries": "bt709", "color_transfer": "bt709", "color_space": "bt709"}
SOUND = audio_stream(codec_name="pcm_s16le", duration="5.041667")
# What a 5 s ambience shot of a 24 fps 1280x720 project asks of its file.
PLAN = ("--planned-s", "5", "--fps", "24", "--size", "1280x720", "--audio", "ambience")
CLEAN_TEXT = (
    "  video h264 1280x720, 24 fps, 121 frames, 5.056 s; sound pcm_s16le 48000 Hz 2 ch\n  ok\n"
)
# The fake ffprobe answers by file name; a name that is not here gets the clean reply.
REPLIES: dict[str, Reply] = {
    "clean.mp4": printed(probe_document(video_stream(**TAGGED), SOUND)),
    "untagged.mp4": printed(probe_document(video_stream(), SOUND)),
    "off_plan.mp4": printed(
        probe_document(video_stream(**TAGGED, nb_frames="300", nb_read_packets="300"), SOUND)
    ),
    "silent.mp4": printed(probe_document(video_stream(**TAGGED))),
    "uncounted.mp4": printed(probe_document(video_stream(**TAGGED, nb_read_packets=None), SOUND)),
    "nothing.mp4": printed(probe_document()),
    "sparse.mp4": printed(
        probe_document(
            video_stream(
                width=None,
                height=None,
                r_frame_rate=None,
                avg_frame_rate=None,
                nb_frames=None,
                nb_read_packets=None,
                duration=None,
            ),
            audio_stream(codec_name="pcm_s16le", sample_rate=None, channels=None, duration=None),
            duration=None,
        )
    ),
    "half_size.mp4": printed(probe_document(video_stream(**TAGGED, height=None), SOUND)),
    "drifting.mp4": printed(probe_document(video_stream(**TAGGED, avg_frame_rate="47/2"), SOUND)),
    "cd.mp4": printed(
        probe_document(
            video_stream(**TAGGED), audio_stream(codec_name="pcm_s16le", sample_rate="44100")
        )
    ),
    # As ffprobe 6.1.1 prints a png, but tagged: a default 25/1 rate, one packet read, no length.
    "title.png": printed(
        probe_document(
            video_stream(
                **TAGGED,
                codec_name="png",
                r_frame_rate="25/1",
                avg_frame_rate="25/1",
                nb_frames=None,
                nb_read_packets="1",
                duration=None,
                bit_rate=None,
            ),
            format_name="png_pipe",
            duration=None,
        )
    ),
    "broken.mp4": completed(returncode=1, stderr="moov atom not found"),
    "slow.mp4": subprocess.TimeoutExpired("ffprobe", 60.0),
    "garbage.mp4": completed("not json at all"),
}


class Run(NamedTuple):
    code: int
    out: str
    err: str


def refusal(message: str) -> str:
    return f"{PROG}: {message}\n"


def headings(out: str) -> list[str]:
    """The lines of a text result that name a file or sum it up, without their details."""
    return [line for line in out.splitlines() if not line.startswith(" ")]


def run(prober: MediaProber | None, *argv: str) -> Run:
    out, err = io.StringIO(), io.StringIO()
    code = execute(parse_args(argv), out, err, prober)
    return Run(code, out.getvalue(), err.getvalue())


def parsed(out: str) -> dict[str, Any]:
    """The JSON a run printed; its shape is what the test then checks, so it is not typed here."""
    document = loads_strict(out)
    assert isinstance(document, dict)
    return document


def project_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with a stub file for every fake reply; the working folder is moved into it."""
    project = tmp_path / "project"
    (project / "sub").mkdir(parents=True)
    for name in REPLIES:
        (project / name).write_bytes(b"stub")
    (project / "empty.mp4").write_bytes(b"")
    monkeypatch.chdir(project)
    return project


def stub(folder: Path, name: str) -> Path:
    """A one-word file named `name` under `folder`; the fake ffprobe never opens it."""
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"stub")
    return path


def fake_prober() -> MediaProber:
    runner = FakeFfprobe(lambda argv: REPLIES.get(Path(argv[-1]).name, REPLIES["clean.mp4"]))
    return MediaProber(runner=runner)


def ok_shot(shot_id: str, order: int, file: str, **fields: object) -> Doc:
    """A shot of 5 s that has its file."""
    return shot(shot_id, order, **{"status": "ok", "file": file, "planned_s": 5, **fields})


def plan_of(*shots: Doc, **project: object) -> Doc:
    """A manifest of a 24 fps 1280x720 project with these shots."""
    document = manifest(shots=shots)
    document["project"] = {"timeline_fps": 24, "width": 1280, "height": 720, **project}
    return document


def write_manifest(folder: Path, document: Doc | str | bytes, name: str = "manifest.json") -> Path:
    path = folder / name
    if isinstance(document, bytes):
        path.write_bytes(document)
    else:
        path.write_text(document if isinstance(document, str) else json.dumps(document))
    return path


def with_value(document: Doc, pointer: str, value: object) -> Doc:
    """A copy of the document with the value at a JSON Pointer set, or removed for `...`."""
    changed = copy.deepcopy(document)
    *parents, last = [int(part) if part.isdigit() else part for part in pointer.split("/")[1:]]
    holder: object = changed
    for step in parents:
        holder = holder[step]  # type: ignore[index]
    if value is ...:
        del holder[last]  # type: ignore[attr-defined]
    else:
        holder[last] = value  # type: ignore[index]
    return changed


def logged(caplog: pytest.LogCaptureFixture) -> list[str]:
    """What the command logged, in order, without what the modules under it logged on the way."""
    return [record.getMessage() for record in caplog.records if record.name == "dvrkit.probe_cli"]


NUMBER_HINT = "expected a positive number such as 5 or 23.976"
HERTZ_HINT = "expected a whole number of hertz"
SIZE_HINT = "expected WIDTHxHEIGHT such as 1920x1080"


def refused(option: str, hint: str, words: str, *more: str) -> list[tuple[str, str, str]]:
    """The values of one option that must be refused, from the words of `words` and `more`."""
    return [(option, hint, value) for value in [*words.split(), *more]]


# Option, the hint its refusal gives, and a value it must refuse.
REFUSED_NUMBERS = [
    *refused("--planned-s", NUMBER_HINT, "0 0.0 -3 abc 1e3 1. .5 1,5 5s 1234567890", "", "٣"),
    *refused("--planned-s", NUMBER_HINT, "1.1234567890"),
    *refused("--fps", NUMBER_HINT, "nan inf -24 0"),
    *refused("--audio-rate", HERTZ_HINT, "0 44100.5 -1 1234567890", "", "٤٨٠٠٠"),
    *refused("--size", SIZE_HINT, "1920 0x1080 1920x0 1920x x1080 1920*1080 1000000x1 1x1000000"),
    *refused("--size", SIZE_HINT, "", "1920 x 1080", "٣x٣"),
]

# A name in the project folder, and why its probe fails.
UNREADABLE_FILES = [
    ("gone.mp4", "'gone.mp4' does not exist"),
    ("sub", "'sub' is a directory, not a media file"),
    ("empty.mp4", "'empty.mp4' is empty (0 bytes)"),
    ("broken.mp4", "ffprobe could not read 'broken.mp4': moov atom not found"),
    ("slow.mp4", "ffprobe did not finish 'slow.mp4' within 60 s"),
    ("garbage.mp4", "ffprobe did not print JSON for 'garbage.mp4'"),
]
# A file, the options that bring a rule to bear on it, and the code of the finding it earns.
OPTION_RULES = [
    ("clean.mp4", ["--planned-s", "1"], "frames_off_plan"),
    ("clean.mp4", ["--fps", "30"], "frame_rate_not_timeline"),
    ("clean.mp4", ["--size", "720x1280"], "aspect_differs"),
    ("clean.mp4", ["--audio-rate", "44100"], "audio_rate"),
    ("silent.mp4", ["--audio", "speech_lipsync"], "audio_missing"),
    ("title.png", [], "no_video"),
    ("title.png", ["--origin", "footage"], "no_video"),
]
# A file, extra flags, and whether the file passes (the sample plan is given besides).
VERDICTS = [
    ("clean.mp4", [], True),
    ("untagged.mp4", [], True),
    ("untagged.mp4", ["--strict"], False),
    ("clean.mp4", ["--strict"], True),
    ("off_plan.mp4", [], False),
    ("off_plan.mp4", ["--strict"], False),
    ("gone.mp4", [], False),
]
# A file, and the line that describes it; the rate shown is the nominal one, not the average.
DESCRIBED_FACTS = [
    ("sparse.mp4", "video h264; sound pcm_s16le"),
    ("half_size.mp4", "video h264, 24 fps, 121 frames, 5.056 s; sound pcm_s16le 48000 Hz 2 ch"),
    (
        "drifting.mp4",
        "video h264 1280x720, 24 fps, 121 frames, 5.056 s; sound pcm_s16le 48000 Hz 2 ch",
    ),
]

LEFT_OUT = "status 'planned' has no file to probe"
# The fields of a shot that has nothing to probe, and the reason it is listed as skipped for.
NO_FILE_SHOTS = [
    ({"status": "planned"}, LEFT_OUT),
    ({"status": "missing"}, "status 'missing' has no file to probe"),
    ({"status": "refused"}, "status 'refused' has no file to probe"),
    ({"status": "planned", "file": "clean.mp4"}, LEFT_OUT),
    ({"status": "ok"}, "the shot lists no file"),
    ({"status": "stale"}, "the shot lists no file"),
]
# Settings of the project that a clean 24 fps 1280x720 file breaks, and the finding they earn.
PROJECT_SETTINGS = [
    ({"timeline_fps": 30}, "frame_rate_not_timeline"),
    ({"width": 720, "height": 1280}, "aspect_differs"),
    ({"audio_rate": 44100}, "audio_rate"),
]

BASE = plan_of(ok_shot("s1", 1, "clean.mp4"))
LOOK = "dvr-manifest check names what is wrong"
SIZE_RULE = "size must be two whole numbers of at least 1"
SOUNDS = "audio_content must be one of none, ambience, speech_lipsync, sync_sfx"
ORIGINS = "origin must be one of generated, footage, title, still"


def broken(label: str, pointer: str, value: object, message: str) -> object:
    """A manifest with one thing wrong, set apart for a test, and the refusal it must earn."""
    return pytest.param(with_value(BASE, pointer, value), message, id=label)


BAD_MANIFESTS = [
    broken("no project", "/project", ..., f"/project is missing; {LOOK}"),
    broken("project null", "/project", None, f"/project is null; {LOOK}"),
    broken("project list", "/project", [], "/project must be an object, got a list"),
    broken("no fps", "/project/timeline_fps", ..., f"/project/timeline_fps is missing; {LOOK}"),
    broken("fps null", "/project/timeline_fps", None, f"/project/timeline_fps is null; {LOOK}"),
    broken("no width", "/project/width", ..., f"/project/width is missing; {LOOK}"),
    broken("no height", "/project/height", ..., f"/project/height is missing; {LOOK}"),
    broken(
        "fps text",
        "/project/timeline_fps",
        "24",
        "/project: fps must be a positive number, got '24'",
    ),
    broken(
        "fps zero", "/project/timeline_fps", 0, "/project: fps must be a positive number, got 0"
    ),
    broken(
        "fps bool",
        "/project/timeline_fps",
        True,
        "/project: fps must be a positive number, got True",
    ),
    broken("width zero", "/project/width", 0, f"/project: {SIZE_RULE}, got (0, 720)"),
    broken("height text", "/project/height", "720", f"/project: {SIZE_RULE}, got (1280, '720')"),
    broken(
        "rate text",
        "/project/audio_rate",
        "48000",
        "/project: audio_rate must be a whole number, 1 or more, got '48000'",
    ),
    broken("rate null", "/project/audio_rate", None, f"/project/audio_rate is null; {LOOK}"),
    broken(
        "media root", "/project/media_root", 5, "project.media_root must be a non-empty text, got 5"
    ),
    broken("no shots", "/shots", ..., f"/shots is missing; {LOOK}"),
    broken("shots null", "/shots", None, f"/shots is null; {LOOK}"),
    broken("shots object", "/shots", {}, "/shots must be a list, got a dict"),
    broken("shot text", "/shots", ["x"], "/shots/0 must be an object, got 'x'"),
    broken("no id", "/shots/0/shot_id", ..., f"/shots/0/shot_id is missing; {LOOK}"),
    broken(
        "blank id", "/shots/0/shot_id", "  ", "/shots/0/shot_id must be a non-empty text, got ' '"
    ),
    broken("number id", "/shots/0/shot_id", 5, "/shots/0/shot_id must be a non-empty text, got 5"),
    broken("no status", "/shots/0/status", ..., f"/shots/0/status is missing; {LOOK}"),
    broken("no origin", "/shots/0/origin", ..., f"/shots/0/origin is missing; {LOOK}"),
    broken("odd origin", "/shots/0/origin", "alien", f"/shots/0: {ORIGINS}, got 'alien'"),
    broken("no plan", "/shots/0/planned_s", ..., f"/shots/0/planned_s is missing; {LOOK}"),
    broken("plan null", "/shots/0/planned_s", None, f"/shots/0/planned_s is null; {LOOK}"),
    broken(
        "plan negative",
        "/shots/0/planned_s",
        -1,
        "/shots/0: planned_s must be a positive number, got -1",
    ),
    broken(
        "plan text",
        "/shots/0/planned_s",
        "5",
        "/shots/0: planned_s must be a positive number, got '5'",
    ),
    broken(
        "plan bool",
        "/shots/0/planned_s",
        True,
        "/shots/0: planned_s must be a positive number, got True",
    ),
    broken("odd sound", "/shots/0/audio_content", "loud", f"/shots/0: {SOUNDS}, got 'loud'"),
    broken("sound null", "/shots/0/audio_content", None, f"/shots/0: {SOUNDS}, got None"),
    broken("file number", "/shots/0/file", 3, "/shots/0/file must be a non-empty text, got 3"),
    broken("file empty", "/shots/0/file", "", "/shots/0/file must be a non-empty text, got ''"),
    broken("file null", "/shots/0/file", None, "/shots/0/file must be a non-empty text, got None"),
    pytest.param(
        plan_of(ok_shot("s1", 1, "clean.mp4"), ok_shot("s2", 2, "clean.mp4", origin="alien")),
        f"/shots/1: {ORIGINS}, got 'alien'",
        id="second shot",
    ),
]

# A manifest file that is not a manifest, and what the refusal says after "manifest PATH".
BAD_FILES = [
    pytest.param(b"", "is not JSON: Expecting value: line 1 column 1 (char 0)", id="empty"),
    pytest.param(
        b"{",
        "is not JSON: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)",
        id="open brace",
    ),
    pytest.param(
        b"\xef\xbb\xbf{}",
        "is not JSON: Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0)",
        id="byte order mark",
    ),
    pytest.param(
        b'{"a": 1, "a": 2}',
        "is not JSON: the key 'a' appears twice in one object",
        id="repeated key",
    ),
    pytest.param(b'{"a": NaN}', "is not JSON: NaN is not a finite JSON number", id="NaN"),
    pytest.param(
        b"[" * 100_000, "is not JSON: the text is nested too deeply to read", id="nesting"
    ),
    pytest.param(b"\xff\xfe{}", "is not UTF-8 text: invalid start byte", id="not UTF-8"),
    pytest.param(b"[]", "must hold a JSON object, got a list", id="a list"),
    pytest.param(b'"x"', "must hold a JSON object, got 'x'", id="a text"),
    pytest.param(b"null", "must hold a JSON object, got None", id="null"),
    pytest.param(b"42", "must hold a JSON object, got 42", id="a number"),
]
