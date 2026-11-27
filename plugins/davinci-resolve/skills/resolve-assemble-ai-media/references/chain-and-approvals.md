# The assembly chain: order, refusals and approvals

<!-- toc:start -->

## Contents

- The chain at a glance
- Run order
- What each step refuses
- What bind joins
- Rehearsal on the plugin's sample
- Work files in the folder of the film
- Decisions come before prepare
- The steps that touch Resolve
- Who approves what
- Run state
- Not covered

<!-- toc:end -->

Provenance: Resolve Studio 21.1.1.10, Linux. Every tool of the chain except `dvr-conform apply` ran for real on 2026-10-21 against the sample made by `dvr-testmedia dataset ai-batch --scale small` (8 shots of 1 s, 144x256 at 24 fps; ffmpeg and ffprobe 6.1.1, Python 3.11.9), and the exit statuses below are the observed ones. `dvr-conform apply`, `dvr-backup` and `dvr-doctor` connect to Resolve and were never run for this skill: `apply` was read in `src/dvrkit/conform_*.py` and checked offline against the plugin's fakes (`tests/test_conform_cli.py`, `test_conform_apply_run.py`, `test_conform_apply.py`: 183 passed on 2026-10-21). `<plugin>` is the plugin root, as `SKILL.md` expands it; `<plugin>/bin/dvr-conform` is the same command by path. The sample is tiny, so `dvr-prepare plan` warns `size_nonstandard` for 144x256; the conform plan does not, because that is the project size. The sizes that never warn are the project's own size and `STANDARD_SIZES` in `<plugin>/src/dvrkit/probe_rules.py`. The film-folder defaults (Block D) ran for real on 2026-11-01 with the same ffmpeg on the same kind of sample.

Since 2026-11-02 the `dvr-conform plan` rows below no longer read as observed for the `--scale small` sample: its s02 is mono and the other takes are stereo, so the plan is BLOCKED by `track_channels` (A1 plays sound of 1 and 2 channels, even with s02 muted), which is the intended rule (one track takes one channel layout), and since 2026-11-19 a 144x256 project size is also blocked as `timeline_size_unsettable` (Resolve read width 256 after 144 was set). The rows keep what ran on 2026-10-21, before both rules; re-encoding s02 to stereo and a project size of 256 or more lifts both blockers (MEASURED for the stereo s02, 2026-11-19; the size lift is UNTESTED on the whole chain).

## The chain at a glance

| Step       | Tool                                                                      | Touches Resolve        | Writes                                                 | Read-back                                                |
| ---------- | ------------------------------------------------------------------------- | ---------------------- | ------------------------------------------------------ | -------------------------------------------------------- |
| Gate       | `dvr-doctor status`                                                       | reads                  | nothing                                                | the `project` line is the project the user named         |
| Bind       | `dvr-manifest bind`, `check --files`                                      | no                     | a new manifest                                         | summary line and `needs attention` list; `check` exit 0  |
| Probe      | `dvr-probe --manifest`                                                    | no                     | nothing                                                | `fail` and `warn` lines, exit status                     |
| Hear, look | `dvr-transcribe --check`, `dvr-manifest skin`                             | no                     | a manifest copy with `speech` qc records               | each failed line and each skin turn, quoted              |
| Voice      | `dvr-voice`                                                               | no                     | a JSON report                                          | each `voice_drift` line, quoted                          |
| Dry plan   | `dvr-conform plan` without `--prepared`                                   | no                     | a new plan file                                        | READY or BLOCKED page                                    |
| Prepare    | `dvr-prepare plan`, `apply --plan`                                        | no                     | copies and `prepare_report.json` in a new folder       | report counts; `dvr-probe` of the copies                 |
| Plan       | `dvr-conform plan --prepared`, `show`                                     | no                     | a new plan file                                        | READY page; `sha256sum` of the plan                      |
| Backup     | `dvr-backup --label assemble`                                             | yes, saves and exports | a `.drp`                                               | what `dvr-backup` prints, exit 0                         |
| Apply      | `dvr-conform apply`                                                       | yes                    | bin `dvr RUN`, timeline `dvr RUN conform`, report, SRT | exit 0, report `status: built`, counts equal to the plan |
| Polish     | `resolve-timeline`, `resolve-audio`, `resolve-colour`, `resolve-captions` | yes                    | per skill                                              | per skill                                                |
| Master     | `dvr-backup`, then `resolve-render`                                       | yes                    | a ProRes master                                        | `ffprobe` of the file                                    |
| Verify     | `dvr-verify --platform master`, `resolve-verify`                          | no                     | nothing                                                | a Claim, Evidence, Verdict table                         |
| Deliver    | `resolve-deliver`: `dvr-deliver --platform ID`, then `dvr-verify`         | no                     | a platform file                                        | outside this skill                                       |

