# After dvr-conform apply: report, exit statuses, failures

<!-- toc:start -->

## Contents

- What apply does, in order
- Exit statuses
- Telling the three meanings of exit 1 apart
- The report
- After a success
- Looking at inserts
- After a failure
- Leftovers for the user
- Not covered

<!-- toc:end -->

Provenance: `dvr-conform apply` ran against a live Resolve once (2026-11-05), on 11 pictures and one stem with no insert, caption or marker, and a range of a video's sound appended alone was measured in the sandbox the same day. The plugin's README says so, and the report names what is left in its own `untested` list. This file is read from `<plugin>/src/dvrkit/conform_apply.py`, `conform_build.py`, `conform_audit.py`, `conform_report.py`, `conform_cli.py` and `stage.py` on 2026-10-21 and checked offline against the plugin's fakes (`tests/test_conform_cli.py`, `test_conform_apply_run.py`, `test_conform_apply.py`: 183 passed on 2026-10-21). Inserts (a picture alone on V2 and up, A1 cut under an insert that plays instead, the sound an insert adds on a lane) were added on 2026-10-31 and checked the same way, offline, in `tests/test_conform_build_inserts.py`, `test_conform_sound.py`, `test_conform_audit.py` and `test_conform_apply_inserts.py`. Audio track subtypes, the scaling of off-size takes and muted takes were added on 2026-11-02, offline tests only. Every other effect on Resolve named below is therefore UNTESTED live, and so is each exit status except the ones the offline tests cover. `<plugin>` is the plugin root as `SKILL.md` expands it in the Run order.

## What apply does, in order

