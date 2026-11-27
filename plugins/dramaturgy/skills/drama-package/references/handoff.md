# Hand-off: what each consumer expects

<!-- toc:start -->

## Contents

- The chain
- fal-plan
- fal-run
- resolve-entry and resolve-assemble-ai-media
- Decisions that stay with the user
- What now joins

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. Sources: `plugins/fal-media/skills/fal-plan/SKILL.md`, `fal-run/SKILL.md`, `plugins/davinci-resolve/skills/resolve-entry/SKILL.md`, `resolve-assemble-ai-media/SKILL.md` and its `references/open-decisions.md`, read on 2026-10-25 (the Resolve ones again on 2026-10-29); the last section rests on the README and CHANGELOG of the `davinci-resolve` plugin and on the chain tests under `tests/chain` of the repository. This skill calls none of those skills' paid or Resolve-side tools; it names them in the hand-over and says what they will ask.

## The chain

```text
dramakit package export
  |
  +-- plan.json ------> fal-plan -----------> fal-run ----------> takes + ledger export --+
  |                     check, price,         one layer at                                |
  |                     make files ready,     a time, fetch,                              |
  |                     user: go/change/cut   verify                                      |
  |                                                                                       v
  +-- manifest.json (skeleton) --> resolve-entry ---------------------------------------> resolve-assemble-ai-media
                                                                                          bind skeleton + takes + ledger,
                                                                                          probe, plan, approval, apply once

ledger export --> dramakit takes observe / takes fit --> proposals at the takes gate --> yes: package edit, export r2
```

Two files, two chains that meet in `dvr-manifest bind`. They meet on ids: a shot request carries `links.shot_id`, a speech request `links.narration_id` and a music request `links.cue_id`, and the manifest row or stem has the same id. The ids of the package stay as they are across revisions.

## fal-plan

Expects a `plan.json` that fits the generation-plan contract, written by hand or exported by `dramakit package export`: both are "checked the same way". Its steps: `falkit plan check` until `ok`; a hand check of what the tool cannot see (reference counts against the endpoint limits, a reference-to-video request with no reference, `sync_mode`, an `@` inside a sentence); `falkit estimate --plan` and `falkit budget show`, both quoted; the plan shown, then a stop for the user's answer, go, change or cut.

What this skill passes with the path of the plan, in the hand-over:

- Every `@tail:` and `@file:` form with its request id (`grep -n '@tail:\|@file:' <plan>`) and the note that `falkit plan check` prints for them: the plan uploads local media, anyone who has the address of an upload can download it, and fal documents no expiry for a prepared upload. A `@file:` is a local file that goes out as a public upload, and the user is asked first when it shows a face or a voice. A `@tail:` is the end of a clip that does not exist yet. `falkit media prepare <plan> --step <id>` makes the files of one request ready once the clip it cuts from is fetched, and prints the two steps that put each up (2026-10-29: `--help` reads exit 0 when every file is up, 75 when files wait for an upload, 1 on a problem). Run on the fresh harbour plan it stopped for `s03` (its clip is not fetched yet) and found nothing to prepare for `s01`; the upload steps themselves are UNTESTED here.
- That the plan holds no price. `est_usd` is not written; the figures are `falkit estimate --plan` and the budget is the user's (`fal-init`).
- That `priority` is set from `criticality` (`must` 1, `should` 2, `may` 3, plates 1). `fal-plan` layers a plan its own way (plates 1, one probe shot 2, the rest 3) and may change these values before it asks; `priority` only orders what is ready.
- That the ids are the ids of the package. A request renamed there no longer joins its manifest row or stem.
- That the video requests carry `joins` (`references/exports.md`, 'The joints between takes'): each names the request of the other take by its id, so a request that is cut from the plan or renamed leaves the joint with no other side, and the pair is not judged.
- That the plan is generation-plan 0.15.0, which a `falkit` of an earlier release refuses by its version, as it refuses a kind or a field it does not know. The video request of a key shot carries its `key`, for which `falkit` makes two candidate takes by default, one take more each, unless `falkit plan candidates PLAN --n 1`. A generated location bed is a request of kind `sound` (`links.cue_id`, `out` `media/audio/ambience`), which `falkit` prices at one flat price a call and refuses over the 190 s that one call makes. A take names in `shows.people[]` who `speaks` in it and the `voice` each person speaks with, the `@ref:` of the speech request of their first line, which the take then waits for in `depends_on`; `falkit measure sound` reads whose mouth to follow from them, and with `--speaker` whose voice line to compare.
- The `must` shots, the lip-sync shots and every `left out` line of the export, as shown at the gate.