## Run order

Each line is its own Bash call. The tools sit in `<plugin>/bin` and are called by bare name. Every line except `dvr-doctor status`, the speech and skin checks, `dvr-backup` and `dvr-conform apply` ran on the plugin's sample (below); the sample has no voice line and no face, and the two checks need a model each.

```bash
dvr-doctor status
dvr-manifest bind --skeleton /abs/takes/skeleton.json --folder /abs/takes --ledger /abs/takes/ledger.json --out /abs/work/manifest.json
dvr-manifest check /abs/work/manifest.json --files
dvr-probe --manifest /abs/work/manifest.json
dvr-transcribe --check /abs/work/manifest.json --out /abs/work/manifest_heard.json
dvr-manifest check /abs/work/manifest_heard.json --files
dvr-manifest skin /abs/work/manifest_heard.json
dvr-conform plan --manifest /abs/work/manifest_heard.json --out /abs/work/plan_dry.json
dvr-prepare plan --manifest /abs/work/manifest_heard.json --out /abs/work/prepared
dvr-prepare plan --manifest /abs/work/manifest_heard.json --out /abs/work/prepared --json > /abs/work/prepare_plan.json
dvr-prepare apply --manifest /abs/work/manifest_heard.json --out /abs/work/prepared --plan /abs/work/prepare_plan.json
dvr-conform plan --manifest /abs/work/manifest_heard.json --prepared /abs/work/prepared/prepare_report.json --out /abs/work/plan.json
dvr-conform show --plan /abs/work/plan.json
sha256sum /abs/work/plan.json
dvr-backup --label assemble
dvr-conform apply --plan /abs/work/plan.json --project "NAME" --run r1
dvr-doctor status
```

With a film folder in the manifest, leave `--out` off `dvr-prepare` and `dvr-conform plan`: each prints the path it chose, and the later calls use that path, not a guess ("Work files in the folder of the film").

## What each step refuses

All rows ran on 2026-10-21 (MEASURED) except `apply`, which is read from code and checked offline (UNTESTED on Resolve). Messages are shortened.

| Step                | Refuses                                                                                                                                                                                                                                                                                                                                                                                                             | Exit    |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------- |
| `bind`              | an `--out` that exists ('bind never overwrites a file'); no source ('give at least one of --skeleton, --folder and --ledger'); a bare folder without `--size` ('bind does not guess it')                                                                                                                                                                                                                            | 2       |
| `bind`              | not a refusal: missing and refused shots still exit 0, so `needs attention` is the signal                                                                                                                                                                                                                                                                                                                           | 0       |
| `bind`              | a skeleton that fails the manifest checks, the first finding named: a `take_from` that names no shot, the shot itself, a shot that is not generated or one that takes from another; a window that ends before it starts; an `insert_over` that names no shot or names an insert, an insert that ends after the end of the cut (`insert_beyond_timeline`), an insert that does not join by a cut. Nothing is written | 1       |
| `check --files`     | a hash that differs (`hash_mismatch`), a file that is gone (`file_missing`), a schema failure; without `--files` a changed file passes                                                                                                                                                                                                                                                                              | 1       |
| `dvr-probe`         | a file that cannot be read, a frame count off the plan (`frames_off_plan`, not asked of a shot with a window); warnings pass unless `--strict`                                                                                                                                                                                                                                                                      | 1       |
| `dvr-prepare apply` | an `--out` folder that holds files ('never overwrites a file'); a saved plan that differs in folder or manifest; a source that is gone; a file the rules refuse, such as a silent file of a shot that expects sound (the other files are still prepared and the report is written)                                                                                                                                  | 1       |
| `dvr-prepare`       | `--manifest` together with `--folder`, or no `--out` where no film folder gives one                                                                                                                                                                                                                                                                                                                                 | 2       |
| `dvr-conform plan`  | a blocked plan: the file is still written; stdout holds the page                                                                                                                                                                                                                                                                                                                                                    | 1       |
| `dvr-conform plan`  | an `--out` that exists ('plan never overwrites'); no `--out` and a manifest that names no film folder, or one that is not a folder; a manifest that fails its checks; a `--prepared` that is no report                                                                                                                                                                                                              | 2       |
| `dvr-conform show`  | a blocked plan (the page is still printed)                                                                                                                                                                                                                                                                                                                                                                          | 1       |
| `dvr-conform show`  | a missing plan; a plan edited by hand to say `blocked: false` ('the findings make it true')                                                                                                                                                                                                                                                                                                                         | 2       |
| `dvr-conform apply` | a blocked plan, a plan file whose media changed, no placed picture, more than 32 audio tracks, more than 32 video tracks                                                                                                                                                                                                                                                                                            | 1       |
| `dvr-conform apply` | another open project, a missing work folder, an existing report or SRT, a bin or timeline name already taken, a bad run name                                                                                                                                                                                                                                                                                        | 2       |
| `dvr-conform apply` | a dialog that stays open; an interrupt                                                                                                                                                                                                                                                                                                                                                                              | 86, 130 |

