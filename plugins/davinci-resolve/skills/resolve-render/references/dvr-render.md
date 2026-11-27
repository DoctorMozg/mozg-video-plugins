# The ProRes master with dvr-render

<!-- toc:start -->

## Contents

- Order of work
- Reading a plan
- Finding codes
- Running it
- Read-back of the render calls
- Exit statuses
- The report file
- After a timeout or Ctrl-C
- The review copy
- Refusals seen for real
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10) on Linux. `dvr-render` is committed in the plugin (`src/dvrkit/render_cli.py` and the `render_*` modules behind it) and its tests use the plugin's in-memory fakes and tiny ffmpeg files. `dvr-render run` then rendered nine masters of sandbox timelines on Resolve on 2026-11-05, three of them with `--plan` (the cut checks below were measured on those). What it asks of Resolve was measured elsewhere: the phone-footage reel's masters (2026-10-18: ProRes 422 HQ, 1080x1920 at 30 fps, 24-bit PCM at 48 kHz, 708,690,562 bytes for 26 s, rendered in 8.1 s and 7.4 s) and the deliver matrix of the sweep (2 s of ProRes 422 HQ, 54.2 MB, job time 0.65 s). The pages below were generated on 2026-10-21 by the tool's own formatter against the fakes, with shortened paths, a fake 100 GiB disk and a fake master of 6 bytes: they show the shape of each line, not an answer of Resolve. Five argument refusals ran for real ('Refusals seen for real'). Eight ledger entries added with the tool are UNTESTED; 'Not covered' lists them.

## Order of work

```bash
dvr-doctor status
dvr-backup --label render
dvr-render plan "TIMELINE" --dir /abs/render/folder --name NAME
dvr-render run "TIMELINE" --dir /abs/render/folder --name NAME
dvr-render status --file /abs/render/folder/NAME.mov
dvr-doctor status
```

