"""Finds background music on Openverse, anonymously, and downloads a result from the provider
that Openverse names. Openverse aggregates other catalogues, so every licence it reports is a
claim to be re-checked on the source page."""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode, urlparse

from ffkit.errors import MusicError
from ffkit.music_licence import MusicShelf, TrackSource

LOG = logging.getLogger(__name__)

API = "https://api.openverse.org/v1/audio/"
USER_AGENT = "ffkit/0.21"
TIMEOUT_S = 30.0
MAX_BYTES = 80 * 1024 * 1024
PAGE_SIZE = 20
MAX_PAGES = 5
# A mood phrase is asked one word at a time, because the search wants every word at once and a
# phrase returns next to nothing; one page each keeps a phrase to this many requests.
MOOD_WORDS = 3
RESULTS_SCHEMA = "ffkit-music-results/1"
# What a brand or monetised account can clear without a paid licence, and what a personal one adds.
SEARCH_LICENCES = {
    "commercial": ("cc0", "pdm", "by"),
    "personal": ("cc0", "pdm", "by", "by-sa", "by-nc", "by-nc-sa"),
}
# Providers whose audio url Openverse returns for a file the provider serves on purpose; any
# other catalogue is a page for a person to download from.
DOWNLOAD_PROVIDERS = ("freesound", "jamendo", "wikimedia_audio")
# Providers whose API terms bar commercial use of what the API serves, with the way forward.
PERSONAL_ONLY_DOWNLOADS = {
    "jamendo": (
        "Jamendo's API terms (2013) allow non-commercial use only, and ad revenue counts as "
        "commercial: license the track through Jamendo Licensing and record it with "
        "`ffkit music add --licence paid --certificate FILE`"
    )
}
# The provider's own id sits in the page url; each pattern was read from a recorded result.
PROVIDER_ID_IN_URL = {
    "jamendo": re.compile(r"/track/(\d+)"),
    "freesound": re.compile(r"/sounds/(\d+)"),
    "wikimedia_audio": re.compile(r"[?&]curid=(\d+)"),
}
NOTE = (
    "Openverse aggregates other catalogues: re-check the licence on the source page "
    "(page_url) before the track goes into a video, and keep the credit line."
)

Fetch = Callable[[str], bytes]