## What bind joins

`dvr-manifest bind` writes a new manifest from a skeleton (`--skeleton`), a folder of takes (`--folder`) and the generation export (`--ledger`), in any mix of the three. Read from `<plugin>/src/dvrkit/manifest_bind*.py` and checked by its offline tests:

- Several exports: `--ledger` once per export, in any order. Bind reads the calls in the order they started (`started_at`; the order given breaks only a tie). A call two exports hold is read from the newer export (`created_at`) and the repeat is listed as `ignored`; attempts at one shot that collide across exports count again in the order they started, each moving only as far as it must, and `sources.ledger_ids` lists each export once, the oldest first.

- QC severities: the manifest knows `fyi`, `issue` and `blocker`. A ledger QC record that says `info` or `note`, `warn` or `warning`, `error` or `fail` is read as `fyi`, `issue` and `blocker`, in that order, and carried with the manifest's word (the log says so); a word outside both sets leaves the record unweighed and uncarried. falkit's judge writes the manifest's words already (critical, major and minor become blocker, issue and fyi); the `warning` of its review page is a level of the page's needs list, not a severity.

- Review and QC: a take whose review says redo, or that a QC blocker holds (open or `will_fix`), is not bound; a take passed under an insert (`under_insert` on its ledger file, from `falkit review --covered-by`) is bound only if the skeleton lays that insert over its shot across the span recorded, else it is held back as `uncovered_fault` (the insert goes on V2 over the fault, the master stays on V1); the newest take whose review passed wins over newer unreviewed ones, unless the ledger marks an older passed file `kept` (the take the user kept): bind then follows that file, and the newer passed takes are listed as passed over. A `kept` file whose review did not pass, or that no longer plays, decides nothing. The QC records of the bound bytes travel into the shot's `qc`.

- Kept window: where the ledger file marks stretches as usable (`usable`, set by `falkit measure window` or by the user), a generated shot keeps the length it plans and bind moves its `in_s` and `out_s` into the stretch that overlaps the planned window most, as near the planned start as the stretch allows; a stretch shorter than the plan gives the shot the whole stretch, and the manifest checker then warns `window_length_differs` and the conform plan `fill_needed`. A file whose `usable` list is empty keeps its window and gets a `no_usable_stretch` warning. A stretch the user typed (source `user`: `falkit review --use`) is the window itself, whole and whatever length the plan gave, so a typed 7 s stretch replaces a planned 1 to 6 s window; a whole take kept with `--no-trim` (source `kept`, generation-ledger 0.10), a stretch the agent named on its own pass (`agent`) and the measured window (`measure`) keep the plan's length inside them, as any other stretch does; the log names the window taken and the note says the user kept it, and the checker then warns `window_length_differs` where the lengths differ. A planned window with no kept stretch behaves as before. `--no-trim` is recorded even where no window was measured. UNTESTED on a live run. A shot that plays another shot's take is not moved. The first second of a take, or its idle last one, is cut by this, never held or slowed to make the time up; the missing seconds are a fill to plan (`falkit plan fill`, or a shot with `fills`), UNTESTED on a live run.