Each line is its own Bash call. The commands are on the PATH while the plugin is enabled; `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1, so `<plugin>/bin/dvr-render` is the same command by path. `TIMELINE` is the name as Resolve shows it. `--dir` is an existing absolute folder under a Media Storage volume and, when the config lists render roots, inside one of them. Without `--dir` the first root under a volume is used, and none is an error that says to run `dvr-init plan`: that is the user's step (`resolve-init`). `--name` is 1 to 100 letters, digits, `_` or `-` and defaults to the timeline name and the time; the master is `<name>.mov`. The recipe is fixed: no option changes codec, size or rate. `--json` prints the facts of the report file instead of the page.

`--range IN-OUT` (on `plan` and `run`) renders only a part: IN and OUT are frames counted from the timeline start (`48-96`) or the timecodes Resolve shows (`01:00:02:00-01:00:04:00`, non-drop, the two forms may be mixed), and OUT is the first frame left out, so `01:00:10:00-01:00:12:00` is two seconds. The file name, given by `--name` or by default, ends in `_r<first>-<end>` (`--name proof` becomes `proof_r30-90`), so a part is never taken for the whole cut; a name that leaves no room for it is refused. The command sends `SelectAllFrames` False with `MarkIn` and `MarkOut` as absolute frames (the timeline's start frame plus the offset; `MarkOut` is the last frame rendered) and reads the queued record back, refusing a job whose marks are other (`it covers frames A to B, not the range asked for`). Size, free-space, length, frame-count and sound-sample checks use the range, and the plan page and the report carry a `range` line and object. The render folder, volume, backup and no-overwrite rules are the same. `--range` is refused beside `--plan` or `--manifest`, whose sound and cut checks read the whole timeline. Every later whole render sends `SelectAllFrames` True again. UNTESTED on a live Resolve: marks on a ProRes master with sound (the matrix measured them only on image sequences), the record of such a job, and the sound length of a part.

## Reading a plan

`plan` reads Resolve and the disk and changes nothing. A plan for a 26 s cut of 1080x1920 at 30 fps:

```text
project: real
timeline: cut: 1080x1920 at 30 fps, 780 frames (26.000 s), 1 video clip(s)
master: ProRes 422 HQ in a QuickTime .mov, 24-bit PCM sound at 48 kHz
target: /home/user/Videos/renders/m.mov
report: /home/user/Videos/renders/m.mov.render.json
size: about 845.2 MiB (scaled from one measurement, 26 s of 1080x1920 at 30 fps = 709 MB, plus 25 percent)
free space: 100.00 GiB (2.00 GiB must stay free)
backup: real_20261019.drp, 60 s old (limit 30 min)
run would: make the timeline the open one; set the render format and settings of the project, which persist there; queue and start one render job; leave Resolve on the Deliver page unless it was on Edit or Color, which it returns to
plan: 0 fail, 0 warn
```

| Line               | Says                                                                                                | Act on it when                                                                                                                        |
| ------------------ | --------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `project`          | The open project                                                                                    | It is not the one the user named, or it reads as untitled                                                                             |
| `timeline`         | Size, rate, frames, seconds and video clips of the timeline as Resolve reports them                 | They differ from what the user described; `0 video clip(s)` fails the plan                                                            |
| `master`           | The fixed recipe                                                                                    | Never: nothing here is an option                                                                                                      |
| `target`, `report` | The two new files, `<name>.mov` and `<name>.mov.render.json`                                        | A name that already exists fails the plan                                                                                             |
| `size`             | An estimate scaled from one measurement (709 MB for 26 s at 1080x1920 and 30 fps) plus 25 percent   | Another size or rate: treat it as a floor guess and keep more space free (render-size-estimate-from-one-measurement, UNTESTED)        |
| `free space`       | Free bytes against the estimate plus `--min-free-gib` (default 2.0)                                 | It is close; removing files is the user's job                                                                                         |
| `backup`           | Newest `.drp` in the backup folder, its age and the limit (`backup_max_age_minutes`, 30 by default) | `none found` or older than the limit: `dvr-backup --label render`, then plan again                                                    |
| `run would`        | The four changes a run makes to the open project                                                    | Paste it to the user with the rest of the plan, and run only after their **Approve** (SKILL.md, step 4): none of it can be taken back |

## Finding codes

A `[FAIL]` line stops `run`; a `[warn]` line does not. The plan checks:

| Code                                | Level | Means                                                                                                                                                      | Fix                                                                                                                    |
| ----------------------------------- | ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| `untitled_project`                  | fail  | The project was never saved                                                                                                                                | The user saves it under a name                                                                                         |
| `no_video_item`                     | fail  | No clip on a video track, so Resolve queues no job (render-no-video-item-no-job)                                                                           | Name the right timeline; sound alone is `audio-and-clips.md`                                                           |
| `render_in_progress`                | fail  | Resolve is rendering already                                                                                                                               | Wait; `dvr-render status`                                                                                              |
| `folder_outside_volumes`            | fail  | `--dir` is not under a Media Storage volume, as written or with symlinks followed                                                                          | A folder from `GetMediaStorage().GetMountedVolumeList()`; else a blocking dialog (render-target-outside-media-storage) |
| `folder_outside_roots`              | fail  | `--dir` is outside the config's `render_roots`                                                                                                             | A folder inside a root, or the user runs `resolve-init`                                                                |
| `name_exists`, `report_exists`      | fail  | The master or its report exists, as a file or a dangling link                                                                                              | A new `--name`; nothing is overwritten                                                                                 |
| `disk_unreadable`, `disk_too_small` | fail  | Free space unknown, or below estimate plus the space to keep                                                                                               | Another folder; the user frees space                                                                                   |
| `backup_missing`, `backup_stale`    | fail  | No `.drp` in the backup folder, or older than the limit                                                                                                    | `dvr-backup --label render`                                                                                            |
| `ffprobe_missing`                   | fail  | The finished master could not be checked                                                                                                                   | Install ffmpeg first                                                                                                   |
| `fractional_rate`                   | warn  | 23.976, 29.97 or 59.94 fps: no such master was ever measured (render-fractional-rate-master-unmeasured, UNTESTED)                                          | Say so; if Resolve refuses, the record check names the miss                                                            |
| `colour_not_judged`                 | warn  | The output colour space is neither Rec.709 Gamma 2.2 nor Rec.709 (Scene): tags are recorded, not judged (render-colour-tags-other-output-spaces, UNTESTED) | Read the `master:` colour by eye                                                                                       |
| `gstreamer_index`                   | warn  | The master's sound will have 6,553,600 samples or more (about 136.5 s at 48 kHz), and GStreamer players may play it mute ('The review copy')               | Render it; hand the user the review copy to listen to                                                                  |

A plan that cannot read the timeline settings fails with a message that names the key Resolve left out (render-timeline-settings-keys-read-live, UNTESTED). The same plan with two failures, as `plan` prints it (exit 1):

```text
backup: none found
[FAIL] name_exists: 'm.mov' already exists in the render folder: pick another --name
[FAIL] backup_missing: no project backup in '<backup folder>': run dvr-backup first
plan: 2 fail, 0 warn
```

## Running it

`run` checks that no dialog is open (it needs a reachable X display, and refuses with exit 2 when it cannot look), reads the plan again and, when a finding fails, prints the plan, says `dvr-render: not run: the plan has failing findings, so nothing was changed` on stderr and exits 2. Otherwise it makes the timeline current, sets format, codec, mode and settings (every key pinned, because settings persist), queues one job, compares the queued record with the request (folder, file name, size, rate, codec, sound, the whole timeline as mark in and out), starts it, refuses a job still `Ready`, waits up to `--timeout` (default 300 s, at most 3600), returns Resolve to the page it was on ('The page after the render'), checks the file with ffprobe, judges its sound ('The sound check') and, with `--plan`, its cuts ('The cut checks'), and writes the report. It runs under a dialog watchdog and never calls `StopRendering`. The page of a good run (stderr first, then stdout; exit 0):

```text
dvr-render: rendering timeline 'cut' to /home/user/Videos/renders/m1.mov (up to 300 s)
project: real
timeline: cut: 1080x1920 at 30 fps, 780 frames (26.000 s), 1 video clip(s)
target: /home/user/Videos/renders/m1.mov
rendered: yes
job: 00000000-0000-0000-0000-000000000001, status 'Complete', 100%
file: 6 bytes (0.0 MiB)
master: prores HQ yuv422p10le 1080x1920 at 30 fps, 780 frames, 26.000 s, colour bt709/bt470m/bt709; sound pcm_s24le 48000 Hz 2 ch, 1248000 samples
report: /home/user/Videos/renders/m1.mov.render.json
run: done (0 fail, 0 warn)
```

A master that fails its checks keeps its file and prints the findings before the report line (exit 1):

```text
master: prores HQ yuv422p10le 1080x1920 at 30 fps, 779 frames, 26.000 s, colour bt709/bt470m/bt709; sound aac 48000 Hz 2 ch, 1248000 samples
[FAIL] master_length: length is 779 frames, the master needs 780 frames
[FAIL] master_sound: sound is aac at 48000 Hz with 2 channel(s), the master needs pcm_s24le at 48000 Hz with 2
run: failed (2 fail, 0 warn)
```

A real master is about 700 MB for 26 s (the reel's), not 6 bytes. What the checks hold the file to: ProRes profile HQ, `yuv422p10le`; size, frame rate and frame count equal to the timeline's; sound `pcm_s24le` at 48 kHz in 2 channels with `frames / rate x 48000` samples (where that is not a whole number, either neighbouring count passes); length within one frame; and the colour tags of an output space with measured tags: matrix `bt709`, transfer `bt470m` (ffmpeg's option spells it `gamma22`) and primaries `bt709` for Rec.709 Gamma 2.2 (the reel, 2026-10-18), `bt709` all three for Rec.709 (Scene) (one film master's report read on 2026-11-02, UNTESTED beyond that DaVinci YRGB project). A ProRes `.mov` cannot carry a range tag, so the range is never checked.

| Code                                                                           | Level | Means                                                                                                                                                            |
| ------------------------------------------------------------------------------ | ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `render_failed`                                                                | fail  | The render did not finish cleanly; the message carries Resolve's error, a record mismatch ("it was not started and stays in the queue") or a wait that timed out |
| `still_rendering`                                                              | fail  | The wait ended and Resolve still renders: wait, then `status --file`                                                                                             |
| `master_missing`                                                               | fail  | The file is missing or empty though the render ended                                                                                                             |
| `master_size`, `master_rate`, `master_length`, `master_video`, `master_colour` | fail  | The picture differs from the timeline or the recipe                                                                                                              |
| `master_sound`, `master_sound_length`, `master_no_sound`                       | fail  | The sound differs, or the file has no audio stream (render-timeline-without-sound-master, UNTESTED)                                                              |
| `master_duration`, `master_unreadable`, `master_fact`                          | fail  | Length more than one frame off; ffprobe could not read the file; any other difference                                                                            |
| `job_record_unread`, `job_record_missing`, `job_record_ambiguous`              | warn  | The queue could not be read, held no new job, or held several; the last is recorded                                                                              |
| `report_unwritten`                                                             | fail  | The report file could not be written                                                                                                                             |
| `page_not_restored`                                                            | warn  | Resolve is left on a page other than the one it was on before the render ('The page after the render')                                                           |

### The page after the render

The render, and the read of the render mode before it, move Resolve to the Deliver page (python-reads-move-the-screen). `run` reads `GetCurrentPage()` before anything else. After the render it opens the page it found with `OpenPage` and reads `GetCurrentPage()` back, but only for Edit and Color, the pages whose `OpenPage` was measured; on Deliver there is nothing to return to. Every other case is a `page_not_restored` warning that names the page Resolve is left on: Media, Cut, Fusion or Fairlight before the render, a page that could not be read before it, a render still running when the wait ended (opening a page during a render was never measured), or an `OpenPage` that answered False or read back another page. None of it fails the run. A still taken afterwards still needs `OpenPage("edit")` first when Resolve is on Deliver (`resolve-verify`).

### The sound check

After the facts, `run` reads the master's sound through ffmpeg in 10 s blocks and its true peak through the EBU R128 meter. It needs numpy, an optional package the plugin does not install: without it `run` refuses before Resolve is asked anything (exit 2). `--manifest MANIFEST` names the manifest the timeline was conformed from. Each stem a conform lays (status `ok`, no lip-sync line, its shot not skipped) gets a window: its shot's planned start plus `offset_s`, as long as `duration_s` or its file, whichever is shorter. ffprobe of the stem file says whether it is stereo, so no Resolve read is needed. The windows follow the planned shot lengths, not the conformed ones (UNTESTED on a live master). Without `--manifest`, clipping and silence are judged over the whole master, and a good run ends `run: done (0 fail, 1 warn)`.

`--plan PLAN` names the conform plan the timeline was built from; a plan that cannot be read refuses the run before Resolve is asked anything (exit 2). Before the render, `run` reads each sound item where the plan puts it: its switch, length, `AudioVolume`, fades and its track's layout. After it, the same pass over the master sums that mix from the files (ffmpeg, the channel laws `dvr-mix` uses) and compares the two block by block: the residual is the power of the difference against the power of the expected mix, over the whole master and while each item plays. Source ranges come from the plan, so a hand edit of gain or fades counts and a trim is named. The residual is reported, never a failure.

| Code                 | Level | Means                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| -------------------- | ----- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `stereo_lost`        | fail  | Left and right are the same sample for sample where a stereo stem plays: the stereo was folded to mono                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `silent_window`      | fail  | The master is digital silence over a stem's window, or over the whole master without a manifest                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `clipping`           | warn  | The true peak is above 0 dBTP, or 3 or more samples in a row sit at full scale (the 3 is policy; checked 2026-11-19: runs of 3 or more samples are counted, 1 sample is not and 2 only warn through the true peak, and 31 real masters had none)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `stereo_not_checked` | warn  | No `--manifest`: nothing says where a stereo stem plays                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `stem_not_judged`    | warn  | A stem's file cannot be probed or states no length, or its timing makes no window                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `sound_unchecked`    | warn  | The sound could not be read to the end: ffmpeg's reason, no block within 60 s, or a master that is not 2-channel (which its facts fail too)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `mix_residual`       | warn  | With `--plan`: the master differs from the expected mix by more than -30 dB over the whole or while one item plays (the limit is UNTESTED beyond one master)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `mix_not_modelled`   | warn  | With `--plan`: the sum leaves out an item it cannot model (switch unread, length, volume above +12 dB, fades, layout) or one not where the plan puts it, and counts its sound as a difference; or the master's rate is not the plan's                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `mix_unread`         | warn  | With `--plan`: the live mix could not be read before the render, so the residual is not judged                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `sound_floor_jump`   | warn  | With `--plan` or `--manifest`: the noise floor (the 10th percentile of 20 ms RMS levels) moves more than 6 dB from the stretch before a V1 cut to the one after it, each up to 1 s and ended by the next cut; the cuts are the plan's frames, else the manifest's planned seconds, which drift from the frames (0.29 s over one 200 s film). The message gives both floors and spectral centroids. The 6 dB was measured on one film's masters on 2026-11-05: clean cuts moved -2.2 to +3.7 dB, a take's own sound left on +7.2 dB, a quiet one +4.2 dB and stays under it; on 8 more masters (2026-11-19) 22 of 50 cuts moved more than 6 dB, reels with music cuts up to 19.5 dB, and on two other films 42 and 51 percent of the cuts found by picture detection did, so the warning is common on films with sound design; no clean-cut ground truth beyond the first film |

A failing master is reported, never repaired: no retag, no re-encode, no silent track to pass the sound check. The reel's first delivery relabelled the transfer `bt709`, which mislabels a Gamma 2.2 picture; the second carries what Resolve's master says.

### The cut checks

With `--plan`, `run` also reads pictures at the cuts after the sound: two passes over the master (at 960 and at 480 px on the long side) and two over each take it needs (the same sizes), through ffmpeg. Every row is a warning. The 35 dB match and 12-frame reach of the frame rows and the limits of the grade rows were measured on one film's masters on 2026-11-05 (a clean master, one with a 5-frame slip and two CDL casts, one with a proposal applied) and are UNTESTED beyond that film; so were the CDL proposal and its 2 % no-proposal margin. The others (black under 8, held at 50 dB, still at 46 dB, the proposal's ΔE2000 5 and slope range) are starting values, UNTESTED. `resolve-colour`'s `references/continuity-at-cuts.md` says what each row asks for.

- **Frames.** Each side of each cut the plan shows on top (V1 shots, and the edges of inserts above them) is compared by PSNR with the take's frames up to 12 either side of the planned one, the take laid on the master as the plan's `fit` lays it. A side that shows another frame scoring 35 dB or more is a slip by that many frames; when the best frame scores under 35 dB, no offset is named (a grade, another picture, or a slip past 12 frames). On one film's clean master every side scored 39.1 to 47.6 dB against its planned frame, and a 5-frame slip was found at 42 dB (2026-11-05); a side under a CDL cast scored 25 to 31 dB, so a slip under a strong grade reads as `cut_not_judged`. Dissolve spans and gaps are left out.
- **Colour.** At each cut between two V1 shots of one scene, and each `continuity_from` joint of the manifest the plan was made from (it must still hash as the plan recorded), the grade of the last 0.5 s of the first shot against that of the first 0.5 s of the next. A side's grade is the master read against the frames of its own take that the plan shows there: the mean of R, G and B on the master over the take's, and the median luma on the master less the take's. Two takes that differ by what they show give no row; a grade that differs gives one. On the clean master every joint's balance moved under 0.7 % and its luma 0 to 1 code value, though wide and close shots stood ΔE2000 7 to 9 apart; casts of 1.1/1/0.9 and 1.25/1/0.8 read 9.9 % and 22 %. A side whose take cannot be read (another rate, another size without a `fit`, a file that ends early) or whose channel mean is under 2 % of full scale is `cut_colour_not_judged`.
- **CDL proposal.** In a scene of more than one V1 shot, a shot off the scene's key shot (the shot the manifest marks `key`), else off its longest shot, on the master (ΔE2000 over 5 between the means, or the median luma over 5 code values apart) gets a slope toward it, from 12 frames spread over each. This one compares what the shots show, so it fires where takes differ as well as where grades do. A slope within 2 % of 1 in every channel is not proposed. On one film (2026-11-05) a cast of 1.25/1/0.8 on node 1 was proposed back within 1.1 % of its exact undo; applied once, multiplied into the slope the clip held, it took the shot from ΔE2000 6.9 to 0.6 off the scene's longest shot, and the next proposal for it was 1.1 % off 1.
- `--no-grade` says the timeline carries no grade on purpose: a side that scores under 35 dB against its take is then `cut_colour_changed`. It needs `--plan` (exit 2 otherwise).

| Code                    | Level | Means                                                                                                                                                                                                                                                                                                                                                    |
| ----------------------- | ----- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cut_off_by_frames`     | warn  | A side shows another frame of its take within 12 of the planned one better than the planned one, at 35 dB or more; the message says how many frames off                                                                                                                                                                                                  |
| `cut_black`             | warn  | A side is black in the master (luma under 8 of 255) where the take's frame is not                                                                                                                                                                                                                                                                        |
| `cut_frozen`            | warn  | A side holds still in the master (50 dB or more to the frame next to it) where the take moves                                                                                                                                                                                                                                                            |
| `cut_colour_changed`    | warn  | With `--no-grade`: a side's best PSNR against its take is under 35 dB                                                                                                                                                                                                                                                                                    |
| `cut_not_judged`        | warn  | A side cannot tell a slip from a hold: the take moves too little (its planned frame scores 46 dB or more against a neighbour) or has no frame next to it, or its size and the plan's `fit` leave the picture unknown; or no frame within 12 of the planned one scores 35 dB, and the best is not the planned one; or the master's rate is not the plan's |
| `cut_colour_jump`       | warn  | The grade changes at a joint: against each side's own take, the balance of R, G and B moves more than 5 % or the median luma more than 5 code values; the message gives both gains and the ΔE2000 between the sides on the master and in the takes                                                                                                       |
| `cut_colour_not_judged` | warn  | A joint is not judged: a side shows no frame of its own shot, a `continuity_from` shot has no picture in the plan, the manifest cannot be read or changed since the plan, the master's rate is not the plan's, a side's take cannot be read, or a channel is too dark for a gain                                                                         |
| `cut_colour_cdl`        | warn  | A shot is off its scene's key shot, else its longest: a `SetCDL` slope for node 1 of the named V1 clip (shots counted, gaps not), more than 2 % off 1 in a channel                                                                                                                                                                                       |
| `cut_colour_no_cdl`     | warn  | A shot is off, but no slope fits (a channel mean under 2 % of full scale, a slope outside 0.67 to 1.5), or the shot it is matched to shows no frame of its own                                                                                                                                                                                           |
| `cuts_unchecked`        | warn  | The cut checks stopped: ffmpeg's reason, no frame within 60 s, or another error                                                                                                                                                                                                                                                                          |