This skill does not edit the plan. After the hand-off the plan belongs to `fal-plan` and to the ledger of what ran. A new revision of the package is a new plan in a new folder, and nothing is merged into the old one (`references/gate-and-run.md`, 'Revision runs').

## fal-run

Expects a plan that is checked, priced and approved by the user. It submits one layer at a time, polls, fetches with `falkit fetch` (a result counts once it prints `verified`), and ends with `falkit ledger export --plan PLAN --out FILE`, which goes with the takes folder to `resolve-assemble-ai-media`. From fal-media 0.11.0 it also judges each joint of the plan as a pair (`falkit judge pair PLAN --join ID`) once both takes of the joint have passed their own judge; a fault goes to the later take unless the earlier one broke its own plan, and the redraw takes the carried words into its prompt. A pair with no redraw left is the user's call. Nothing in it is started from here: it follows `fal-plan` and the user's go. The same ledger export comes back to this skill, which holds the kept takes against the package and proposes edits (`references/gate-and-run.md`, 'When the takes come back').

## resolve-entry and resolve-assemble-ai-media

`resolve-entry` loads before any other Resolve skill. Its first step is the gate `dvr-doctor status`, which needs a running Resolve Studio; the open project must be the one the user named, character for character; then it routes by intent. A request to write a script, a shot list or a package is routed back to this plugin.

`resolve-assemble-ai-media` expects:

| Input             | Value from this plugin                                                                                                       |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `--skeleton FILE` | `manifest.json`: shots with status `planned`, stems and cues riding in it                                                    |
| `--folder DIR`    | the takes, named by shot id (`s01.mp4`; attempt 2 `s01_a2.mp4`); footage clips are found by their `clip_id` as the file stem |
| `--ledger FILE`   | the export of `falkit ledger export` (from `fal-run`); absent when nothing was generated                                     |
| `--out FILE`      | a new manifest file; bind never overwrites                                                                                   |
| a project         | the one Resolve project the user names, character for character                                                              |

The skeleton is assembly-manifest 1.3.0. A key shot carries its `key`, and a take made against the song carries `song_sync`. A bed stem names the scenes of its place that it plays under (`bed_for`) and no shot, a stem may start before its place (`lead_s`) or play on past it (`tail_s`), a `sync_sfx` shot keeps the sound of its take, and `project.vocal_stem` carries the voice of the song alone when the brief has one. `dvr-manifest` reads the minor it pins and every earlier one, so a Resolve plugin that pins 1.2 or earlier refuses this skeleton and the one of the same release is needed.

After bind, `dvr-manifest check FILE --files` must exit 0. A package that generates nothing (footage only) goes to bind with the manifest and the clip folder, without a ledger.

## Decisions that stay with the user

The gate message names these so that none arrives as a surprise. This skill settles none of them, and neither does the Resolve skill.

- **Timeline rate.** The skeleton states `timeline_fps` and `fps_reason` (the generator's rate for generated shots, the camera's for footage). The chain asks whether the cut is 24 or 30; a project fixes its rate with its first timeline, and the conform places a clip only when its rate is within 0.01 fps of `timeline_fps` (measured by `resolve-assemble-ai-media`), so the value is never edited here to make a plan pass.
- **Off-size takes and colour tags.** Asked at bind and probe.
- **Stills and titles.** `dvr-prepare` (davinci-resolve 0.10.0) loops the picture of a `still` shot into a clip of its planned length and draws a card for a `title` shot without a picture from its title cues (DejaVu Sans Bold, warm white on black); the conform places both from the prepare report, and without one a still stays a gap. Whether the fixed look of the card fits is the user's call; another look is a picture or a clip made outside the chain. How Resolve reads the made clips is UNTESTED.
- **`criticality` and `fallback`.** A `must` shot without a usable picture blocks the plan; `should` and `may` act alike. `fallback` `black` makes a gap and `skip` removes the shot; `hold` shows a freeze of the last frame before the shot and `title` the card of its title cues, both made by `dvr-prepare`, else black with `fallback_unavailable`. A `must` shot gets no stand-in. The Resolve skill never lowers `criticality` or changes `fallback` to make a plan pass, and neither does this one.
- **Ducking.** The higher `duck_priority` is on top, and the export numbers every voice stem one above the cues. Resolve's scripting API has no ducking, so `dvr-prepare` bakes a copy of each stem that dips, 8 dB down under a stem of a higher number and under an `own` or `duck` insert, and the conform plays the copy where its dips match the plan. The take's own sound on A1 is never lowered and lowers nothing. Other levels are `resolve-audio` work, and the dip on a real film is UNTESTED.
- **Regeneration.** A refused or missing shot is never regenerated by the assembly. A new take is a new bind, a new plan and a new run name.