- No take passed: when every take of a generated shot is refused and the ledger marks stretches of a take whose review said redo as usable, bind lists each stretch as a `clean_window` QC record (severity `fyi`, `from_s`, `to_s`, the attempt in the evidence) and lays the longest one, from the newest attempt on a tie, as the shot's window: the shot keeps `status` refused, its file, hash and `attempt` are those of that take, and its note says so. A stretch shorter than the plan is laid whole. `dvr-conform plan` then places that window instead of a gap, whatever the shot's `criticality` and `fallback`, and warns `clean_window_fill`; the review page shows the same warning. Only a window that one `clean_window` record holds is placed, so a plan's own window on a refused shot stays a gap. A passed take always wins, and a shot that plays another shot's take is not filled this way. UNTESTED on a live run.

- Keeping the cut in sync before a fill exists: a kept window shorter than planned moves every later shot earlier, which drifts a cut that is fixed to a song or to a voice. A fill added to the fal plan after the package was exported (`falkit plan fill`) is no shot of the skeleton or of the bound manifest, so add it there: `dvr-manifest fill MANIFEST --after SHOT --seconds S --out NEW [--id ID]` writes a new file with a planned generated shot that has `fills` naming SHOT and runs S seconds (the shortfall `falkit measure window` or the review page names; `--id` is the id of the fal request when it is not `SHOT-fill`). Run it on the skeleton before bind, or on a bound manifest; the shots after the fill move one place later in `order`, nothing else changes, and the new file is checked with the fill in it. `dvr-conform plan` lays black of S seconds for the planned fill with the warning `fill_pending` (never a skip, whatever its `fallback`), so the shots after it keep the places full-length windows give them and `fill_needed` is not raised for the shot it covers. When the fill's take exists, bind again with the skeleton or manifest that holds the fill, and a take of that shot id replaces the black. A hold, slow-down or push-in is no substitute. UNTESTED on a live run.

- Kept attempt: a skeleton shot with `file` and `attempt` (a manifest bind wrote) keeps that file against a newer take nobody passed, which is listed as passed over; a newer take whose review passed replaces it. A kept take sent back, held by a blocker or gone is refused with its reason and never swapped for another. The file is followed, not the number, so a ledger that counts again still finds it. To take the newest unreviewed take, bind from the skeleton without `file` and `attempt`.

- No ledger: bind sees no judge or review, so a generated take binds only with `--accept-unjudged REASON`, the user's words, which the shot carries as a `qc_unknown` record decided by the user. Footage needs no reason.

- Stems: a `voice` stem takes the ledger entries with its id as `links.narration_id`; a music, sfx or ambience stem takes those with its id as `links.cue_id`. An entry that names no stem is listed as `ignored`.

- Windows: a generated shot with `in_s` and `out_s` shows that window of its take.

- `take_from`: the shot plays a window of the take of the shot it names. It takes that shot's file, attempt and hash at bind, has no file or ledger entry of its own, and gets the source frames of its window.

- Inserts: a shot with `insert_over`, `at_s` and `insert_sound` covers another shot for its own length, adds no time and binds like its origin. It must end inside the cut and join by a cut.

- `film_folder`: a skeleton's folder of the film is kept, restated for the folder of the new manifest (see "Work files in the folder of the film").

## Rehearsal on the plugin's sample

Rehearse once per machine, or when a tool misbehaves: the clips are 1 s, so a block takes seconds. `WORK` is a folder that does not exist yet; only the first line is edited. A rehearsal block may run as one Bash call because nothing here touches Resolve. A real run uses one call per line (the Run order above). Blocks A to C were extracted from this file and run on 2026-10-21, Block D on 2026-11-01, each with the first line replaced by a scratch folder.

Block A: bind, check, probe and the dry plan.

```bash
WORK=/abs/new/folder
mkdir "$WORK"
dvr-testmedia dataset ai-batch --scale small --out "$WORK/takes"
dvr-manifest bind --skeleton "$WORK/takes/skeleton.json" --folder "$WORK/takes" --ledger "$WORK/takes/ledger.json" --out "$WORK/manifest.json"
dvr-manifest check "$WORK/manifest.json" --files
dvr-probe --manifest "$WORK/manifest.json"
dvr-conform plan --manifest "$WORK/manifest.json" --out "$WORK/plan_dry.json"
```

| Line                         | Exit | Shown                                                                                                                                        |
| ---------------------------- | ---- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `dvr-testmedia dataset`      | 0    | seven clips, `ledger.json`, `skeleton.json`, `INDEX.md`, `dataset.json`                                                                      |
| `dvr-manifest bind`          | 0    | `8 shot(s): 6 ok, 1 missing, 1 refused`; `needs attention (2)`: s07 refused (`content_policy`), s08 missing (ledger: pending); `ignored (5)` |
| `dvr-manifest check --files` | 0    | `ok`                                                                                                                                         |
| `dvr-probe --manifest`       | 0    | `6 files: 0 fail, 6 warn, 0 ok; 2 skipped`                                                                                                   |
| `dvr-conform plan`           | 1    | `BLOCKED by 6 problems`: five `aac_audio` and one `must_unavailable` (s08)                                                                   |

