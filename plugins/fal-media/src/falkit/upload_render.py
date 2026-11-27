"""How an upload is shown: the file and the server's answer in a few lines, or one JSON document."""

from __future__ import annotations

from dataclasses import dataclass

from falkit.estimate_render import JsonObject
from falkit.fetch_render import labelled, more, probe_text
from falkit.text import quoted
from falkit.upload import Uploaded
from falkit.validate import require_whole

PUBLIC = "the file is public: anyone who has its address can download it"


@dataclass(frozen=True)
class Recording:
    """What came of the public address: none was given, it was recorded, or recording failed."""

    file_url: str | None = None
    recorded: bool = False

    def __post_init__(self) -> None:
        if self.recorded and self.file_url is None:
            raise ValueError("an address that was recorded must be given")

    @property
    def recorded_url(self) -> str | None:
        return self.file_url if self.recorded else None

    @property
    def failed(self) -> bool:
        return self.file_url is not None and not self.recorded


NOT_GIVEN = Recording()


def public_notice(expires_in: int | None) -> str:
    """One line for the person: anyone with the address can read the file, and until when."""
    if expires_in is None:
        # A prepared upload has no documented lifetime, so the notice must not promise one.
        return f"{PUBLIC}, and fal documents no expiry for a prepared upload"
    require_whole(expires_in, "expires_in", 1)
    return (
        f"{PUBLIC}, until it expires {expires_in} s after the upload (as stated with --expires-in)"
    )


def uploaded_text(uploaded: Uploaded, recording: Recording = NOT_GIVEN) -> str:
    _require_uploaded(uploaded)
    lines = [
        labelled("uploaded", str(uploaded.path)),
        more(f"{probe_text(uploaded.probe)}, {uploaded.size} bytes, sha256 {uploaded.sha256}"),
        more(f"sent to {uploaded.host}; the server answered {uploaded.status}"),
    ]
    if recording.recorded_url is not None:
        lines.append(labelled("recorded", recording.recorded_url))
    return "".join(f"{line}\n" for line in lines)


def uploaded_document(
    uploaded: Uploaded, expires_in: int | None, recording: Recording = NOT_GIVEN
) -> JsonObject:
    _require_uploaded(uploaded)
    return {
        "path": str(uploaded.path),
        "bytes": uploaded.size,
        "sha256": uploaded.sha256,
        "host": uploaded.host,
        "status": uploaded.status,
        "probe": uploaded.probe.as_record(),
        "public": True,
        "expires_in_s": expires_in,
        "notice": public_notice(expires_in),
        "file_url": recording.file_url,
        "recorded": recording.recorded,
    }


def _require_uploaded(uploaded: object) -> None:
    if not isinstance(uploaded, Uploaded):
        raise ValueError(f"uploaded must be an Uploaded, got {quoted(uploaded)}")
