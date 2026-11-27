# Finding music

The bed is chosen before the cut is fitted to the beat: `ffkit beats` and `beatfit` need the song, and a song swapped afterwards undoes the fit. A track found and licensed comes first; a generated bed (`elevenlabs/music` through `fal-assets`, paid) is the second route, for when nothing found fits the mood or the length.

## Order of routes

1. **Ask the use, unless the brief or context already says.** Is the video for a monetised or brand account, or personal? Commercial accepts CC0, CC BY with credit, and a paid licence with its certificate, and filters out NC, ND and share-alike. Personal also accepts NC. ND is refused in both: music laid under a video is a derivative. No commercial popular song as a bed unless the user brings its licence.

1. **Openverse search**, free and anonymous (no account, a generic User-Agent, only the search words leave the machine):

   ```bash
   ffkit music search --mood "upbeat bright" --use commercial --min-seconds 30 --max-seconds 200 --out found.json
   ffkit music get RESULT_ID --use commercial --music-dir music
   ```

   The search wants every word at once, so a phrase returns next to nothing. `--mood` takes up to three words and asks each on its own (one request each, at most three), then merges the answers by rank without repeats; `--query` words stay in every request. The example above ran live on 2026-11-12 and returned 14 tracks. Six more searches on 2026-11-19 (jazz, rock, ambient, cinematic; moods dark, calm, epic) returned 1 to 20 Jamendo tracks each, all CC BY and `personal only`; a Russian and a Spanish query returned none, so search with English words. The results carry no tempo and Jamendo reports no bit rate before the download: BPM, bit rate and sections are measured after `get`, by `ffkit music fit` below.

   `get: personal only` in the results marks a Jamendo track: Jamendo's API terms (2013) allow non-commercial use only and ad revenue counts as commercial, so `get --use commercial` refuses it before downloading. Its way forward is a Jamendo Licensing licence for the track (about EUR 29 for web and social, per its price page, UNTESTED here), recorded with `music add --licence paid --certificate FILE`. Personal use downloads as usual.

   `get` downloads only from the URL Openverse returns, and only for providers that serve files by API on purpose (Freesound, Jamendo, Wikimedia). It refuses a licence that does not fit before downloading, and writes the licence record. Anything else is a page for a person to download from.