Block B: after the user decides what s08 becomes. The `jq` line stands in for the edit the user approves; a real run changes the manifest file with the Edit tool.

```bash
WORK=/abs/new/folder
jq '(.shots[] | select(.shot_id == "s08") | .criticality) = "should"' "$WORK/manifest.json" > "$WORK/manifest_decided.json"
dvr-manifest check "$WORK/manifest_decided.json" --files
dvr-prepare plan --manifest "$WORK/manifest_decided.json" --out "$WORK/prepared"
dvr-prepare plan --manifest "$WORK/manifest_decided.json" --out "$WORK/prepared" --json > "$WORK/prepare_plan.json"
dvr-prepare apply --manifest "$WORK/manifest_decided.json" --out "$WORK/prepared" --plan "$WORK/prepare_plan.json"
dvr-conform plan --manifest "$WORK/manifest_decided.json" --prepared "$WORK/prepared/prepare_report.json" --out "$WORK/plan.json"
dvr-conform show --plan "$WORK/plan.json"
sha256sum "$WORK/plan.json"
```

| Line                          | Exit | Shown                                                                                                                                                               |
| ----------------------------- | ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `dvr-prepare plan`            | 0    | per shot `audio_rewrite`, `video_copy`, `video_transcode` (s03, drifting rate), `silence_add` (s04, no sound); `plan: 6 prepare, 0 unchanged, 0 refused, 2 skipped` |
| `plan --json > file`          | 0    | the saved plan that `apply --plan` compares against                                                                                                                 |
| `dvr-prepare apply --plan`    | 0    | `6 prepared, 0 unchanged, 0 refused, 0 failed, 2 skipped` and the `report:` path                                                                                    |
| `dvr-conform plan --prepared` | 0    | `READY: nothing blocks this plan.`, 6 shots placed, 1 gap (s08), 1 skipped (s07), 12 warnings                                                                       |
| `sha256sum`                   | 0    | the hash to quote now and to compare with `plan.sha256` of the apply report                                                                                         |

Block C: refusals. The last three lines damage the sample's `s02.mp4` on purpose, which is only ever done to a rehearsal copy and never to the user's takes.

```bash
WORK=/abs/new/folder
dvr-manifest bind --folder "$WORK/takes" --size 144x256 --out "$WORK/manifest.json"
dvr-manifest bind --out "$WORK/manifest_none.json"
dvr-prepare apply --manifest "$WORK/manifest_decided.json" --out "$WORK/prepared"
dvr-prepare apply --manifest "$WORK/manifest.json" --out "$WORK/prepared_first" --plan "$WORK/prepare_plan.json"
dvr-prepare apply --manifest "$WORK/manifest.json" --out "$WORK/prepared_first"
dvr-conform plan --manifest "$WORK/manifest_decided.json" --prepared "$WORK/prepared_first/prepare_report.json" --out "$WORK/plan_stale.json"
dvr-conform plan --manifest "$WORK/manifest_decided.json" --prepared "$WORK/prepared/prepare_report.json" --out "$WORK/plan.json"
dvr-conform show --plan "$WORK/plan_missing.json"
printf x >> "$WORK/takes/s02.mp4"
dvr-manifest check "$WORK/manifest_decided.json" --files
dvr-prepare apply --manifest "$WORK/manifest_decided.json" --out "$WORK/prepared_changed"
dvr-conform plan --manifest "$WORK/manifest_decided.json" --prepared "$WORK/prepared_changed/prepare_report.json" --out "$WORK/plan_changed.json"
```