1. Loads the plan, hashes its bytes, and refuses a blocked plan, a plan that places no picture and a plan that needs more than 32 audio tracks or more than 32 video tracks, and a plan with an audio track whose files share no channel layout (`track_channels`). Nothing has been touched (exit 1).
1. Settles the targets: the work folder exists (default: the plan's folder), and the report file, plus the SRT when the plan has captions, does not exist yet. 'apply never overwrites' (exit 2).
1. Re-hashes every media file the plan lists: size, then sha256. A file that is gone, another size or other content ends the run with 'plan again' (exit 1).
1. Connects to Resolve for `--project` without opening it. Another open project ends the run (exit 2). A dialog watcher runs from here (exit 86).
1. Opens the Edit page and checks that the timeline name `dvr RUN conform` is free (timeline-duplicate-name-dialog). Creates the bin `dvr RUN`; a bin that exists ends the run with 'pick a new run name' (exit 2). From here on every failure is parked, never deleted.
1. Imports each file as a plain path string into the bin, once per file. It checks the clip Type, that a picture with sound did not come in as `Video` only (the AAC symptom), and that Resolve counts at least the frames the plan reads. A frame rate that Resolve reads differently is only the warning `clip_rate_differs`.
1. Creates the empty timeline and sets `useCustomSettings`, width, height, frame rate and the scaling of off-size takes (`timelineInputResMismatchBehavior`, from the plan's fit) in that order, reading back the size, the rate and the scaling. A plan made before the fit sets no scaling. A project whose first timeline fixed another rate refuses the rate (timeline-frame-rate-fixed): 'plan again at the rate the project uses'. Makes the new timeline the current one.
1. Adds audio tracks, each with the subtype of its files' channel layout (mono or stereo) read back by `GetTrackSubType` (another reading ends the run: its clips would not play in their own layout), and, for inserts, video tracks from V2 up (a track that does not come ends the run), puts the captions in first as an SRT on the empty timeline (timeline-srt-needs-empty-timeline; a failure here is only the warning `captions_not_placed`), then the pictures at their record frames in chunks of 50 (timeline-append-fifty-pictures-per-call, UNTESTED), then the inserts the same way, each as a picture alone on its track (timeline-append-picture-only-upper-track, UNTESTED), then every stem alone, a bed once for each run of its scenes, with a read-back of its start, length and source start (timeline frames, end exclusive: timeline-append-audio-range-unit) and its gain, then the markers (a refusal is the warning `marker_refused`). Where an insert plays instead of the sound under it, the pictures it covers go on V1 alone and their sound goes on A1 in audio-only pieces around the sound of the insert; every piece, and the sound an insert adds on its own lane, is read back for start and length right after its append (timeline frames, end exclusive, in sync with the picture: timeline-append-video-sound-range). A muted take goes the same way: its picture on V1 alone and its sound on A1 as an item of its own, switched off with `SetClipEnabled(False)`; an item that does not read back as switched off ends the run (UNTESTED live).
1. Audits the timeline against the plan, saves the project, audits again (timeline-append-errored-chunk-lost-on-save, UNTESTED). Pictures, sound, the fit and the file each clip plays are failures; captions, markers, dissolves and the length of the timeline are warnings.
1. Writes the report. A failure after the bin exists renames the timeline to `dvr RUN conform (failed HHMMSS)` (UTC) and still writes the report.

A gap is not a clip: the picture of a gap is an empty stretch of V1 with a Red marker on it, and the audit expects nothing there (picture_unexpected would fail). How such a stretch renders is UNTESTED here; `resolve-verify` looks at a frame. A gap that closes the cut holds no clip, so only a stem or a caption can keep the timeline open to its planned end: the timeline is expected to stop at its last item, shorter than the plan's total (UNTESTED live). The audit then warns `timeline_length` and names the gap; ask the user whether a black tail is wanted (`resolve-timeline`).

## Exit statuses

| Exit | Means                                                                           | Resolve changed                                                                                                      | Report               | Do                                                                             |
| ---- | ------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- | -------------------- | ------------------------------------------------------------------------------ |
| 0    | built: the audit after the save found no failure                                | a bin and a timeline                                                                                                 | written              | quote the report; polish                                                       |
| 1    | refused before Resolve, or the build failed, or the report could not be written | see the next section                                                                                                 | see the next section | tell the cases apart first                                                     |
| 2    | could not run                                                                   | nothing is built: the Edit page may be showing and, if the new bin could not be opened, an empty bin `dvr RUN` stays | none                 | fix the cause and run again; a taken bin or timeline name needs a new run name |
| 86   | a dialog stayed open in Resolve                                                 | maybe: a half-built timeline in bin `dvr RUN`                                                                        | none                 | the user dismisses the dialog; look; a new run name                            |
| 130  | interrupted                                                                     | maybe: the bin and its timeline stay                                                                                 | none                 | look; a new run name                                                           |

Exit 2 causes, all before the build starts: another open project, a missing work folder, an existing report or SRT, a bad run name (1 to 12 lowercase letters and digits), a timeline or bin name already taken, an unreadable plan. The model never opens or switches a project to satisfy `--project`: it asks the user.

## Telling the three meanings of exit 1 apart

| Signal      | Refused before Resolve                                                                                                                   | Build failed                                                                              | Built, report not written                                                                           |
| ----------- | ---------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| stderr      | `dvr-conform: ... so nothing was changed: ...` (blocked plan) or `... not as they were planned, so nothing was changed: ...; plan again` | `dvr-conform: report written to ...`                                                      | `dvr-conform: the report could not be written to ...: <reason>`                                     |
| stdout      | empty                                                                                                                                    | `dvr-conform apply: failed`, then the timeline line, the `placed:` line and every finding | `dvr-conform apply: built` and the same lines                                                       |
| Report file | none                                                                                                                                     | `status: failed`, `timeline.parked_as` set                                                | none                                                                                                |
| Next        | remake the plan (`reading-the-plan.md`)                                                                                                  | 'After a failure'                                                                         | the stdout page is the only record: copy it into a new file, tell the user, and apply nothing again |

## The report

`<plan stem>.<run>.conform_report.json` beside the plan (in the film's `resolve/` folder when the plan was made there), or in `--work-dir`, JSON, `conform_report_version` 3 (version 2 has no `items`, version 1 no insert counts). The stdout page is its short form.

| Field                   | Holds                                                                                                                        | Check                                                                                                                |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `status`                | `built` or `failed`                                                                                                          | `built` only when the audit after the save found no failure                                                          |
| `plan`                  | `path` and `sha256` of the plan that ran                                                                                     | equals the `sha256sum` quoted at approval                                                                            |
| `project`, `run`, `bin` | the project changed, the run name, `dvr RUN`                                                                                 | the project is the one the user named                                                                                |
| `timeline`              | `name`, `parked_as`, `start_frame`, `fps`, `width`, `height`; null when none was made                                        | `fps`, `width`, `height` equal the plan's `project`                                                                  |
| `counts`                | `pictures`, `gaps`, `inserts`, `inserts_left_out`, `stems`, `captions`, `markers_placed`, `markers_refused`                  | pictures, gaps and inserts equal the page of the approved plan; a failed run counts what it placed before it stopped |
| `items`                 | each clip at its planned place, by labels such as `V2@24:i01`: `kind`, `track`, `start_frame`, `owner`, `role`, `resolve_id` | `resolve_id` is a hint (UNTESTED): find a clip by its place                                                          |
| `findings`              | `level` (warn or fail), `code`, `path` (a JSON Pointer), `message`                                                           | quote every one                                                                                                      |
| `untested`              | what the command has never done on a real Resolve                                                                            | quote once, in the user's report                                                                                     |

Finding codes the apply adds: `build_failed` (the first answer of Resolve that was not what the plan needs, with the step named), `picture_missing`, `picture_unexpected`, `picture_length`, `picture_source`, `video_track_count`, `picture_unreadable`, `insert_missing`, `insert_length`, `insert_source`, `insert_unexpected`, `audio_mismatch` (a muted take that does not read switched off included), `fit_differs` (the scaling read after the save is not the plan's fit), `media_identity` (a clip plays another file than the plan names; how Resolve spells an imported path is UNTESTED) (all failures), `caption_count`, `caption_start`, `marker_missing`, `marker_differs`, `captions_not_placed`, `marker_refused`, `clip_rate_differs`, `park_failed`, `items_unread` (the timeline could not be read for `items`, so the map is empty), `timeline_length` (the end frame is not the plan's total; a closing gap is named), `media_unread` (Resolve names no file for a clip, so its file is unchecked), `dissolve_missing`, `dissolve_span` and `dissolve_unexpected` (warnings: a dissolve the plan asks for is not on V1, spans other frames, or V1 holds one the plan lacks). The plan's own warnings are not repeated.

## After a success

1. Quote the stdout page and the report path. Compare `counts` with the approved page and `plan.sha256` with the quoted hash.
1. The audit proves structure: one video track and one more for each stack of overlapping inserts, every picture and every insert at its record frame with its length and source start, sound items on the right tracks (A1 in pieces under an insert that plays instead, a lane for the sound an insert adds), captions and markers near their frames, each planned dissolve over its frames, a muted take switched off, the scaling of the fit, the file each clip plays and the end frame. It does not prove that the sound is audible, how an off-size take looks once scaled (`open-decisions.md`), colour, or that a gap renders black.
1. Tell the user which warnings stand and that the timeline is `dvr RUN conform` in bin `dvr RUN`, a new item beside their work; nothing else in the project was edited.
1. Polish with the sibling skills, each after a fresh `dvr-backup`: dissolves and trims `resolve-timeline`, levels `resolve-audio`, grade `resolve-colour`, styled captions `resolve-captions`. The master is `resolve-render`; its file is proven there and by `resolve-verify`.
1. Levels come from `dvr-mix` (`resolve-audio`), not from the conform, which sets only the gain a stem has in the plan. `dvr-mix plan --plan PLAN` with a `--target GROUP=LUFS` per group to level (`takes` or a stem kind) and, asked, `--fades suggested` shows the gains and fades; `dvr-mix apply` with the same options, `--project NAME` and `--timeline 'dvr RUN conform'` sets them with a read-back, saves, audits the sound tracks again and writes `mix.json` beside the plan. It needs a fresh `dvr-backup` and refuses while a planned sound item is missing or switched off where the plan plays it (UNTESTED live). `dvr-render run --plan PLAN` then compares the master with that mix.

## Looking at inserts

Only when `counts.inserts` is not 0. The audit proves that each insert sits on its track at its frame with its length and source start, and that A1 and the insert lanes hold what the plan says. It does not prove that an insert covers the picture beneath it, so open V2 and up and look at a frame inside each insert and at the frame before it (`resolve-verify`). Then listen at three places: where an insert plays instead (the gap in A1 holds the insert's own sound, or silence if its file has none, with the voices of the shots on both sides intact), where it adds sound (the lane beside A1), and where it only lies over a picture (the sound under it must go on unbroken). Stems on A2 and above are not cut under an insert that plays instead. Of the two Resolve behaviours this rests on, a range of a video's sound appended alone was measured in the sandbox (timeline frames, end exclusive, in sync); a picture alone on an upper track over a filled V1 was never run live.

## After a failure

Never retry blindly. A second `apply` on the same plan under a new run name imports every clip again and can add a second half-built set beside the first.

1. Read the stdout page and the report `findings`: the `build_failed` message names the step and what Resolve answered. The first fail is the cause; later ones follow from it.
1. State what is in Resolve now: the bin `dvr RUN` with the imported clips, the parked timeline `dvr RUN conform (failed HHMMSS)` (or `park_failed`: 'remove it by hand'), nothing else. The backup taken before `apply` is the way back for the whole project, and the user restores it.
1. Park the plan: change nothing in the manifest, the plan or the prepared folder, and ask the user. The next attempt starts from the cause: a rate the project fixed, a name that is taken, a dialog, a file Resolve cannot read.
1. A new attempt takes a new run name (`r2`), a fresh `dvr-backup`, and a plan made again if any input changed. The old bin and the parked timeline stay until the user removes them.
1. After exit 86, ask the user to dismiss the dialog, run `dvr-doctor status` once, and look at the bin before anything else (`resolve-python`). After a crash of Resolve the only way back is `dvr-doctor recover --project NAME` (`resolve-python`). The run name is spent in both cases.

## Leftovers for the user

List each with its place; the model deletes none of them (`Delete*` is denied, and files that the project references are not removed by anyone but the user).

- In Resolve: the bin `dvr RUN` and its clips, the timeline `dvr RUN conform` or its parked twin, any `Ready` leftovers of a later render.
- On disk: the plan files, the report, the SRT, the manifests, the prepared folder, the backups. For a film with a folder most of these sit in its `resolve/` folder; the backups stay in the backup folder.
- The prepared folder is the media of the timeline: the plan lists the prepared copies, not the originals (MEASURED in the plan JSON on 2026-10-21). It must be a durable folder (the user named it, or it is `resolve/prepared` of the film), and moving it later is a relink (`resolve-media-pool`).

## Not covered

- Which Resolve behaviours the build leans on without a measurement: the `untested` list of the report, the entries marked UNTESTED in `references/traps.md`, and `open-decisions.md`.
- A new attempt of one shot in an existing timeline: the chain swaps no clip. A new take is a new bind, prepare and timeline (`open-decisions.md`). Among takes whose review passed, the new bind follows the file the ledger marks `kept`, so a user who keeps an older take gets it back without naming the attempt; a skeleton's own kept attempt still comes first (`chain-and-approvals.md`). Where that kept take beats newer passed ones, bind logs a warning that names them: a keep from an earlier round outranks every later pass until `falkit review --keep` names a newer take.
- A J or L cut on a take's own dialogue: `lead_s` and `tail_s` are for beds and voice-over stems only, and a lip-sync stem and A1 never leave the cut (`reading-the-plan.md`, 'Beds, leads and tails'), so a split edit of a take is hand work in `resolve-timeline`.
- Crash recovery and dialogs in general: `resolve-python`.
