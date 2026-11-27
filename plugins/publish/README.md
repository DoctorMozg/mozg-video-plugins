![publish](../../docs/images/banner-publish.jpg)

# publish

Writes and checks the upload text of a finished film: YouTube titles and descriptions, YouTube Shorts, Instagram Reel and TikTok captions. It reads the film through the shared contracts and uploads nothing. Part of the `mozg-video` marketplace. The package and command line are `pubkit`.

Version 0.46.0. The skill, the scripted checks and the two reviewing agents are built. Every platform figure in the rules is vendor documentation that was not re-read when it was written, so each stays UNTESTED, and so does how well the judge agrees with a person on a misleading title. History is in [CHANGELOG.md](CHANGELOG.md).

## Requirements

- Python 3.11 or newer.
- `ffprobe` on `PATH`, used to measure delivered cuts.

The plugin has no hooks and makes no network or paid call.

## Install

```bash
claude plugin marketplace add DoctorMozg/mozg-video-plugins
claude plugin install publish@mozg-video --scope project
```

Scopes, the bundle and updating are in [docs/getting-started.md](../../docs/getting-started.md).

## Skills

| Skill             | What it does                                                                                                                                                                                 | When it loads                                                              |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `publish-listing` | Writes `<film>/delivery/listing.json` from the facts of the film's production package, checks it with `pubkit`, has a judge read what a script cannot, and renders `listing.md` to copy from | 'write the video description', 'caption this for Reels', 'title the Short' |

Two agents belong to the skill. `listing-judge` reads a listing in a fresh context and answers LST-015. `listing-pick` orders one pair of candidate texts. Neither agrees with a person by any measure yet (UNTESTED).

## How it works

Each sentence of a text is tied to the id of a beat, fact, narration line or shot in the production package. `pubkit listing check` lints the listing against each platform's limits and against the film. A fresh `listing-judge` subagent then reads what a script can't: whether a title, description or caption promises a twist, a death, a genre or stakes that the film lacks (LST-015). `pubkit listing view` renders `listing.md`.

```bash
pubkit listing targets --film <film>
pubkit listing check <film>/delivery/listing.json --package <package> --film <film>
pubkit listing sheet <film>/delivery/listing.json --package <package> --out <round>
pubkit listing gate <film>/delivery/listing.json <answer.json> --out <round>/kept.json
pubkit listing view <film>/delivery/listing.json --out <film>/delivery/listing.md
```

Exit status of every command: 0 nothing failed, 1 a check failed (with `--strict`, a warning too), 2 the command could not run.

## Commands

| Command                                                                                                                     | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| --------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `listing targets [--film DIR] [--video FILE] [--cut MANIFEST] [--json]`                                                     | Names the targets that get text. A landscape cut, or one longer than a Short, calls for a YouTube video. A vertical cut within that length calls for a YouTube Short. A vertical cut also calls for an Instagram Reel and a TikTok. A target no cut calls for gets no text. `--film` reads the `.mp4` cuts of the film's delivery folder, `--video` measures a file with ffprobe, `--cut` reads a bound assembly manifest and also gives the start of each scene |
| `listing facts PACKAGE [--script FILE]`                                                                                     | Prints what a text may rest on: the brief's words, each beat, fact, narration line, scene and shot behind its id, then the script with numbered lines. `--script` replaces the script the package names, for a translation                                                                                                                                                                                                                                       |
| `listing check LISTING [--package F] [--earlier F ...] [--script F] [--film DIR] [--video F] [--cut M] [--strict] [--json]` | Runs the scripted rules. `--package` grounds numbers and names in the film's words. A cut, video or film folder holds the targets and chapter starts to the delivered cut. `--earlier` compares the listings of earlier episodes, oldest first. A check without its data is skipped and says why                                                                                                                                                                 |
| `listing sheet LISTING --package F --out DIR [--script F]`                                                                  | Writes the round folder a judge reads: `listing.txt` (each title, description and caption under its path), `film.txt` (the facts) and `rules.md` (the rules the judge reads, now LST-015)                                                                                                                                                                                                                                                                        |
| `listing gate LISTING ANSWER --out FILE`                                                                                    | Holds the judge's answer to the listing. A finding is kept when its rule is read in the round, its severity is within the tier's ceiling, its path is a title, description or caption, and a double-quoted part of its quote stands in the text there. Exit 1 when a finding was withdrawn, a rule is unjudged or the answer is wrong                                                                                                                            |
| `listing view LISTING [--out FILE]`                                                                                         | Shows a listing as Markdown with each target's text in a fence, then the sources, search words and rejected candidates. `--out` replaces a file only when an earlier run generated it (its first line says so) and exits 3 otherwise                                                                                                                                                                                                                             |
| `rules list`                                                                                                                | Lists every rule with its tier and check                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `rules show LST-NNN`                                                                                                        | Shows one rule with its evidence                                                                                                                                                                                                                                                                                                                                                                                                                                 |

## Rules

`pubkit rules list` prints them. A structural invariant has no override, a craft default can be waived, and a reviewed invariant is judged by the agent.

| Rule           | Tier               | Holds that                                                                                               |
| -------------- | ------------------ | -------------------------------------------------------------------------------------------------------- |
| LST-001 to 004 | structural         | Title, description (in bytes), tags and caption stay within each platform's limit                        |
| LST-005        | structural         | Hashtags sit in the text they are read from and within the count each platform shows                     |
| LST-006        | structural         | Chapters of a long video start at zero, ascend, last the platform minimum and start where a scene starts |
| LST-007        | structural         | Text exists for the targets the delivered cuts call for and for no other                                 |
| LST-008        | structural         | The label of generated content is set on every target                                                    |
| LST-009 to 011 | craft default      | No engagement bait, no marks of machine writing, no clickbait or hype the film does not say              |
| LST-012        | craft default      | Every number and name is one the production package holds                                                |
| LST-013        | craft default      | A Cyrillic text holds no stray Latin word                                                                |
| LST-014        | craft default      | An episode's text differs from earlier episodes' beyond a shared template                                |
| LST-015        | reviewed invariant | Every title and caption promises only what the film has. Keeping the ending back is allowed              |
| LST-016        | craft default      | When an ad's brief gives a call to action with a link, every description and caption carries that link   |

## Sharing with the other plugins

Plugins never import each other, so `pubkit` carries its own copies of the code it needs. The only shared files are the schemas in `contracts/`, which `tools/sync_contracts.py` copies into `data/contracts/`: `upload-listing` (owned here), `production-package` and `assembly-manifest` (read).

Back to the [root README](../../README.md) and the [docs](../../docs/README.md).