| Line                                       | Exit | Shown                                                                                                                                     |
| ------------------------------------------ | ---- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `bind` onto the manifest                   | 2    | `already exists; bind never overwrites a file`                                                                                            |
| `bind` without a source                    | 2    | `give at least one of --skeleton, --folder and --ledger`                                                                                  |
| `prepare apply` into a used folder         | 1    | `not started:` and `already exists; dvr-prepare never overwrites a file` for every file                                                   |
| `prepare apply` with a plan of another run | 1    | `the saved plan ... differs from this run`: the folder and the manifest hash are both named                                               |
| `prepare apply` of the original manifest   | 0    | a prepare report that carries the hash of that manifest                                                                                   |
| `conform plan` with that report            | 1    | `fail report_stale (plan)`: the report was made from a manifest with one sha256 and the manifest now has another; 'run dvr-prepare again' |
| `conform plan` onto a used name            | 2    | `plan never overwrites: choose a new --out`                                                                                               |
| `conform show` of a missing plan           | 2    | `the plan ... does not exist`                                                                                                             |
| `check --files` after the byte was added   | 1    | `hash_mismatch`: the file hashes to one value, the manifest records another (the first 12 digits of each are printed)                     |
| `prepare apply` of the changed file        | 0    | prepared without a word: prepare never compares the manifest's hash                                                                       |
| `conform plan` with that report            | 0    | `s02 GAP source_changed`, 5 shots placed, 2 gaps; READY because s02 is not `must`                                                         |

A change after prepare is not seen and does not matter: the prepared copy is what the plan places and what `apply` re-hashes. A change before prepare is caught by `check --files` and, when prepare ran anyway, by `source_changed`.

Block D: the same chain with the film folder doing the naming. `FILM` is a folder that does not exist yet. The skeleton is given a `film_folder` by `jq`, as `dramakit package export` writes it; the manifest is bound into `resolve/`.

```bash
FILM=/abs/new/film
mkdir -p "$FILM/drama/export/r1" "$FILM/resolve"
dvr-testmedia dataset ai-batch --scale small --out "$FILM/takes"
jq '. + {film_folder: "../../.."}' "$FILM/takes/skeleton.json" > "$FILM/drama/export/r1/skeleton.json"
dvr-manifest bind --skeleton "$FILM/drama/export/r1/skeleton.json" --folder "$FILM/takes" --ledger "$FILM/takes/ledger.json" --out "$FILM/resolve/manifest.json"
dvr-conform plan --manifest "$FILM/resolve/manifest.json"
jq '(.shots[] | select(.shot_id == "s08") | .criticality) = "should"' "$FILM/resolve/manifest.json" > "$FILM/resolve/manifest_decided.json"
dvr-prepare plan --manifest "$FILM/resolve/manifest_decided.json"
dvr-prepare plan --manifest "$FILM/resolve/manifest_decided.json" --json > "$FILM/resolve/prepare_plan.json"
dvr-prepare apply --manifest "$FILM/resolve/manifest_decided.json" --plan "$FILM/resolve/prepare_plan.json"
dvr-conform plan --manifest "$FILM/resolve/manifest_decided.json" --prepared "$FILM/resolve/prepared/prepare_report.json"
dvr-conform show --plan "$FILM/resolve/conform_plan_v2.json"
dvr-prepare apply --manifest "$FILM/resolve/manifest_decided.json" --plan "$FILM/resolve/prepare_plan.json"
```

| Line                                | Exit | Shown                                                                                                                     |
| ----------------------------------- | ---- | ------------------------------------------------------------------------------------------------------------------------- |
| `dvr-manifest bind`                 | 0    | the manifest in `resolve/` carries `"film_folder": ".."`                                                                  |
| `dvr-conform plan` (dry)            | 1    | `plan written to .../resolve/conform_plan.json`, then `BLOCKED by 6 problems`                                             |
| `dvr-prepare plan`                  | 0    | stderr `no --out given, so the copies go to .../resolve/prepared`; `plan: 6 prepare, 0 unchanged, 0 refused, 2 skipped`   |
| `dvr-prepare plan --json`           | 0    | the saved plan holds `"out": ".../resolve/prepared"`; no folder exists yet                                                |
| `dvr-prepare apply --plan`          | 0    | `6 prepared, 0 unchanged, 0 refused, 0 failed, 2 skipped`; `resolve/prepared/` holds six `.mov` and `prepare_report.json` |
| `dvr-conform plan --prepared`       | 0    | `plan written to .../resolve/conform_plan_v2.json` and `READY: nothing blocks this plan.`                                 |
| `dvr-conform show`                  | 0    | the same READY page                                                                                                       |
| `dvr-prepare apply --plan` (second) | 1    | `prepared_v2` chosen, then `the saved plan ... differs from this run: out differs` and `target changed` for every shot    |

## Work files in the folder of the film

