# Contracts

The nine schemas and the shared code in `contracts/`, and which plugin owns, writes and reads each. Back to the [documentation index](README.md). The rules for changing a schema are in [contracts/README.md](../contracts/README.md).

Plugins never import each other. They share only files in `contracts/`, and a test enforces it. An installed plugin cannot read outside its own folder, so `tools/sync_contracts.py` copies each shared file into the plugins that use it. `make check` fails on any difference, and a copy is never edited by hand.

```bash
python3 tools/sync_contracts.py           # copy
python3 tools/sync_contracts.py --check   # report drift, write nothing
```

## Schemas

Each schema is `contracts/<name>/schema.json`, with examples beside it. Every document carries `contract_version` (semver), and the schema pins it with `const`. The plugin that owns a contract defines its shape, and writers elsewhere adapt. Additions are minor, removals and renames are major.

| Contract             | Version | Owner           | Document                                                                      | Written by                                     | Read by                                                                             |
| -------------------- | ------- | --------------- | ----------------------------------------------------------------------------- | ---------------------------------------------- | ----------------------------------------------------------------------------------- |
| `production-package` | 0.27.0  | dramaturgy      | the creative package of one video                                             | `dramakit`                                     | `dramakit` (checks and exporters), `pubkit` (the facts of a listing)                |
| `series-bible`       | 0.8.0   | dramaturgy      | the canon of a series, kept between its episodes                              | `dramakit`                                     | `dramakit` (canon checks, export of an episode), `falkit` (the consent of a person) |
| `generation-plan`    | 0.19.0  | fal-media       | ordered generation requests                                                   | `dramakit`, or by hand                         | `falkit`                                                                            |
| `generation-ledger`  | 0.14.0  | fal-media       | plan-scoped export: one entry per submission, files                           | `falkit ledger export`, `animkit takes export` | `dvr-manifest`, `dramakit takes`                                                    |
| `assembly-manifest`  | 1.8.0   | ffmpeg-render   | shots, stems and cues ready for the conform                                   | `dvr-manifest`, `dramakit`                     | `ffkit render`, `dvr-probe`, `dvr-prepare`, `dvr-conform`, `pubkit`                 |
| `review-page`        | 0.12.0  | the suite       | one section of the review page of a film                                      | each plugin, its own section                   | `review/index.html` in the browser                                                  |
| `song-analysis`      | 0.2.0   | davinci-resolve | where the voice sings and the beats fall in a song                            | `ffkit beats`, `dvr-analyze-music --out`       | `dramakit brief song`                                                               |
| `upload-listing`     | 0.2.0   | publish         | the upload text of a film for each target                                     | `publish-listing`                              | `pubkit listing check`                                                              |
| `film-viewing`       | 1.0.0   | ffmpeg-render   | the words heard in a finished film and its picture sheets, for a blind viewer | `ffkit viewing`                                | `dramakit viewer view`                                                              |

Versions are the `contract_version` constants of the schemas at 0.46.0. Owners, writers and readers follow the table in [contracts/README.md](../contracts/README.md). The plugins that receive a copy of each schema come from `contracts/consumers.json`:

| Contract             | Copied into                                         |
| -------------------- | --------------------------------------------------- |
| `production-package` | dramaturgy, publish                                 |
| `series-bible`       | dramaturgy, fal-media                               |
| `generation-plan`    | dramaturgy, fal-media                               |
| `generation-ledger`  | davinci-resolve, dramaturgy                         |
| `assembly-manifest`  | davinci-resolve, dramaturgy, publish, ffmpeg-render |
| `review-page`        | davinci-resolve, dramaturgy                         |
| `song-analysis`      | davinci-resolve, dramaturgy                         |
| `upload-listing`     | publish                                             |
| `film-viewing`       | dramaturgy, ffmpeg-render                           |

A reader accepts the minors it lists and checks an older document as the newest one. An older plugin can still refuse a document that a newer plugin wrote, so the plugins move in lockstep and get updated together. See [Updating](getting-started.md#updating).

## Shared code

Besides the schemas, `contracts/` holds code that several plugins vendor. Each copy goes where `contracts/consumers.json` says.

| Folder            | What it is                                                                                                                       | Copied into                                                                  |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `review-page/`    | the review page: `shell.html`, `review.css`, `review.js`, and `review_page_io.py`, the helper that writes a section and the gate | animation, davinci-resolve, dramaturgy, fal-media (the writers of a section) |
| `mediarun/`       | the runner that starts ffmpeg, ffprobe and other programs with a time limit and typed errors                                     | animation, davinci-resolve, dramaturgy, fal-media, ffmpeg-render, publish    |
| `mediaprobe/`     | the length of a media file as `ffprobe` measures it                                                                              | dramaturgy, publish                                                          |
| `weights/`        | the fetcher that downloads a pinned model into a per-user cache and checks its size and SHA-256                                  | animation, davinci-resolve, ffmpeg-render                                    |
| `pagerender/`     | headless Chrome rendering of pages to frames: `cdp.py`, `graphics.py` and the `ffkit` page scripts                               | ffmpeg-render, animation                                                     |
| `three/`          | the vendored three.js, pinned by `three.json`                                                                                    | animation, dramaturgy                                                        |
| `three-mesh-bvh/` | the vendored three-mesh-bvh, pinned by `three-mesh-bvh.json`                                                                     | animation                                                                    |

The review page schema goes only to the writers that check their section against it (`davinci-resolve`, `dramaturgy`). `falkit` builds its section from typed code, and its tests hold the section to the schema. The sync tool builds `index.html` by writing the stylesheet and the script into `shell.html`.

## The review page

The review page is one HTML file in the film's `review/` folder, opened from disk at every gate. Each plugin writes only its own section, `review/data/<section>.js` (`drama`, `fal` or `resolve`), and the page shows what is there. A data file holds `window.REVIEW_DATA.<section> = <document>;`, because a page opened from disk may load a script but not fetch a JSON file. File paths in a section are relative to `review/`, so the page keeps working when the film folder moves.

How gates use the page is in [safety.md](safety.md#gates-and-the-review-page).

## Changing a contract

1. Edit `contracts/<name>/schema.json` and raise `contract_version`. Writers state the new version in code or read it from the bundled schema, and their tests hold every document they write to it.
1. Run `python3 tools/sync_contracts.py` to copy the schema into the plugins that consume it.
1. Run `make check`. It reports contract drift and runs the chain tests in `tests/chain/`, which pass the shipped examples through the real command lines.

[CONTRIBUTING.md](../CONTRIBUTING.md) has the working rules.