## What now joins

Two gaps listed here on 2026-10-25 and 2026-10-28 are closed. Read on 2026-10-29 from the README and CHANGELOG of the `davinci-resolve` plugin and pinned by the chain tests under `tests/chain`, which export the contract examples and small pieces with `dramakit`, check them with `falkit` and `dvr-manifest`, bind a ledger and plan the conform with `dvr-conform plan` on small generated files. Resolve itself is never called there, so `dvr-conform apply` and everything after it stay UNTESTED. A skill text that outlives a change of those tools is stale, and the date says when it was true.

1. **Generated sound reaches the manifest.** `dvr-manifest bind` joins a ledger entry to the stem it names, `links.narration_id` to a `voice` stem and `links.cue_id` to a `music`, `sfx` or `ambience` stem, picks the take as it does for a shot and fills `status`, `file`, `sha256` and `duration_s`. A speech result that names no line of the skeleton joins no stem.
1. **A lip-sync line is the sound of its clip.** The exporter writes a lip-sync line as a `voice` stem with `lip_sync: true` on its `speech_lipsync` shot, and the video request takes the speech request as `audio_urls` (`@ref:<narration id>`). In `dvr-conform plan` that stem is the speech the clip carries: it gets no track and no finding. The same voice without the mark is a second voice over the clip and blocks the plan (`voice_over_lipsync`); a `lip_sync` mark on any other stem fails `lip_sync_contradiction`.
1. **Supplied sound and the song.** A library or user cue with a file, and the song of a music video, arrive as stems with `status: ok`, `file` and `sha256`; bind keeps them as the exporter wrote them, and the conform places the song on a music track for its whole length.
1. **The ledger comes back to the package** (dramaturgy 0.11.0, 2026-11-04). `dramakit takes observe` and `takes fit` read the export of generation-ledger 0.9.0 and refuse a 0.3.0, 0.4.0 or 0.5.0 one with its version and the one wanted named, so a `falkit` of an earlier release, which writes 0.5.0, is updated first: what each kept take shows at the out point of its window, the stretches of it that may be cut and, for a `sync_sfx` shot, the impact onsets that its `event_s` is held against. They propose a start state, a carried sentence, a retake, a window or a new `event_s`, and `dramakit review page --observed` shows the proposals. An accepted one is a package edit and a new export, after which `falkit plan adopt` keeps the passed takes. Run on one real film: 64 takes of the first film were adopted on 2026-11-01, and a dry run on 2026-11-19 read the exports r5 and r6 of a second film without error; a moved take file is UNTESTED.
1. **A notice that reads wrong on purpose.** The plan's `left out` lines for library and user sound say that no request is made, though a stem reaches the manifest: they speak of the plan, and the gate message prints them as they are.
1. **The measures of a song come from the Resolve side.** `ffkit beats SONG --out BEATS` (ffmpeg-render) measures the beats, and `dvr-analyze-music SONG --vocals --beats BEATS --out FILE` writes them with the voice map as a song-analysis 0.2.0 file, and `dramakit brief song PACKAGE --analysis FILE` prints from it the `vocal_activity` and `downbeats_s` that `drama-brief` writes into `brief.song`, refusing an analysis of another file than `brief.song.file`. This chain runs at the brief, before any export. Run on one music film (beats from beat_this, vocal spans from the stem, read by `dramakit brief song`, 2026-11-19); other songs are UNTESTED.