A manifest may carry `film_folder`, the folder of the film relative to the manifest file. The tools then keep their work files in the `resolve/` folder of that film, beside the drama package (`drama/`) and the deliveries (`delivery/`, `resolve-deliver`). MEASURED on 2026-11-01 in Block D above:

- `dvr-manifest bind` keeps the `film_folder` of its skeleton and restates it for the folder of the new manifest: `../../..` in `drama/export/r1` becomes `..` in `resolve/`. Bound from files alone, it writes none.
- `dvr-conform plan` without `--out` writes `<film>/resolve/conform_plan.json`, else `conform_plan_v2.json`, `_v3` and on (99 at most), and makes `resolve/` when it is not there. The line `plan written to PATH` on stderr names the file.
- `dvr-prepare plan` and `apply` with `--manifest` and without `--out` use `<film>/resolve/prepared`, else `prepared_v2` and on. `plan` makes no folder; `apply` makes it. The chosen folder is printed on stderr.
- `--out` wins whenever it is given. A manifest that names no film folder, or one that is not there, ends with exit 2 and a message that says to name the output; `--files` and `--folder` have no manifest, so they still need `--out`.
- The conform report and the SRT land beside the plan, so also in `resolve/` (read from the code of `apply`, never checked in a film folder on Resolve: UNTESTED).
- `dvr-review-page --manifest M --conform-plan PLAN --gate conform --asks TEXT` writes the Resolve section of the film's review page (`review/data/resolve.js`) once the plan is made; after the render, run it again with `--render FILE --qc REPORT` (`<master>.render.json` of `dvr-render run`, `dvr-render review --json`, or the `--json` report of `dvr-deliver --platform ID` or `dvr-verify`) and `--gate render`. MEASURED on 2026-11-01 on the `ai-batch` sample; headless Chrome 155 opened the page and redrew it after `--refresh` in 3.4 s (2026-11-19, one film), and a desktop browser is UNTESTED. The page is at `<film>/review.html` and a hook rebuilds the Resolve section when the manifest, plan, render or QC report changes, so the command is run for a gate only; `--refresh` rebuilds by hand without a gate or a browser and keeps an open gate, and `--refresh --close-gate` drops it once the user has answered.

Two consequences for the order of work. The dry plan takes `conform_plan.json` and the plan made from the prepare report takes `conform_plan_v2.json`: quote the path each prints and give exactly that one to `show`, `sha256sum` and `apply`. The three `dvr-prepare` calls (`plan`, `plan --json`, `apply --plan`) pick `prepared` only while nothing has made it; a second `apply` on the same manifest picks `prepared_v2`, and the saved plan of the first run is refused (`out differs`, exit 1). Save a new plan, or pass `--out`, never rename a folder.

## Decisions come before prepare

MEASURED on 2026-10-21: editing the manifest after `dvr-prepare apply` makes the report stale. The conform plan fails `report_stale` ('run dvr-prepare again'), and the only way back is a second prepare into a new folder, which copies every file again. The rule that follows:

1. Run the dry plan (Block A, last line) first. It needs no prepare report, writes only a plan file and already shows every gap, every skip and every `must_unavailable`. The `aac_audio` blockers are expected there: prepare removes them.
1. Put each decision to the user: a `must` shot with no picture, a gap that should be `skip`, a refused shot, a still, an off-size take, the timeline rate (`open-decisions.md`).
1. Edit the manifest once, run `dvr-manifest check --files`, then prepare. A new take (regenerated upstream by the user) is a new bind into a new manifest file, a new prepare folder and a new plan; nothing is edited in place.
1. `dvr-prepare apply` takes `--plan` as an option: without it the run still goes (exit 0, MEASURED). The rule here is to save `plan --json`, quote the page, then run `apply --plan` so that the reviewed plan is the one that runs.

## The steps that touch Resolve

Not run: these lines connect to Resolve, so they were never executed for this skill. Their flags were checked against `--help` and the offline tests above. Each line is its own Bash call.

```bash
dvr-doctor status
dvr-backup --label assemble
dvr-conform apply --plan /abs/work/plan.json --project "PROJECT" --run r1
dvr-doctor status
```