def http_get(url: str) -> bytes:
    """One anonymous GET with a generic User-Agent; a throttled answer is reported, not retried."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer:
            body: bytes = answer.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            after = error.headers.get("Retry-After") if error.headers else None
            wait = f"{after} s" if after else "a minute"
            raise MusicError(
                f"{urlparse(url).netloc} answered 429, too many requests: wait {wait} and run "
                "again (anonymous use is throttled)"
            ) from error
        raise MusicError(f"{urlparse(url).netloc} answered {error.code} for {url}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise MusicError(f"{url} cannot be reached: {error}") from error
    if len(body) > MAX_BYTES:
        raise MusicError(f"{url} is larger than {MAX_BYTES // 2**20} MB, not downloaded")
    return body


@dataclass(frozen=True)
class SearchQuery:
    text: str
    use: str
    mood: str = ""
    min_s: float = 30.0
    max_s: float | None = None
    instrumental: bool = False
    category: str = "music"
    limit: int = 20


@dataclass(frozen=True)
class Track:
    track_id: str
    title: str
    creator: str
    page_url: str
    audio_url: str
    licence: str
    licence_version: str
    licence_url: str
    attribution: str
    duration_s: float
    bit_rate: int | None
    provider: str
    tags: tuple[str, ...]
    provider_id: str = ""

    @property
    def get_note(self) -> str:
        return "personal only" if self.provider in PERSONAL_ONLY_DOWNLOADS else "ok"

    def row(self) -> dict[str, object]:
        return {
            "id": self.track_id,
            "title": self.title,
            "creator": self.creator,
            "page_url": self.page_url,
            "provider": self.provider,
            "provider_id": self.provider_id,
            "licence": self.licence,
            "licence_version": self.licence_version,
            "licence_url": self.licence_url,
            "attribution": self.attribution,
            "duration_s": round(self.duration_s, 1),
            "bit_rate": self.bit_rate,
            "get": self.get_note,
        }


def parse_track(row: dict[str, object]) -> Track:
    """A track from one Openverse audio result; a result without an id or a licence is refused."""
    try:
        tags = row.get("tags")
        names = (
            tuple(str(t["name"]) for t in tags if isinstance(t, dict))
            if isinstance(tags, list)
            else ()
        )
        duration = row.get("duration")
        bit_rate = row.get("bit_rate")
        provider = str(row.get("provider") or row.get("source") or "")
        page_url = str(row.get("foreign_landing_url") or "")
        return Track(
            track_id=str(row["id"]),
            title=str(row.get("title") or ""),
            creator=str(row.get("creator") or ""),
            page_url=page_url,
            audio_url=str(row.get("url") or ""),
            licence=str(row["license"]),
            licence_version=str(row.get("license_version") or ""),
            licence_url=str(row.get("license_url") or ""),
            attribution=str(row.get("attribution") or ""),
            duration_s=float(duration) / 1000 if isinstance(duration, int | float) else 0.0,
            bit_rate=int(bit_rate) if isinstance(bit_rate, int | float) and bit_rate else None,
            provider=provider,
            tags=names,
            provider_id=_provider_id(provider, page_url, row.get("foreign_identifier")),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise MusicError(f"an Openverse result is missing {error}: {str(row)[:120]}") from error


def _provider_id(provider: str, page_url: str, foreign: object) -> str:
    if isinstance(foreign, str | int) and str(foreign).strip():
        return str(foreign).strip()
    pattern = PROVIDER_ID_IN_URL.get(provider)
    found = pattern.search(page_url) if pattern else None
    return found.group(1) if found else ""


def _slug(track: Track) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", track.title.lower()).strip("-")[:40].strip("-")
    return f"{words or 'track'}-{track.track_id[:8]}"


class Openverse:
    def __init__(self, fetch: Fetch | None = None) -> None:
        self._fetch = fetch or http_get

    def _json(self, url: str) -> dict[str, object]:
        try:
            document = json.loads(self._fetch(url))
        except ValueError as error:
            raise MusicError(f"{url} did not answer with JSON: {error}") from error
        if not isinstance(document, dict):
            raise MusicError(f"{url} did not answer with a JSON object")
        return document

    def search(self, query: SearchQuery) -> list[Track]:
        """Tracks that fit the use and the length window, best ranked first. A mood of several
        words is asked word by word and the answers are merged by rank."""
        words = query.mood.split()[:MOOD_WORDS]
        if len(words) < 2:
            text = " ".join([query.text, *words]).strip()
            return self._ask(text, query, MAX_PAGES)[: query.limit]
        if len(query.mood.split()) > MOOD_WORDS:
            LOG.warning("mood %r: only its first %d words are asked", query.mood, MOOD_WORDS)
        answers = [self._ask(f"{query.text} {word}".strip(), query, 1) for word in words]
        merged: list[Track] = []
        seen: set[str] = set()
        for rank in range(max(len(answer) for answer in answers)):
            for answer in answers:
                if rank < len(answer) and answer[rank].track_id not in seen:
                    seen.add(answer[rank].track_id)
                    merged.append(answer[rank])
        LOG.info("%d track(s) for mood %r in %d queries", len(merged), query.mood, len(words))
        return merged[: query.limit]

    def _ask(self, text: str, query: SearchQuery, max_pages: int) -> list[Track]:
        licences = SEARCH_LICENCES[query.use]
        params = {"q": text, "license": ",".join(licences), "page_size": str(PAGE_SIZE)}
        if query.category != "any":
            params["category"] = query.category
        found: list[Track] = []
        for page in range(1, max_pages + 1):
            document = self._json(f"{API}?{urlencode({**params, 'page': page})}")
            results = document.get("results")
            if not isinstance(results, list) or not results:
                break
            seen = {track.track_id for track in found}
            for row in results:
                track = parse_track(row)
                if track.track_id not in seen and self._fits(track, query, licences):
                    found.append(track)
            pages = document.get("page_count")
            if len(found) >= query.limit or not isinstance(pages, int) or page >= pages:
                break
        LOG.info("%d track(s) fit %r for %s use", len(found), text, query.use)
        return found

    @staticmethod
    def _fits(track: Track, query: SearchQuery, licences: tuple[str, ...]) -> bool:
        # Openverse's own filter is trusted but not relied on: a wrong licence costs a claim.
        if track.licence not in licences or track.duration_s < query.min_s:
            return False
        if query.max_s is not None and track.duration_s > query.max_s:
            return False
        return not query.instrumental or "instrumental" in track.tags

    def detail(self, track_id: str) -> Track:
        if not re.fullmatch(r"[0-9a-f-]{8,40}", track_id):
            raise MusicError(f"not an Openverse result id: {track_id!r}")
        return parse_track(self._json(f"{API}{track_id}/"))

    def get(self, track_id: str, use: str, shelf: MusicShelf) -> Path:
        """Downloads the audio of one result into the shelf and writes its licence record; the
        licence and the provider are checked before any audio is fetched."""
        track = self.detail(track_id)
        if track.provider not in DOWNLOAD_PROVIDERS:
            raise MusicError(
                f"{track.title!r} comes from {track.provider or 'an unknown provider'}, which has "
                f"no API for downloads: download it by hand from {track.page_url} and add it "
                "with `ffkit music add`"
            )
        source = TrackSource(
            provider=track.provider,
            page_url=track.page_url,
            track_id=track.track_id,
            title=track.title,
            artist=track.creator,
            licence=track.licence,
            licence_version=track.licence_version,
            licence_url=track.licence_url,
            credit=track.attribution,
            source_url=track.audio_url,
            provider_id=track.provider_id,
            listed_duration_s=track.duration_s or None,
        )
        shelf.check(source, use)
        if use == "commercial" and track.provider in PERSONAL_ONLY_DOWNLOADS:
            raise MusicError(
                f"{track.title!r} cannot be downloaded for commercial use: "
                f"{PERSONAL_ONLY_DOWNLOADS[track.provider]}"
            )
        suffix = Path(urlparse(track.audio_url).path).suffix or ".mp3"
        data = self._fetch(track.audio_url)
        return shelf.admit_bytes(f"{_slug(track)}{suffix}", data, source, use)


def write_results(path: Path, query: SearchQuery, tracks: list[Track]) -> None:
    document = {
        "schema": RESULTS_SCHEMA,
        "note": NOTE,
        "query": {
            "text": query.text,
            "mood": query.mood,
            "use": query.use,
            "min_s": query.min_s,
            "max_s": query.max_s,
            "instrumental": query.instrumental,
            "category": query.category,
        },
        "results": [track.row() for track in tracks],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(document, handle, indent=2)
            handle.write("\n")
    except FileExistsError as error:
        raise MusicError(f"{path} exists; ffkit never overwrites, name a new file") from error