1. **A file the user downloaded by hand** from Mixkit, Incompetech, Pixabay, the YouTube Audio Library or another site. The tool never downloads from Pixabay or from any site without an API (Pixabay's terms forbid scripted downloads). Record it:

   ```bash
   ffkit music add FILE --source-url PAGE --licence by --licence-version 4.0 --credit "LINE" --use commercial --provider incompetech
   ```

   `--licence` is `cc0`, `by`, `paid` (needs `--certificate`), `site-licence` for a site's own free licence such as Mixkit's (needs `--licence-url`, the terms page), or an NC, SA or ND variant that the use may refuse. `--content-id yes|no` when the provider says so.

1. **Epidemic Sound**, when the user has a subscription: through Epidemic Sound's own MCP server, in the user's session. This plugin does not ship or configure that server and never handles its keys. Search by mood, genre and BPM there, download with the subscription, then `ffkit music add FILE --licence paid --certificate FILE` with the certificate it gives. Which plan covers ads for a brand account is the user's to check (UNTESTED here).

1. **Generated bed**, second route: `fal-assets`, music bed, with a price quoted first.

## Fit check

```bash
ffkit music fit TRACK --length 45 [--beats SONG.json] [--drop-at 6]
```

It reports length against the cut, bit rate, integrated loudness, tempo and downbeats, and the sections of the track.

- **Bit rate** is called low only under 128 kbps (full-length VBR files of 162 to 187 kbps were measured, so 192 is no floor). A short file is called a preview only when the licence record beside it lists a longer track than the file holds (the record keeps `listed_duration_s` from the search result); a file with no record is never called one.
- **Sections** are steps of the smoothed level (5 dB or more between the means of the 2 s and 4 s windows on either side of a point) and of the spectral centroid (0.6 octave or more, reported only where no level step lies within 4 s). Each is a `drop` (up), a `breakdown` (down, and the level comes back), an `outro` (down, and the level never comes back within 6 dB) or a `timbre change`, and is snapped to a downbeat when one lies within 1 s. The first 3 s after the first sound are not scored, so a fade-in or leading silence is no drop. Every threshold is a constant in `music_sections.py`, measured on a handful of tracks; on 6 more tracks of one artist family with known gain steps injected (2026-11-19) it found 16 of 18 drops and breakdowns within 1 s (mean error 0.4 s), a 6 dB step in 4 of 6 and a 3.5 dB step in none; other genres are UNTESTED: the list says where to listen, it is no transcription of the song. A measured edge can sit a beat or two from where the ear puts the first sign of it.
- **A bed for a chosen drop.** `--drop-at S` takes the strongest `drop` and prints where to read the track so it lands on second S of the reel: the `in_s` of an `ffkit-reel/1` `beds` entry (`from_s` 0, `to_s` the cut), plus fades (0.5 s in, 3 s out, set once by ear; an entry itself fades only 6 ms, so apply them with `afade`). It says so, and prints no entry, when the drop is too early to land there or the track runs out before the cut ends. A track with no beat grid lands on the measured second.

A track with no beat grid is reported as such; ambient pads have none.

## Plan check of a generated bed

```bash
ffkit music check-plan TAKE.mp3 [TAKE2.mp3 ...] --plan REQUEST.json --bpm 136.5 [--beats SONG.json] [--json OUT]
```

`REQUEST.json` is the request that `dvr-music-plan` (davinci-resolve) writes: the sections come from `composition_plan.chunks`, each named in `[brackets]` at the start of its text and as long as its `duration_ms`. Per take it prints the tempo against `--bpm` with the beat count and jitter, the tracked beats that start a bar, the integrated loudness and true peak, and one row per section: RMS, the level under 150 Hz and over 4 kHz in dBFS, and the strongest onset within 0.4 s before to 0.8 s after the section start (its time, offset and height). A take that is silent, too short for 4 beats, without a steady beat or shorter than the plan by more than 0.125 s is reported on stderr and skipped, and the exit status is 1; the other takes are still measured. `--beats` takes the song analysis that `ffkit beats` wrote for the one take and starts the bars on its downbeats; without it the bar start is the position in four whose beats carry the most energy under 200 Hz.

Tracking uses the numpy tracker of `ffkit beats` with the tempo asked for as its prior, so it needs only numpy and ffmpeg. Measured on synthetic click beds: tempo agreed with the old librosa check within 0.1 %, levels and loudness to 0.01 dB. On 6 real tracks (2026-11-19) tempo agreed within 0.5 bpm, levels within 0.03 dB and loudness with `ffmpeg ebur128` to 0.1 LU, while the bar start was a beat fraction off on 3 of them; the hit height has another scale (a log-spectral flux scaled to unit spread), so only compare heights between sections of one take, never against a number from another tool. A tracker run on a bed whose real tempo is far from `--bpm` follows the asked tempo and shows a large jitter: read the jitter beside the tempo.

## What a claim is cleared with

Royalty-free tracks are still claimed in Content ID (Pixabay, Jamendo, Incompetech and Uppbeat say so themselves). The record, `music/NAME.licence.json` (schema `ffkit-music-licence/1`), holds what a dispute asks for: provider, page URL, track id, title, artist, licence name, version and URL, the exact credit line, the certificate or AdKey file with its hash, the Content ID flag if known, download time in UTC, file name, SHA-256, format and bit rate, and the videos and platforms the track went into (`ffkit music used RECORD --video NAME --platform P`, the one field edited in place). Keep it with the edit and put the credit line in the video description wherever the licence asks.

- CC BY needs the credit line as the provider prints it. Incompetech prints one on each track page (title, composer, incompetech.com, licence name and link): copy it whole.
- A claim on a CC or free track is answered with the licence page and the record; Incompetech releases a disputed claim in about 72 hours (as its site states, UNTESTED here).
- The YouTube Audio Library, TikTok's Commercial Music Library and Meta's Sound Collection are bound to their own platform: a track from one is not cleared for another, and the record says so under `used_in`.

## What Openverse returns

Openverse aggregates other catalogues, so a licence it reports is re-checked on the source page (`page_url`) before the track goes in; the results file says so. Measured once on 2026-11-12 and on six more queries on 2026-11-19 (English genre and mood words gave Jamendo only; Russian and Spanish words gave nothing), over about 20 anonymous queries of English mood words (upbeat, energetic, corporate, happy pop, motivational): the music category held only Jamendo tracks, 30 to 300 s long, without a bit rate; without the category, Freesound loops and effects with a stated 128 kbps (one preview measured 182 kbps) came in, about a fifth under 15 s. Neither carries tempo or mood fields, so the ear and `music fit` choose. Anonymous use is throttled: a 429 stops the search with the wait time, and it is not retried.