- `dvr-doctor status`, first call: the gate. Quote the `project` line; the open project must equal the name the user gave, character for character. `--project` makes `apply` refuse any other, and the model never switches projects. Last call: quote `0 fail`. Run it again after a dialog or a crash, never in a loop.
- `dvr-backup --label assemble`: always after the user's yes and directly before `apply`, as its own call; quote what it prints. The guard hook gave no decision for `dvr-conform apply`, `dvr-prepare apply`, `dvr-manifest bind`, `dvr-render run` or `dvr-backup` when the real guard engine was asked offline on 2026-10-21 (empty backup folder), so the backup before `apply` is this skill's rule, not the hook's (`resolve-render` states the same for its tool).
- `dvr-conform apply`: one run per plan. `--run` is 1 to 12 lowercase letters and digits (`RUN_PATTERN` in `<plugin>/src/dvrkit/names.py`); the bin is `dvr r1` and the timeline `dvr r1 conform`. A taken name is a refusal, so the next attempt uses `r2`. The report and the SRT go beside the plan, or into `--work-dir` (an existing folder), named `<plan stem>.<run>.conform_report.json` and `.srt`. What follows an `apply` is in `after-apply.md`.

## Who approves what

| Decision                                                | Who                                                                                                                                                                   | When                               |
| ------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------- |
| Which project is changed                                | the user names it; the model compares it with `dvr-doctor status`                                                                                                     | before the backup                  |
| Timeline rate, size, sample rate                        | the model states the takes' own rate with its blocker when it is the one viable answer, and the user may object; size and sample rate: the user (`open-decisions.md`) | before bind                        |
| What a missing, refused, stale or off-size take becomes | the user                                                                                                                                                              | after the dry plan, before prepare |
| The plan itself                                         | the user: **Approve** on the question that names its hash and project, after the review page                                                                          | before `apply`                     |
| Generated takes bound without a ledger                  | the user: the reason given as `--accept-unjudged`, never written by the model                                                                                         | at bind                            |
| The backup before `apply`                               | the model, by rule; the user is told                                                                                                                                  | before `apply`                     |
| Regenerating a take                                     | the user, outside this skill: assembly never triggers it (assemble-ai-media-missing-shots-normal, UNTESTED)                                                           | any time                           |
| Removing a failed timeline, a bin or prepared copies    | the user: `Delete*` is denied by the guard and by the hard rules                                                                                                      | after a failure                    |

## Run state

Step 1 opens `.mz/task/<task>/state.md` in the project root, the folder that holds `.mz/`. `<task>` is `<YYYY_MM_DD>_resolve_assemble_<task_slug>`, and `<task_slug>` is the film's name in snake_case, at most 20 characters; on a same-day collision add `_v2`.

<!-- run-state:start -->

The first line is `schema_version: 2`. `Status` is `running`, `blocked` (an answer is awaited and has not come) or `complete`.

```text
schema_version: 2
Status: running
Phase: 1
Started: <ISO timestamp>
phase_complete: false
what_remains: [step names, in order]
Project: <slug>
Package: <film>/drama/package.json
```

Refresh `what_remains` after each step. At the hand-over set `Status: complete`, `phase_complete: true` and `what_remains: []`. A state that exists when the run opens is read and resumed from its next incomplete step, never started over.

An assembly run keeps these lines as well, each ending in the ISO UTC time it was written:

```text
Plan of record: <path>, sha256 <64 hex digits> <ISO timestamp>
HOME: <path> <ISO timestamp>
Ledger home: <path> <ISO timestamp>
Plugin versions: <plugin> <version>, <plugin> <version> <ISO timestamp>
Delegation: "<the user's words>", cap <limit>, ends <when> <ISO timestamp>
Hold: <what is held>, <why> <ISO timestamp>
```

Facts that a tool derives (`dvr-doctor status`, the report of `dvr-conform apply`) stay out of the file and are read again after a compaction.

<!-- run-state:end -->

Here `what_remains` starts as `[gate, decisions, bind, probe, dry plan, prepare, plan, approval, apply, polish, master]`, `Project:` is the Resolve project and `Package:` is the drama package the manifest was exported from, or `none`. Each answer the user gives is a line of its own, with the plan hash at the approval: `Conform <first 12 hex>: Approve <ISO timestamp>`.

## Not covered

- What becomes of a dissolve, a hold, a title shot and a still, colour retags and the 24 or 30 fps choice: `open-decisions.md`.
- The plan page and the codes on it: `reading-the-plan.md`. The report, exit statuses and failure handling: `after-apply.md`. The defects of generator files: `generator-defects.md`.
- The Resolve side of `apply` beyond one run of 11 pictures and one stem (item counts after the save, markers, 50 clips per call) was never run live; `apply` audits them itself and the report says so in its `untested` list.
- Polish, master and delivery: the sibling skills named in the table above.