## Read-back of the render calls

`dvrkit.renders`, under `dvr-render` and `render_variant.py`, makes the checks of the first five rows, and `dvr-render run` the `OpenPage` row; a script of its own makes every one, and the file is probed either way.

| Call                                        | Read it back with                                                                                                                                                                                                           |
| ------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SetCurrentRenderFormatAndCodec`            | `GetCurrentRenderFormatAndCodec()`; a preset leaves the codec blank, so the file decides                                                                                                                                    |
| `SetRenderSettings`                         | No getter exists: queue the job and compare its record; on False apply keys one at a time                                                                                                                                   |
| `AddRenderJob`                              | The `GetRenderJobList()` record: `TimelineName`, `TargetDir`, `OutputFilename`, `VideoCodec`, `MarkIn`, `MarkOut` (the last frame); an empty id is a refusal; the marks must be the whole timeline's, or those of `--range` |
| `StartRendering`                            | `GetRenderJobStatus(job)`: still `Ready` is not started; `IsRenderingInProgress()` is the language-free signal                                                                                                              |
| `SetCurrentRenderMode`                      | `GetCurrentRenderMode()`, which also moves the UI to Deliver                                                                                                                                                                |
| `OpenPage`                                  | `GetCurrentPage()`, the page Resolve shows                                                                                                                                                                                  |
| `SaveAsNewRenderPreset`, `LoadRenderPreset` | `GetRenderPresetList()` lists names only; the file shows the codec                                                                                                                                                          |
| The finished file                           | `ffprobe` fields, never the job record                                                                                                                                                                                      |

## Exit statuses

| Status | Means                                                                                                                                                        |
| ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 0      | `plan` and `status`: nothing failed. `run`: rendered and every check passed                                                                                  |
| 1      | `plan`: a finding fails. `run`: the render or a master check failed, the file is kept                                                                        |
| 2      | The command could not run: a bad option, a Resolve error (`dvr-render: <reason>` on stderr), a failing plan under `run`, or a failing finding under `status` |
| 86     | A dialog stayed open during the run: the watchdog ended the script, no report is written                                                                     |
| 124    | The wrapper's limit (`DVR_RENDER_TIMEOUT`, default 3900 s) ended it; Resolve may still render                                                                |
| 130    | Ctrl-C while waiting; Resolve may still be rendering                                                                                                         |

`plan` exits 1 and `run` exits 2 on the same failing plan. For 86 the stderr notice reads: a dialog stays open in Resolve, the render to the target may be running or blocked, dismiss the dialog (the user does), then run `dvr-render status --file <master>`. Only the user dismisses a dialog (python-modal-dialog-freezes-api).

## The report file

`<master>.render.json` is written next to the master after a run that reached the check, exclusively: an existing file is never replaced. Top-level keys: `project`; `timeline` (`name`, `width`, `height`, `frame_rate`, `frames`, `seconds`, `video_items`, `output_space`); `master` (`format`, `codec`, `extension`, `sound`); `folder`, `name`, `target`, `report`; `disk` (estimate, `free_bytes`, `min_free_bytes`); `backup` (`fresh`, `newest`, `age_seconds`, `max_age_seconds`); `rendered`; `job` (`record`, `status`, as Resolve returned them); `file` (`bytes` and the probed `facts`: size, rate, frames, duration, codec, profile, pixel format, colour tags, sound codec, rate, channels, samples); `findings`; `ok`. Quote `ok`, `rendered` and `findings` in the reply; the file is the user's record of the run.

## After a timeout or Ctrl-C

1. Do not start a second render: while `IsRenderingInProgress` is true the plan fails `render_in_progress`, and nothing here may stop the job (`StopRendering` leaves a partial file, render-stop-leaves-partial-file).
1. Run `dvr-render status --file /abs/render/folder/NAME.mov`. The page:

```text
project: real
rendering: no
queue: 1 job(s)
job 00000000-0000-0000-0000-000000000001: status 'Complete', 100%, timeline 'cut', output 'm1.mov' in '/home/user/Videos/renders'
file: /home/user/Videos/renders/m1.mov
size: 6 bytes (0.0 MiB), written 2 min ago
master: prores HQ yuv422p10le 1080x1920 at 30 fps, 780 frames, 26.000 s, colour bt709/bt470m/bt709; sound pcm_s24le 48000 Hz 2 ch, 1248000 samples
status: 0 fail, 0 warn
```

1. `rendering: yes` means wait and ask again; the size should grow. A file still being written has no index, so `file_unreadable` ("a file still being written has no index yet") means not yet, not damaged (render-growing-master-not-probeable, UNTESTED).
1. `rendering: no` and a settled file: `status` shows the facts and judges none of them, and no report was written. Compare the `master:` line with the timeline, or run `ffprobe` and `dvr-verify` with claims (`resolve-verify`). A file that stops short of the timeline's length is a failed render: report it, keep it, render again under a new name.

Status findings: `dialog_open`, `resolve_silent` (a call got no answer within 30 s; a dialog may block), `resolve_unreachable` and `queue_unread` fail and give exit 2; `no_project`, `file_missing`, `file_unreadable`, `file_not_a_file`, `file_empty` and `ffprobe_missing` only warn. The queue shows the newest 20 jobs and assumes Resolve lists them oldest first (render-job-list-order-unmeasured, UNTESTED).

## The review copy

`dvr-render review MASTER` needs no Resolve. ffmpeg writes `<name>_review.mp4` beside the master: H.264 (`libx264`, crf 18, a policy value), AAC at 256 kb/s, the sound not normalised, every container tag dropped (`-map_metadata -1`), never over an existing file. Then `gst-discoverer-1.0` must list a sound in the copy, and the copy must measure within 0.5 LU of the master (measured on 20 masters of 60 s (ProRes from Resolve, 2026-11-19: 0.0 LU change) and 12 music and mix files (at most 0.1 LU); a 3 s test tone read -18.7 LUFS as a master and -18.8 as its copy on 2026-11-02). The first line is the copy's path. The page of a run on that test master (paths shortened; exit 0):

```text
/home/user/Videos/renders/m1_review.mp4
loudness: -18.8 LUFS, master -18.7 LUFS
review: done (0 fail, 0 warn)
```

A second run refuses (exit 2): `dvr-render: refusing to overwrite existing file: /home/user/Videos/renders/m1_review.mp4`. A failed check keeps the copy, prints `[FAIL] code: message` lines and ends `review: failed, the file is kept (N fail, M warn)` (exit 1). `--json` prints `review`, `master`, `master_lufs`, `review_lufs`, `gstreamer_audio`, `findings` and `ok`; `dvr-review-page --qc` reads that report, and the master's `.render.json` too.

| Code                   | Level | Means                                                                                              |
| ---------------------- | ----- | -------------------------------------------------------------------------------------------------- |
| `gstreamer_no_audio`   | fail  | GStreamer lists no sound in the copy, so its players would play it mute                            |
| `gstreamer_unreadable` | fail  | `gst-discoverer-1.0` reported an error on the copy (it exits 0 even then; the report line decides) |
| `gstreamer_unchecked`  | warn  | `gst-discoverer-1.0` is not installed or gave no answer in 60 s                                    |
| `loudness_changed`     | fail  | The copy is more than 0.5 LU from the master                                                       |
| `loudness_unchecked`   | warn  | The loudness of the master or the copy could not be measured                                       |

Why the copy exists: GStreamer 1.24.2's `qtdemux` refuses a sample index over 200 MiB at 32 bytes an entry, so 6,553,600 entries, and then the sound does not play. Measured on 2026-11-02: a `.mov` with 24-bit PCM at 96 kHz, which ffmpeg writes with a version 2 sound description (one index entry per sample), played with 6,528,000 samples and was refused with 6,624,000 ("not allocating index of 6624000 samples"). The same PCM at 48 kHz, as ffmpeg writes it (`in24`, version 1), is indexed per chunk and played at 200 s. A 200 s master from Resolve played mute in a GStreamer player (reported on 2026-11-02), so Resolve's file is taken to be indexed per sample; its sound description was not read (UNTESTED). `dvr-render plan` and `run` warn `gstreamer_index` from 6,553,600 samples, about 136.5 s at 48 kHz. The master stays the file to deliver and to measure; the copy is the file a person listens to. It carries no AI label: a label goes back on the delivered file (`resolve-deliver`, `references/provenance.md`).

## Refusals seen for real

These ran on 2026-10-21 with `HOME` pointing at an empty folder; each ended before any connection, so Resolve was not contacted:

| Command                                    | Exit | Message                                                                       |
| ------------------------------------------ | ---- | ----------------------------------------------------------------------------- |
| `dvr-render run cut --name "bad name"`     | 2    | the render name must be 1 to 100 letters, digits, '\_' or '-', got 'bad name' |
| `dvr-render run cut --timeout 99999`       | 2    | argparse: must be above 0 and at most 3600 seconds                            |
| `dvr-render run cut --dir relative/folder` | 2    | the render folder must be an absolute path                                    |
| `dvr-render run cut --min-free-gib -1`     | 2    | the space to keep free in GiB must be a number, 0 or more                     |
| `dvr-render run ""`                        | 2    | the timeline name must be a non-empty text                                    |

## Not covered

- Any live run: the first run of `dvr-render` on a machine is also the first test of the tool. Choose a short timeline, quote every line, and report each difference from the pages above.
- The eight UNTESTED entries added with the tool: render-timeline-settings-keys-read-live, render-job-list-order-unmeasured, render-size-estimate-from-one-measurement, render-fractional-rate-master-unmeasured, render-colour-tags-other-output-spaces, render-timeline-without-sound-master, render-wait-ended-render-keeps-running and render-growing-master-not-probeable.
- The return to the page on a live Resolve: `GetCurrentPage()` before a render and `OpenPage` of Edit or Color after one ran against the fakes only (UNTESTED). Quote the `page_not_restored` line, or the page Resolve shows after a clean run.
- The residual on a Resolve master: the live read of each sound item, the sum's channel laws and the -30 dB limit ran on fakes and test files only (UNTESTED). Quote the `mix_residual` and `mix_not_modelled` lines.
- A review copy of a real Resolve master: the 0.5 LU tolerance and the GStreamer check ran on test files only.
- A non-English Resolve UI: the wait ends on the English words `Complete`, `Failed` and `Cancelled` (render-jobstatus-follows-ui-language, UNTESTED). The failure is loud, a timeout, but the raw status string goes to the log: quote it.
- One clip, another codec or an alpha master: the tool renders one recipe. A part of a timeline is `--range`, UNTESTED live. `render-script.md` and `audio-and-clips.md` cover what was measured.
- Render time beyond the reel's 26 s in about 8 s: a long or heavy timeline needs `--timeout` raised, and how time scales is UNTESTED.
