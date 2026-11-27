# publish

Write and check the upload text of a finished film: YouTube titles and descriptions, YouTube Shorts, Instagram Reel and TikTok captions. Part of the `mozg-video` marketplace. It reads the film through the shared contracts and uploads nothing.

## Status

Version 0.44.2 (0.44.2 has no change of its own; 0.44.1 has no change of its own; 0.44.0 has no change of its own; 0.43.3 has no change of its own; 0.43.2 has no change of its own; 0.43.1 has no change of its own; 0.43.0 has no change of its own; 0.42.6 has no change of its own; 0.42.5 has no change of its own; 0.42.4 has no change of its own; 0.42.3 has no change of its own; 0.42.2 has no change of its own; 0.42.1 has no change of its own; 0.42.0 has no change of its own; 0.41.2 has no change of its own; 0.41.1 has no change of its own; 0.41.0 has no change of its own; 0.40.0 has no change of its own; 0.39.0 has no change of its own; 0.38.1 has no change of its own; 0.38.0 has no change of its own; 0.37.1 has no change of its own; 0.37.0 has no change of its own; 0.36.2 has no change of its own; 0.36.1 has no change of its own; 0.36.0 adds upload-listing 0.2.0 with a declared series, Short tags and category, `--script`, and the `listing-pick` agent; 0.35.0, 0.34.0, 0.33.0, 0.32.0, 0.31.0, 0.30.0, 0.29.0, 0.28.1 and 0.28.0 have no change of their own; 0.27.0 adds LST-016, the call-to-action link in every description and caption of an ad, and grounds a listing in the ad words of the brief; before it, no change of its own since 0.22.1; 0.22.1 had a shared media probe; 0.22.0 had one shared ffmpeg runner); 0.16.0 was the first release of the plugin. The listing skill and its checks started in `dramaturgy` and moved here as they were; LST-015 is new. Every platform figure in the rules is vendor documentation that was not re-read when it was written, so each stays UNTESTED, and so does how well the judge agrees with a person on a misleading title.

| Part                                                                                             | State                                             |
| ------------------------------------------------------------------------------------------------ | ------------------------------------------------- |
| Manifest, `bin/pubkit`, `pubkit --version`                                                       | Built                                             |
| Contract copies (`data/contracts/`): `upload-listing`, `production-package`, `assembly-manifest` | Built, kept by `tools/sync_contracts.py`          |
| Rules LST-001 to LST-014 and LST-016 (`pubkit rules list`, `show`) and `pubkit listing check`    | Built, scripted                                   |
| `pubkit listing targets`, `view`, `facts`                                                        | Built                                             |
| LST-015, the judged promise check: `pubkit listing sheet` and `gate`, the `listing-judge` agent  | Built; its agreement with a person UNTESTED       |
| The `listing-pick` agent: one order of a pair of candidate texts                                 | Built; its agreement with a person UNTESTED       |
| Skill `publish-listing` and its evals (`evals/`)                                                 | Built; the evals cost model calls and run by hand |

## Install

```bash
claude plugin install publish@mozg-video
```

The plugin has no hooks and makes no network or paid call. It needs Python 3.11 or newer; `ffprobe` is used to measure delivered cuts.

## How it works

The `publish-listing` skill writes `<film>/delivery/listing.json` (the `upload-listing` contract) from the facts of the film's production package: every sentence of a text is held to the id of a beat, fact, narration line or shot. `pubkit listing check` lints it against each platform's limits and the film, and a fresh `listing-judge` subagent reads what a script cannot: whether a title, description or caption promises a twist, a death, a genre or stakes that the film lacks (LST-015). `pubkit listing view` renders `listing.md` to copy from.

```bash
pubkit listing targets --film <film>
pubkit listing check <film>/delivery/listing.json --package <package> --film <film>
pubkit listing sheet <film>/delivery/listing.json --package <package> --out <round>
pubkit listing gate <film>/delivery/listing.json <answer.json> --out <round>/kept.json
pubkit listing view <film>/delivery/listing.json --out <film>/delivery/listing.md
```

## Sharing with the other plugins

Plugins never import each other. `pubkit` carries its own copies of the code it needs, and the only things shared are the schemas in `contracts/`, which `tools/sync_contracts.py` copies into `data/contracts/`: `upload-listing` (owned here), `production-package` and `assembly-manifest` (read).
