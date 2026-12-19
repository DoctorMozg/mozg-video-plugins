# Changelog

## Unreleased

## 0.49.1 - 2026-12-19

### Fixes

- Distinguish inaccessible files from missing files in manifest checks. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))
- Treat a trailing dot as an empty extension. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))
- Preserve integer frame rates at 1 fps. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19))

## 0.49.0 - 2026-12-03

- No change of its own.

## 0.48.3 - 2026-11-30

- No change of its own.

## 0.48.2 - 2026-11-28

- No change of its own.

## 0.48.1 - 2026-11-28

- No change of its own.

## 0.48.0 - 2026-11-28

- No change of its own.

## 0.47.0 - 2026-11-28

- No change of its own.

## 0.46.0 - 2026-11-28

- Reads generation-ledger 0.14.0 (one entry per request of a call); bind is unchanged.

## 0.45.0 - 2026-11-28

- No change of its own.

## 0.44.2 - 2026-11-27

- No change of its own.

## 0.44.1 - 2026-11-27

- No change of its own.

## 0.44.0 - 2026-11-27

- No change of its own.

## 0.43.3 - 2026-11-27

- No change of its own.

## 0.43.2 - 2026-11-27

- No change of its own.

## 0.43.1 - 2026-11-27

- No change of its own.

## 0.43.0 - 2026-11-25

- No change of its own.

## 0.42.6 - 2026-11-25

- No change of its own.

## 0.42.5 - 2026-11-24

- `dvr-manifest bind` binds a trim recorded with `falkit ledger derive --how trim` in place of the take it was cut from when the ledger entry is a voice line or cue linked to no shot, so a line with its dead air cut is bound at its trimmed length. A trim or retime of a shot's take is still not bound.

## 0.42.4 - 2026-11-24

- No change of its own.

## 0.42.3 - 2026-11-24

- No change of its own.

## 0.42.2 - 2026-11-24

- No change of its own.

## 0.42.1 - 2026-11-24

- No change of its own.

## 0.42.0 - 2026-11-24

- No change of its own.

## 0.41.2 - 2026-11-23

- No change of its own.

## 0.41.1 - 2026-11-23

- No change of its own.

## 0.41.0 - 2026-11-23

- No change of its own.

## 0.40.0 - 2026-11-23

- No change of its own.

## 0.39.0 - 2026-11-23

- No change of its own.

## 0.38.1 - 2026-11-23

- No change of its own.

## 0.38.0 - 2026-11-22

- No change of its own.

## 0.37.1 - 2026-11-22

- No change of its own.

## 0.37.0 - 2026-11-22

- No change of its own; `data/weights.json` carries the MoGe-2 pin of the shared weights contract.

## 0.36.2 - 2026-11-21

- No change of its own.

## 0.36.1 - 2026-11-21

- No change of its own.

## 0.36.0 - 2026-11-21

- No change of its own; reads the assembly-manifest 1.8.0 copy and ignores `project.brand.clear_zone`.

## 0.35.0 - 2026-11-21

- No change of its own.

## 0.34.0 - 2026-11-20

- Reads assembly-manifest 1.7.0 as an earlier minor of its major and ignores the stem processing fields, so a Resolve mix differs from ffkit's where a manifest sets them; bind keeps those fields, in schema order. The plugin is otherwise frozen.

## 0.33.0 - 2026-11-20

- No change of its own; moves with the suite.

## 0.32.0 - 2026-11-20

- No change of its own; moves with the suite.

## 0.31.0 - 2026-11-20

- No change of its own; moves with the suite.

## 0.30.0 - 2026-11-19

From a pass over the suite's UNTESTED claims (2026-11-19): measured numbers in the docs, and the fixes below.

- `dvr-verify --look-reference` warns on a luma shift over 10 code values, where it warned over 3: same-look episodes whose scenes differ read up to 8.8 and a different look 14.7 (2 series of 5 episodes, 16 runs, 2026-11-19). The colour limit stays at dE 2.0, and the warnings no longer call the limits UNTESTED.
- `dvr-transcribe --check` reads British and American spellings (-ise/-ize, -yse/-yze, -our/-or, stems of 4 and 3 letters or more, so prise/prize and four/for stay apart) and a compound written apart or together ("buzz saw", "buzzsaw") as heard. On 12 narrator lines of a second film (2026-11-19) its one flag, a line at 81 %, came from "buzz saw" heard as "Buzzsaw" and "sterilising" as "sterilizing"; that line now reads 100 %.
- `dvr-doctor` reads Resolve's debug log under the account's home, as the crash archive now is, so the log lines that `recover` and `watch` show come from the real log in a session whose HOME is another folder.
- The rehearsal in `chain-and-approvals.md` says that the `--scale small` sample plans BLOCKED (`track_channels` for its mono s02, `timeline_size_unsettable` for 144x256); the rules are intended, the text was stale.
- Title templates: only an input whose `Source` is `StyledText` is a text slot, so `Font` and `Style` published by a vendor macro are never written (junk there failed renders and crashed Resolve); a `fields` entry naming one is refused as an unknown slot.
- `dvr-tracks apply` accepts an audio item one frame shorter than planned when its pool clip's rate differs from the timeline's (a 25 fps clip on 24 fps landed 45 frames, planned 46); a clip of the timeline's rate still has to land exact.
- `dvr-conform plan` blocks a project with a side below 256 (`timeline_size_unsettable`): Resolve read width 256 after 144 was set, and apply failed after the plan read READY. The `--scale small` sample (144x256) now plans BLOCKED.
- `dvr-doctor recover` reads the crash archive under the account's home from the password database, not the session's `HOME`: a session with another `HOME` answered "no crash is on record" after real crashes.

## 0.29.0 - 2026-11-18

- No change of its own; moves with the suite.

## 0.28.1 - 2026-11-18

- No change of its own; moves with the suite.

## 0.28.0 - 2026-11-18

- `dvr-manifest bind` reads generation-ledger 0.13.0: an entry's `provider` (`fal` when absent, or `animation`) is written into the bound shot's `generation.provider`, and an entry with a provider the contract lacks is left out with a warning. Several `--ledger` files bind together, so fal's and animkit's takes meet in one manifest.
- Writes review-page 0.12.0.

## 0.27.0 - 2026-11-15

- Assembly-manifest 1.6.0 for ads: `dvr-manifest` reads it, `bind` keeps a skeleton's `version` and each shot's `keep_in_frame`, and `dvr-conform` marks an `end_card` or `legal` cue with a yellow TEXT marker; ffmpeg-render draws them.

## 0.26.0 - 2026-11-15

- Reads generation-ledger 0.12.0 and writes review-page 0.11.0 (`lip_offset.follows`).
- `dvr-manifest bind` reads generation-ledger 0.11.0 and leaves out a file `derived_from` another file of its entry, so a crop beside its take no longer binds as a second take.
- A crop or scale `derived_from` a take of its entry now binds in the take's place, with the take's call, request, review, keep and usable stretches, so a crop no longer needs its request id written by hand; a trim or retime is still left out, as its seconds moved.
- `dvr-manifest bind` warns when a take the ledger keeps (`falkit review --keep`) counts over newer passed takes, and fits the planned length inside an `agent` span as inside a `kept` or `measure` one.
- `dvr-manifest bind` reads generation-ledger 0.10: a `kept` or `measure` span keeps the shot's planned length inside it, and only a `user` span, typed with `falkit review --use`, is laid at its own length.
- A voice stem on the last shot that ends past that shot fails the check with `stem_beyond_film`, tail or not, instead of a `stem_beyond_shot` warning, because the render cut the line at the end of the pictures and `verify` still passed.

## 0.25.0 - 2026-11-14

- No change of its own; moves with the suite.

## 0.24.0 - 2026-11-14

- No change of its own; moves with the suite.

## 0.23.0 - 2026-11-14

- No change of its own; moves with the suite.

## 0.22.1 - 2026-11-13

- `hooks.json` gives each hook one `command` string and no `args`. Both forms ran in Claude Code 2.1.322; Codex is UNTESTED.
- Clean break: `dvr-analyze-music --plan`, `--bpm` and `--json` are removed; the plan check of a music bed lives in `ffkit music check-plan` (ffmpeg-render). `librosa` left the requirements.
- `WeightsError` is an `OSError`. The weights module and its pins are the shared copy under `contracts/weights`, also used by ffmpeg-render.

## 0.22.0 - 2026-11-12

Beat analysis moved to ffmpeg-render. Clean breaks, no compatibility path.

- `dvr-analyze-music --downbeats` and `--hits-share` are removed, with the modules behind them. The song's beats and downbeats come from `ffkit beats`; `dvr-analyze-music --beats FILE` reads that file and writes the voice map with the beats attached. The voice map and the music plan are unchanged.
- The Beat This! packages (`beat-this`, `einops`, `soxr`, `rotary-embedding-torch`, `tqdm`) left `requirements.txt`; the `dvr-doctor weights` fetch for the Beat This! weights stays and feeds `ffkit beats`.
- The song-analysis schema copy names `ffkit beats` as a writer; its shape is unchanged.
- Skills `resolve-audio` and `resolve-verify` and their references point at `ffkit beats`; `vocals-and-downbeats.md` is now `vocals-and-beats.md`.
- A shared ffmpeg runner replaces the ffprobe and ffmpeg one-shot calls; a missing program reads "is not on the PATH of this run".

## 0.21.0 - 2026-11-12

- No change of its own; moves with the suite.

## 0.20.0 - 2026-11-12

- `apply-grade` grades every video track (a placed clip's type and V2 and V3 labels; the CDL stays on V1); V2 and V3 calls are UNTESTED against a live Resolve.
- `dvr-manifest bind` takes a stretch the user kept as the whole window; a length that differs from the plan is a warning. QC words `warning`, `error` and `info` are mapped to `issue`, `blocker` and `fyi` when an entry is made, and an unknown word is dropped.
- `dvr-deliver` takes the ProRes master of `ffmpeg-render` for its review profile; `resolve-render` points to the ffmpeg route.

## 0.19.2 - 2026-11-10

- No change of its own; moves with the suite.

## 0.19.1 - 2026-11-10

- No change of its own; moves with the suite.

## 0.19.0 - 2026-11-10

- `dvr-review-page --refresh [--close-gate]` and a PostToolUse hook (`hooks/refresh.py`, `Write|Edit|MultiEdit|Bash`) keep the Resolve section current between gates; the page is also at `<film>/review.html`. The PreToolUse guard is unchanged.

## 0.18.2 - 2026-11-10

- No change of its own; moves with the suite.

## 0.18.1 - 2026-11-10

- No change of its own; moves with the suite.

## 0.18.0 - 2026-11-10

- Upgrading: moves with dramaturgy and fal-media 0.18.0; reads assembly-manifest 1.5.0, generation-ledger 0.1 to 0.9 and writes review-page 0.9.0.
- `dvr-render plan` and `run` with `--range` and `--name` add the range to the file name.
- The review page template and `review_page_io` carry the prompt author, the kept-out list, carried states and the attempt of a QC row (see fal-media); the schema copy is the one of review-page 0.9.0.

## 0.17.0 - 2026-11-09

- Upgrading: moves with dramaturgy and fal-media 0.17.0; reads assembly-manifest 1.5.0 and generation-ledger 0.1 to 0.9.
- `dvr-deliver`: the TikTok line says whether a given cover file or the frame at `--cover-at` is used; the tiktok preset gets audio rows (and `av_sync`), so a picture longer than its sound fails there too. `deliver_cli.py` is split along its parts, with no change of options.
- A refused shot with no passed take is filled from the longest clean window of a refused take: `dvr-manifest bind` lists each stretch the review marked usable as a `clean_window` QC record and lays the longest, `dvr-conform plan` places it instead of a gap and warns `clean_window_fill`, and the review page shows the same warning. A passed take always wins. UNTESTED on a live run.
- `dvr-project open NAME` opens a listed project, backing up the open one first when it holds work (an unsaved Untitled Project with work is refused, since saving it opens a dialog); `dvr-project create` takes over an empty Untitled Project in place of making another and refuses to replace a project that holds work. UNTESTED on a live Resolve.
- `dvr-render plan` and `run` take `--range IN-OUT` (frames from the timeline start or timecodes, OUT the first frame left out) to render only that part, reading the queued marks back and refusing other ones; the default name ends in `_r<first>-<end>`, but with `--name` no range suffix is added (open item). Refused beside `--plan` and `--manifest`. UNTESTED on a live Resolve, including sound on a part.
- The review page template is redesigned for a quick look (see fal-media); the copy in this plugin is the same file.

## 0.16.1 - 2026-11-09

- `dvr-manifest fill MANIFEST --after SHOT --seconds S --out NEW` adds a planned fill shot to a skeleton or a bound manifest (a new file, never over one), with the id `falkit plan fill` gives, so the take binds to it later.
- A planned fill with no take yet is laid as black of its length and warned `fill_pending`, so the shots after it keep their places; `fill_needed` no longer fires beside it.
- Cuts are placed on the rounded running sum of planned lengths, so no cut is more than half a frame from its planned time; rounding each shot on its own had drifted a 200 s music video by up to 3 frames. Fills run inside their parent's slot.

## 0.16.0 - 2026-11-08

- Upgrading: dramaturgy, fal-media and davinci-resolve 0.16.0 move together with the new `publish` 0.16.0. generation-plan goes to 0.12.0 (`shows.cover`) and generation-ledger to 0.8.0 (`files[].cover`); a 0.15 `falkit` refuses a plan that carries a cover. production-package goes to 0.17.0 (`brief.keywords`) and `upload-listing` starts at 0.1.0, owned by `publish`. Take markers in the ledger now carry the plan id: rows written before 0.16.0 match no plan until `falkit plan adopt --legacy` links them.
- `dvr-deliver --profile platforms` is the default last step: it writes `<film>/delivery/<video-id>/` with one MP4 per platform of the vertical cut (`youtube_shorts`, `instagram_reels`, `tiktok`) and a horizontal cut as `youtube.mp4`, never overwriting. The old plain delivery is `--profile simple`.
- `dvr-verify --platform ID` holds each file to its recipe: SAR 1:1, exact size and exact frame rate (1080x1920 at 30 fps; a 29.97 pass is refused).
- Each folder gets one `upload.md`: per platform the file, its QC line, the cover and the upload fields read from `listing.json` (`publish`); fields a listing cannot know are DECIDE, and the AI toggles are on by suite rule.
- `--cover [PLATFORM=]FILE` puts a 9:16 JPEG beside each MP4; a cover within 1% of 9:16 (the 768x1376 the cover model returns) is trimmed evenly to 9:16 and scaled, and a larger mismatch is refused. `--subject-box [PLATFORM=]X,Y,W,H`, copied in pixels from the kept cover's `files[].cover.subject_box`, checks Instagram's central 1080x1440 grid band; without it the band is reported unchecked. `--cover-at` names TikTok's cover second.
- `hold_not_shot` finds a held stretch of any length with ffmpeg `freezedetect` (0.5 s; the threshold was measured on test clips and is UNTESTED on real takes); bind's usable fit is pinned on a trimmed shot.

## 0.15.2 - 2026-11-07

- `dvr-conform plan` warns `uncut_stretch` where V1 and the V2+ inserts leave more than 4 s without a cut, naming the timeline seconds and the shot; the limit and its source are in `data/pacing.json`.

## 0.15.1 - 2026-11-07

- No change of its own; the version follows the suite.

## 0.15.0 - 2026-11-07

- Upgrading: davinci-resolve 0.15.0 moves with dramaturgy 0.15.0 and fal-media 0.15.0, reads assembly-manifest 1.5.0 and generation-ledger 0.7.0 beside every earlier version, and writes song-analysis 0.2.0.
- `dvr-analyze-music --downbeats` writes `hits_s`, the downbeats of the bars with the strongest onset strength (the top quarter by default, `--hits-share`; a bar counts at 1.25 times the median and above a floor; all UNTESTED).
- `dvr-manifest bind` fits each generated take's window into the usable stretch of its ledger file (`window_length_differs`, `no_usable_stretch`), lays a fill after its shot, and holds back a master kept under an insert (`uncovered_fault`) until the manifest has that insert over the fault.
- `dvr-conform` warns `fill_needed` when the kept picture of a shot, with its fills, ends short of its plan or its voice line, naming the missing seconds; a hold, slow-down or push-in is no fill. `dvr-probe` warns `hold_not_shot` on a one-frame footage clip; a longer freeze of one repeated frame is not caught.

## 0.14.0 - 2026-11-06

- Upgrading: davinci-resolve 0.14.0 moves with dramaturgy 0.14.0 and fal-media 0.14.0 and reads assembly-manifest 1.4.0 beside every earlier version. A footage shot whose `audio_content` is `none` is muted on the timeline, where 0.13.2 played its sound; `dvr-verify --manifest` runs a tenth check, `theme_level`; `speechbrain>=1.1.1` is a new optional package in `requirements.txt`, used by `dvr-voice` only.
- `dvr-conform` lays a logo cue as a still with its position, size and fades, placed by the project's fit, and a template cue as a Text+ title from the template's Fusion macro with its slots filled; findings `template_unusable`, `graphic_dropped`, `fade_trimmed` and `logo_fit_unmeasured`, audit codes `graphic_missing` and `graphic_length`. Measured in Resolve on one logo and one title (`resolve-fusion`, `references/logo-and-title-template.md`); the `crop` fit, more than two slots and vendor macro titles are UNTESTED.
- The series LUT stays off a shot whose manifest entry says `graded` (UNTESTED in Resolve).
- `dvr-voice MANIFEST --reference SPEAKER=FILE ... --out FILE [--separate]` warns `voice_drift` where a voice line's ECAPA embedding falls under a cosine of 0.5 to the centroid of its speaker's reference lines; under 3 s of speech a line is low confidence. Weights `spkrec-ecapa-voxceleb` (Apache-2.0, 88,983,473 bytes, sha256 pinned in `data/weights.json`) are fetched on first use. Measured on synthetic voices only.
- `dvr-verify --manifest` `theme_level`: a music stem more than 2 LU from its own file's level plus its gain over the stretches of 3 s or more that no voice covers warns; the limits are UNTESTED.

## 0.13.2 - 2026-11-06

- Upgrading: davinci-resolve 0.13.2 moves with dramaturgy 0.13.2 and fal-media 0.13.2. The recipe that platform files are made to is named `delivery` inside too: the top-level key of `data/platform-specs.json` is `delivery`, and row ids and the source label read `delivery.…` where 0.13.1 printed `master.…`, in `dvr-deliver` plan lines too. `--platform master` and `--platform delivery` behave as in 0.13.1.

## 0.13.1 - 2026-11-06

- Upgrading: davinci-resolve 0.13.1 moves with dramaturgy 0.13.1 and fal-media 0.13.1. `dvr-verify --platform master` now judges a finished ProRes or DNx master, and the recipe that platform files are made to is `--platform delivery`, with no alias: a script that passed `master` for a delivery file now gets the master check, which an H.264 and AAC file fails on container, video and audio, and the id lists of `--platform` and of the skills say `delivery` and `master` apart. It reads the manifests and ledgers it read before and writes its section as `review-page` 0.8.0.
- `dvr-verify --platform master` judges a QuickTime `.mov` (`container`), codec `prores` or `dnxhd` (`video`, which ffprobe prints for DNxHR too) and linear PCM sound (`audio`), then the decode; it states no GOP, colour, size, rate or loudness row, so `gop`, `color` and `size` print `skip` and a keyframe gap is never asked of an intraframe file. The project's size and rate are claims (`--expect size=768x1344 --expect fps=24`), and a loudness target comes with `--loudness-target`. The four rows are `data/master-spec.json`, read on 2026-11-06 from encyclopedia and library pages (confidence low to medium) and aging after 90 days like the platform rows. A 2 s ProRes 422 HQ file made with ffmpeg passed container, video, audio and decode (2026-11-06); no master from Resolve was judged.
- The conform takes the timeline size from the takes: when the manifest and most takes share the short side and differ in the long one (768x1366 against 768x1344, a height derived from the ratio), the timeline is the takes' size and the plan warns `timeline_size_from_takes`; a larger or smaller timeline is a choice and stays, and a tie between two sizes leaves the manifest's.
- `dvr-make-look --display` writes the cube for Rec.709 display codes (a project without colour management), where the default cube expects Intermediate: it decodes by gamma 2.4, applies the same look and encodes again, so the same options mean the same look in both. A 33-point cube was written (2026-11-06, no Resolve); how the series look reads on a picture in an unmanaged project, and whether the pictures follow gamma 2.4, are UNTESTED.
- `resolve-render`, `resolve-verify`, `resolve-deliver` (`dvr-verify.md`, `presets-and-age.md`, `remux-and-loudness.md`), `resolve-colour` (`luts.md`) and `resolve-assemble-ai-media` say `delivery` and `master`, `--display` and the size from the takes.

## 0.13.0 - 2026-11-06

- Upgrading: davinci-resolve 0.13.0 moves with dramaturgy 0.13.0 and fal-media 0.13.0. It reads `assembly-manifest` 1.3.0, which `dramakit package export` of dramaturgy 0.13.0 writes for every package and a davinci-resolve older than 0.13.0 refuses, still reads every earlier 1.x manifest by its version alone and 0.1 to 0.4 as before, and `dvr-manifest bind` writes 1.3.0 and carries the `project.series` and `project.loudness_target` of its skeleton over. It reads `generation-ledger` 0.1 to 0.6, which `falkit ledger export` of fal-media 0.13.0 writes at 0.6.0 and an older davinci-resolve refuses, and ignores the new `series_id`. `dvr-review-page` writes its section as `review-page` 0.8.0, whose bundled page draws the canon list of the drama section. A conform plan written before 0.13.0 still loads, with no series, and the plan of a manifest with no `project.series` keeps its bytes. `project.vocal_stem` is now checked: see below.
- Contracts: the typed project of a manifest reads `series` (`series_id`, `episode` and, each with its sha256, the `look`, `intro` and `outro`) and `loudness_target` (`integrated_lufs`, `true_peak_dbtp`); a manifest without them reads as before, and an unknown key is still refused.
- An episode of a series. A manifest with `project.series` is conformed as an episode: the conform plan lays the series intro before the main line and the outro after it, moves every stem and cue anchored to the timeline by the intro's length, and checks the look, the intro and the outro by their hash; `dvr-prepare` makes the intro and outro with the shots, so their AAC sound is rewritten and the conform no longer refuses it. The build puts the series LUT on node 1 of every picture and insert, from Resolve's LUT folder after a refresh of the list, and reports a LUT that Resolve refuses as a problem of the build, never as a pass; the intro and the outro keep their own grade. In the sandbox project (2026-11-05) the LUT held through the conform and through a save and reload, and a master frame matched ffmpeg's `lut3d` (mean absolute difference 1.74). `dvr-make-look` writes cubes for DaVinci Wide Gamut and Intermediate, barely visible in an unmanaged Rec.709 project, so a series look there needs a display-referred cube.
- A master against its target. When the manifest sets `project.loudness_target`, the sound check of the render review adds the warning `loudness_off_target` for a master more than 1 LU from the target or above its true-peak ceiling. `dvr-verify FILE --platform ID` takes `--loudness-target LUFS`, which judges its loudness check against that target in place of the preset's, and `--look-reference REF` for a ninth check, `series_look` (a warning at most), which reads 24 frames across the file and across a reference episode and compares their luma histograms and mean Lab colour. In the sandbox a graded episode read a luma shift of 0.88 and a colour difference of 0.18 against its reference, an ungraded control read 4.12 and 9.18, and a master at -15.3 LUFS passed a -16 target. The limits (a luma shift of 3.0, a colour difference of 2.0, the 1 LU line) rest on 1 s test clips and that one session and are UNTESTED on episodes.
- The stem of a song is checked: `dvr-transcribe --check` hashes the file that `project.vocal_stem.file` names and refuses it, before a sung line is heard in it, when it is missing or its bytes differ from `project.vocal_stem.sha256`, naming both hashes.
- Speech inside a take: `dvr-transcribe --check` also listens to every generated take whose own sound plays as ambience or effects (`audio_content` `ambience` or `sync_sfx`, or unstated; not an `under` insert, a muted take or a lip-sync take). It finds a voice first and reads it with the speech model only where one is found, then records `speech_in_take` for speech nobody scripted and `speech_doubled` for a line the take already speaks while a voice stem says it again, with the seconds and the words heard, and the route that draws the voice out with Demucs and sets the stem at the onset. On 12 generated takes of one series, 7 held no voice (0 s found) and 5 held 1.85 to 6.59 s, two of them speaking a line a stem said again. The bars (at least 1 s of voice, at least 2 words read, 60 percent of a stem's distinct words for a doubled line) sit between those numbers and are UNTESTED beyond them.
- Bind counts a redraw after the shot's own tries. The export counts the tries of a redraw from 1 beside those of the shot, so two files bound to attempt 1; the redraw's tries now come after the shot's, and the calls of one try stay one attempt.
- `dvr-deliver` lifts a faint master by up to 24 dB where it stopped at 12, and the finish line notes a gain past 12 dB as lifting the noise floor with the speech; it makes up to 8 finishing passes where it made 4 (two pilot masters at -25.8 and -21.8 LUFS needed 5 and 8; 4 stopped 0.3 and 1.1 LU short) and every profile limits at the oversampled rate (a 48 kHz limiter let a pilot master through at -0.8 dBTP after AAC; 192 kHz held -1.8). A 2 s master at -28.0 LUFS took more than 12 dB, landed within 1 LU of -14 LUFS and held the true peak (real ffmpeg, 2026-11-06), and the pilot masters reach -14.2 LUFS at -2.0 dBTP. A gain past 12 dB on speech is UNTESTED.
- `bin/_dvr_wrap.sh` runs `python3 -I -B`, so a run from a checkout writes no `__pycache__`. The `resolve-colour`, `resolve-assemble-ai-media` and `resolve-deliver` references say the series look, the intro and outro, the loudness target, `--look-reference` and the speech records.

## 0.12.1 - 2026-11-05

- Upgrading: davinci-resolve 0.12.1 moves with dramaturgy 0.12.1 and fal-media 0.12.1. It reads `assembly-manifest` 1.2.0, which `dramakit package export` of dramaturgy 0.12.1 writes and a davinci-resolve older than 0.12.1 refuses, still reads every earlier 1.x manifest by its version alone and 0.1 to 0.4 as before, and `dvr-manifest bind` writes 1.2.0. It reads `generation-ledger` 0.1 to 0.5, which `falkit ledger export` of fal-media 0.12.1 writes at 0.5.0 and an older davinci-resolve refuses, and ignores the new `speaker` measure. `dvr-review-page` writes its section as `review-page` 0.7.0, whose bundled page draws the pick of a take and the speaker rows of the fal section. A conform plan written before 0.12.1 still loads, with no key shot. `project.vocal_stem` is read by its file and its sha256 is not checked here; dramaturgy's export checks it.
- Contracts: the typed shot of a manifest reads `key` (`opening`, `turn` or `ending`) and `song_sync` (the take was made against the song), and `dvr-manifest bind` keeps both on what it binds, in their place among the shot's fields.
- Bind follows the kept take: among the takes whose review passed, `dvr-manifest bind` follows the file the ledger marks `kept`, the take the user kept or the pick the user applied in fal-media, so an older kept take wins over newer passed ones, which are listed as passed over. A `kept` file whose review did not pass, or that no longer plays, decides nothing, and a skeleton's own kept attempt still comes first.
- The scene's key shot leads its colour: the CDL proposal of `dvr-render run --plan` (`cut_colour_cdl`) brings each shot toward the shot the manifest marks `key`, of several the longest, which the conform plan now carries to each segment and insert; a scene without one leads with its longest shot, as before, and so does every plan written before keys. The row names the role (`the key shot (turn) of scene sc1`, or `the longest shot of scene sc1`). The key-shot rule ran on the plugin's tests only, UNTESTED on a film.
- Sung lines: `dvr-transcribe --check` hears a lip-sync line as sung, from the manifest's vocal stem or with `--separate` from a separation of its take, only on a shot marked `song_sync`. Every other lip-sync line is heard in its own take, whatever the status of its voice stem; 0.12.0 took a lip-sync line whose voice stem was still `planned` as sung. On one earlier manifest, the six lines that 0.12.0 heard are heard again.

## 0.12.0 - 2026-11-05

- Upgrading: davinci-resolve 0.12.0 moves with dramaturgy 0.12.0 and fal-media 0.12.0. It reads `assembly-manifest` 1.1.0, which `dramakit package export` of dramaturgy 0.12.0 writes and a davinci-resolve older than 0.12.0 refuses, and still reads every earlier 1.0.x manifest, lifted to 1.1.0 by its version alone, and 0.1 to 0.4 as before; it reads `generation-ledger` 0.4.0, which `falkit ledger export` of fal-media 0.12.0 writes and an older davinci-resolve refuses. The tools that measure need Python packages the plugin does not install: `python3 -m pip install -r requirements.txt` (numpy, scipy, soundfile, Pillow, librosa, jsonschema, faster-whisper, torch, beat-this with einops, soxr, rotary-embedding-torch and tqdm, demucs, opencv-contrib-python) into the `python3` that Claude Code finds on `PATH`, not with `--user`, which `python3 -I` does not see. Four models, about 1.8 GB in all, are fetched on first use into `$XDG_CACHE_HOME/mozg-video/davinci-resolve/weights`, and `dvr-doctor` names what is missing (`packages`, `weights`). `dvr-transcribe` no longer needs `--model`, and `dvr-analyze-music` needs `--plan` and `--bpm` only without `--vocals` or `--downbeats`.
- Contracts: `dvr-manifest check`, `bind`, `dvr-conform`, `dvr-prepare`, `dvr-render` and `dvr-transcribe --check` read `assembly-manifest` 1.1.0, which adds a stem's `lead_s`, `tail_s` and `bed_for`, the shot sound `sync_sfx` (`audio_content`) and `project.vocal_stem`, the voice of the song alone. `dvr-manifest bind` writes 1.1.0 and keeps the `bed_for`, `lead_s` and `tail_s` of a skeleton's stems. `bind` reads `generation-ledger` 0.1 to 0.4 and ignores the `metrics` that 0.4.0 adds to each file. `dvr-review-page` writes its section as `review-page` 0.6.0, whose bundled page draws the measures of each attempt, the drift of each person's face and the `relip` and `sound` attempts of the fal section; the Resolve section carries none of them. `dvr-analyze-music --out` writes the new `song-analysis` 0.1.0 (below).
- Python packages: `requirements.txt` declares every package the tools import, with the versions tested on Python 3.11.9 (Linux, 2026-11-05) as floors, older ones UNTESTED: numpy 2.3, scipy 1.17, soundfile 0.13, Pillow 12.0, librosa 0.11, jsonschema 4.26, faster-whisper 1.2.1, torch 2.11, beat-this 1.1.0 with einops 0.8, soxr 1.0, rotary-embedding-torch 0.9 and tqdm 4.67, demucs 4.1.0 and opencv-contrib-python 5.0. Each tool imports only what it uses, so a missing package stops only the tool that needs it, with one install line that names the interpreter and the pip name; a package missing when a tool loads exits 2 with the same line.
- Model weights are not shipped: four models pinned in `data/weights.json` by URL, size and SHA-256 come on first use into a per-user cache at `$XDG_CACHE_HOME/mozg-video/davinci-resolve/weights` (`~/.cache/...` when it is unset or relative): whisper-large-v3-turbo (1.62 GB, MIT) for `dvr-transcribe`, htdemucs (84 MB; the model card states no licence and its maintainer calls it not clear) for `--separate` of `dvr-analyze-music` and `dvr-transcribe --check`, Beat This! final0 (81 MB, MIT) for `--downbeats`, YuNet 2023mar (0.2 MB, MIT) for `dvr-manifest skin`. Every tool finds its package before it fetches a model, so `dvr-transcribe` without faster-whisper exits 2 with the install line and fetches nothing. A fetch goes over HTTPS to huggingface.co, hf.co or cloud.cp.jku.at only, follows at most three redirects, each checked against those hosts, needs the file's size and 1 GiB more free, ends after 3600 s, writes a `.part` file of its own and publishes the file only when its size and sha256 match the pin; one that does not is set aside as `.rejected`. A file in the cache is never replaced: remove it and it is fetched again on the next use.
- `dvr-doctor status` has two new rows, neither part of the preflight: `packages`, each declared package looked up without importing it, a missing one a warning whose fix is the install line for the whole file; and `weights`, what the cache holds of each model by size (each use checks the sha256), a file that is not the pinned one a warning. `dvr-doctor weights [--fetch NAME]` lists each pinned model with its state (present, absent, partly fetched or the wrong files), size, folder, licence and use, and fetches the missing files of one model ahead of time; exit 0 nothing wrong, 1 a file in the cache is not the pinned one, 2 it could not run.
- A shot whose `audio_content` is `sync_sfx` expects the sound of its event in its take: `dvr-probe` fails a take without a sound stream (`audio_missing`), and `take_sound` `by_content` plays its own sound.
- J and L cuts and beds: `dvr-conform` starts a stem `lead_s` before its place and lets it play `tail_s` past its shot, and lays a stem with `bed_for` once for each run of consecutive shots of those scenes, a later run going on in the file where the run before stopped; runs whose lead and tail meet are one piece, and `offset_s` does not move a bed. A lead that would start before frame 0 is cut there and the file plays from that much later: `dvr-manifest check` warns `stem_lead_clamped`, and `apply` reads the source start of the stem back and stops on a mismatch. A `bed_for` that names no scene fails `unknown_reference`, and a stem may end `tail_s` past its shot without `stem_beyond_shot`. A lip-sync stem and a take's own sound never move, so a split edit of dialogue in a take stays hand work. `dvr-prepare` bakes a bed's dips at the file's own seconds, a ducked bed whose lead is cut at frame 0 is not used (`ducked_bed_stale`), `dvr-prepare reel` leaves out a song laid in several runs or with a cut lead and says why, and `dvr-render run --manifest` judges each run in its own window. The conform plan stays version 2, with one entry per run. No length of a lead or tail was measured, and the placement ran against fakes only: UNTESTED on a film.
- `dvr-render run` with `--plan` or `--manifest` also reads the noise floor (the 10th percentile of 20 ms RMS levels) over up to 1 s either side of each V1 cut, ended by the next cut, and warns `sound_floor_jump` when it moves more than 6 dB, giving both floors and their spectral centroids. With `--plan` the cuts are the plan's frames; with the manifest alone they are its planned seconds, which drift from the frames (0.29 s over one 200 s film). Reported only. The 6 dB is measured on one film's masters on 2026-11-05 and UNTESTED beyond it: ten clean cuts moved the floor -2.2 to +3.7 dB, a take's own sound left on moved it +7.2 dB, and a quieter one (+4.2 dB) hides under the limit.
- New `dvr-tracks plan|apply --project NAME --timeline NAME --track A2=stereo` (limit 600 s, `DVR_TRACKS_TIMEOUT`) changes the layout of audio tracks, which no API call can set. `plan` only reads: each track move, each clip's new place, the level change the measured channel laws give it (a mono clip moved from a mono to a stereo track plays 3 dB louder on each side) and every refusal. `apply`, after a fresh `dvr-backup`, works on a copy (`--copy`, by default the timeline's name with ` retyped`): it rebuilds every audio track from the lowest one asked, appends each clip again at its start with its volume, pan, pitch and fades read back, switches the old clips off, saves, reads the fades again and audits every track it touched. The original is never changed and the levels are not compensated; the user removes the old tracks and runs `dvr-mix plan` again. It refuses, changing nothing, a linked clip, a retimed clip, a clip without a pool clip or whose channel mapping differs from its pool clip's, fades that are not whole frames, a transition on a rebuilt track and a track neither mono nor stereo. Volume keyframes, track faders, track pan, track FX and Fairlight item FX are not carried; whether a keyframed volume reads back at all is UNTESTED. Exit 0 done, 1 a refusal or a failed apply or audit, 2 it could not run, 86 a dialog stays open, 130 Ctrl-C. `apply` ran once in the sandbox project on 2026-11-05: clean on a copy in 1.14 s, fades, volume and pan carried, the old items switched off, the original untouched, and a clip panned off centre moved +3.6/+3.1 dB where the plan said +3; an item without a channel mapping of its own read its pool clip's there, UNTESTED beyond that run.
- `dvr-transcribe --check MANIFEST --out FILE` hears every scripted voice line and lip-sync take of a manifest and writes a copy with a `speech` QC record (severity `issue`, source `check`, open) on each shot whose line was not said as written: under 90 percent of its distinct words heard (`speech_words_missed`, a set overlap with case folded, ё read as е and the numbers 0 to 999 read as English words on both sides), an audio tag spoken (`speech_tag_spoken`) or punctuation read out as a word, English or Russian (`speech_punctuation_read`). A spoken line is heard in its take and footage; a lip-sync stem still `planned` is sung, and a sung line under a music stem is heard in `project.vocal_stem` in the shot's window, else with `--separate` in an htdemucs separation of its take, else it cannot be told. Where a shot states `offset_s` and `duration_s` for each of its lip-sync lines, each line is heard from the planned end of the line before to the planned start of the next, and in the whole window again when it falls short there, the better count kept; otherwise the lines of a shot share its window. A line of fewer than 3 distinct words is printed with what was heard and not judged by its words. The 3 words are measured on one film's six lines on 2026-11-05 and UNTESTED beyond it: before them and the line windows, 2 of the 6 lines said as written were flagged, after them none. The 90 percent bar stays UNTESTED. A second run replaces its own open record and keeps one somebody decided. The copy is written at the pinned version, checked first and never over a file; a voice-over without a shot is printed only. Exit 0 every line passed or was too short to judge, 1 the copy is written but a line failed or was not heard, 2 nothing written. The device stays `cpu` by default.
- `dvr-analyze-music AUDIO --vocals (--stem FILE | --separate --vocal-out WAV) [--downbeats] [--out FILE]` maps one song. `--vocals` finds where the voice sings by its level, in the stem given or in one htdemucs draws out on the CPU (44.1 kHz stereo; `htdemucs_6s` is refused, its weights likely under CC-BY-NC): a 0.05 s window is voice within 26 dB of the 95th percentile of the song and above -50 dBFS, and also within 12 dB of the 95th percentile of the 5 s either side; pauses up to 0.5 s are joined and spans under 0.8 s dropped. The local rule and the 0.5 s are measured on one song of 160.5 s on 2026-11-05 and UNTESTED beyond it: the song-wide rule alone read the whole song as one span, the new one finds 19, and each of its 18 pauses lies 15 dB or more under the singing around it; a vowel held across a gap between words shows no pause, so the end of a sung line comes from word timings. `--downbeats` finds the beats and the first beat of each bar with Beat This! final0 on the CPU and shows the tempo drift over 8 beats; on that song it gave 306 beats in 77 bars of four at 115.4 BPM, with 8 of 11 section edges on a downbeat. The bars then start on the measured downbeats, each snapped to the tracked beat within a quarter of the tighter interval beside it (UNTESTED), else on the 4/4 energy rule, and the output names which; a song where no measured downbeat falls on a tracked beat is refused. `--out` writes both as `song-analysis` 0.1.0 (the song's file and sha256, where the vocal came from, `vocal_activity`, `beats_s`, `downbeats_s` and the method, with the tracker's weights sha256), checked against the bundled schema first and never over a file. `--json OUT` writes the numbers of the check against `--plan` and goes with `--plan` and `--bpm`; without them it is refused (exit 2).
- `dvr-render run --plan PLAN` also reads pictures at the cuts, after the sound. Each side of each cut the plan shows on top (V1 shots and the edges of inserts above them) is compared by PSNR, at 960 px on the long side, with the take's frames up to 12 either side of the planned one, laid as the plan's `fit` lays them: `cut_off_by_frames` when another frame scores better and reaches 35 dB, the message saying how many frames off; `cut_black` when the side is under luma 8 of 255 where the take is not; `cut_frozen` when it holds at 50 dB or more to the next master frame while the take moves; and `cut_not_judged` when the take moves too little (46 dB or more to its own neighbour), has no frame beside it, its size and `fit` leave the picture unknown, no frame within 12 reaches 35 dB and the best is not the planned one (named with its score), or the master's rate is not the plan's. Dissolve spans and gaps are left out. `--no-grade` (with `--plan` only) says the timeline carries no grade on purpose, so a side under 35 dB against its take is `cut_colour_changed`. Every row is a warning; a check that stops is `cuts_unchecked`. The 35 dB and the 12 frames are measured on one film's masters on 2026-11-05 and UNTESTED beyond it: a clean master scored 39.1 to 47.6 dB at every cut and a 5-frame slip 42 dB, read as a 5 where the first build read 1; a side under a strong CDL cast scores 25 to 31 dB, so a slip under a strong grade reads as cannot tell. Black, held and still stay starting values, UNTESTED.
- At each cut between two V1 shots of one scene and at each `continuity_from` joint of the manifest the plan was made from, `dvr-render run --plan` reads the last 0.5 s before and the first 0.5 s after at 480 px, each side against the frames of its own take the plan shows there: `cut_colour_jump` when the balance of R, G and B of the master over the take moves more than 5 percent across the joint, or the median luma over the take more than 5 code values of 255; the message gives both gains and the ΔE2000 between the sides on the master and in the takes. Two takes that differ by what they show give no row. `cut_colour_not_judged` names a joint where a side shows no frame of its own shot or its take cannot be read or is too dark for a gain, a `continuity_from` shot has no picture in the plan, the manifest cannot be read or changed since the plan, or the master's rate is not the plan's. Measured on one film's masters on 2026-11-05 and UNTESTED beyond it: on a clean master the joints moved under 0.7 percent and 0 to 1 code value though wide and close shots stood ΔE2000 7 to 9 apart, where a first rule of ΔE2000 and relative luma flagged 8 of 9 clean joints; casts of 1.1/1/0.9 and 1.25/1/0.8 read 9.9 and 22 percent. No exposure step was in the faults, so the luma limit has only its clean side measured.
- In each scene of more than one V1 shot, a shot more than ΔE2000 5 or 5 code values of median luma off the scene's longest shot gets a CDL proposal, `cut_colour_cdl`: a `SetCDL` slope for node 1 of the named V1 clip toward the longest shot, read from 12 frames spread over each; a slope within 2 percent of 1 in every channel is no proposal. `cut_colour_no_cdl` when no slope fits (a channel mean under 2 percent of full scale, a slope outside 0.67 to 1.5) or the longest shot shows no frame of its own. Measured on one film on 2026-11-05 and UNTESTED beyond it, a LUT or a managed timeline: a 1.25/1/0.8 cast was proposed back within 1.1 percent of its exact undo, one application took the shot from ΔE2000 6.9 to 0.6 off the scene's longest shot, and the next proposal for it fell within 2 percent of 1. ΔE2000 5 and the slope range stay starting values, UNTESTED. `resolve-colour` gains `references/continuity-at-cuts.md`, which says what each cut row asks for and how to apply a proposal.
- New `dvr-manifest skin BOUND [--out FILE]` compares the skin of each face across the cuts of a bound manifest, in the takes before any conform: at each cut between two shots of one scene and each `continuity_from` joint, the median CIELAB a\* and b\* of the band between eyes and mouth of each face, faces found by YuNet at 1280 px and paired left to right, on 5 frames in the last 0.5 s of one shot and the first 0.5 s of the next. A turn of the hue angle over 8 degrees is a `turn`, judged only where both sides reach chroma 8 and each face is 50 px wide or more; a skin that crosses chroma 8 is a `chroma` change at any width, two grey sides are ok, and a side with no face, another count of faces or a face under 50 px cannot tell. The summary reads `N joint(s): T turn, C chroma, U cannot tell`, and the JSON carries each face's width and verdict. The three limits are measured on one film's bound takes on 2026-11-05 and UNTESTED beyond it: the 9 turns a hue limit alone found on its 45 joints were 4 chroma collapses and 5 faces under 50 px, and became 0 turns and 4 chroma changes. YuNet keeps faces scoring 0.8 or more, under the vendor's 0.9, which lost both faces of a CC0 test photo at full HD (UNTESTED on takes). Report only: exit 0 the rows were made, 1 `--out` was not written, 2 it could not run.
- `dvr-mix plan --target` raises a group by at most +12 dB, up from +6, since `AudioVolume` +12 was measured to play exactly 12 dB louder; no limiter follows, so the master's peak is checked after the render. The live read of `dvr-render run --plan` models a volume up to +12 dB and calls one above it `mix_not_modelled`. The sum models a mono clip on a stereo track at clip level on both sides and both the edge ramps and linear fades, and `dvr-mix apply` counts a fade at one end only as measured; fades of two different lengths on one item read back in one live run (12 and 30 frames, 2026-11-05) but were never rendered.
- Facts of the sandbox session of 2026-11-05 in the traps ledger: the sound of a video clip appended alone takes `startFrame` and `endFrame` in timeline frames, end exclusive, in sync with its picture (`timeline-append-video-sound-range`, solved, so the conform report no longer lists it as untested, and its first untested entry now says `apply` ran once on 11 pictures and one stem with no insert, caption or marker); `ApplyGradeFromDRX` on the timeline's own graph returns True and grades nothing while the same DRX on a clip's graph works (`colour-timeline-graph-drx-does-nothing`), so `resolve-colour` grades each clip's graph; `GetIsTrackEnabled` reads False for every track of a timeline that is not the current one (`timeline-track-enabled-false-when-not-current`); a timeline built on AAC takes rendered digital silence and `dvr-render run` failed it with `silent_window` (`media-pool-aac-input-silent`); fades read back unchanged after a gain change, a switch off and on, a retime, appends beside them and a save, so `audio-fades-lost-after-later-edit` was not reproduced and a trim or move by hand stays UNTESTED. Measured on 2026-11-05 before them: no call changes the subtype of an audio track once it exists (`timeline-no-track-subtype-setter`, UI-ONLY, silent); a stereo clip on a track made mono plays its first channel only, 3 dB down on each side. `dvr-tracks` is the way round.
- Skills: `resolve-assemble-ai-media` (under the linter's 20,000 characters) moves its run order into `references/chain-and-approvals.md` and gains the hear-and-look step after bind (`dvr-transcribe --check`, then `dvr-manifest skin`) and the beds, leads and tails of `references/reading-the-plan.md`; `resolve-colour` moves its grade script into the new `references/apply-grade-script.md`, and its `groups-and-limits.md` and the grain pass of `continuity-at-cuts.md` apply a DRX per clip. New references: `resolve-timeline` `retype-tracks.md` (`dvr-tracks`), `resolve-colour` `continuity-at-cuts.md`, `resolve-audio` `vocals-and-downbeats.md`. `resolve-captions` and `transcript-to-srt.md` take the speech model from the cache; `duck-bed.md` moves the dips of a bed laid across runs into the file's time; `resolve-render`'s `dvr-render.md` lists the cut rows.
- Fixes: the Beat This! checkpoint is pinned on its authors' host and loaded from the cache with `weights_only=True`, since given a bad path the library would fetch from its cloud unchecked. On OpenCV 5, YuNet loads without the warning its factory gives on every load. `dvr-review-page` refuses to write when jsonschema is missing, where it wrote unchecked. `dvr-render.md` names +12 dB as the volume the residual models.
- For scripts: `require_package(module, purpose)` of `dvrkit.optional` takes no third hint argument and names the install line itself; `set_audio_key`, `switch_off` and `check_subtype` move from the conform into `dvrkit.audio_items`; the `--json` output of `dvr-review-page` has no `validated` key.
- Internal: the stem placement of the conform, `dvr-prepare` and the render's sound windows reads one module (`stem_span`); the picture checks share a ffmpeg frame reader (`master_frames`, `ffmpeg_pipe`) and a face detector protocol (`faces.FaceDetector`).

## 0.11.0 - 2026-11-04

- Contracts: `dvr-manifest bind` reads `generation-ledger` 0.1 to 0.3 (0.3.0 adds a take's impact onsets, observed end states, usable stretches and the `kept` mark, none of which bind reads), and `dvr-review-page` writes its section as `review-page` 0.5.0, whose bundled page draws the judged joints between takes and the observed takes of the other sections; the Resolve section carries neither. Upgrading: a davinci-resolve older than 0.11.0 refuses a 0.3.0 ledger, which `falkit ledger export` of fal-media 0.11.0 writes.
- `dvr-mix` proposes and sets the mix of a conformed cut. `plan --target GROUP=LUFS` (repeatable; `takes`, the takes' own sound, or a stem kind) gives each item of the group the gain that brings its body to the target, at most +6 dB, and a group left out keeps the plan's gain. `--fades suggested` adds a fade at each end of every item that plays: 6 frames out of or into silence, 2 at a cut against the next sound on the track, 1 s into the end of the timeline (taste values, UNTESTED); the default is none. `--sum` sums the expected mix from the files with those gains, fades and the measured channel laws and prints its RMS over each item. `dvr-mix apply --plan PLAN --project NAME --timeline NAME` needs a fresh `dvr-backup` and refuses, changing nothing, while a planned sound item is missing or reads switched off; it sets the gains that come from a target and the fades, reading each back, saves, audits the sound tracks again and writes `mix.json` beside the plan (`mix_v2.json` and on). Exit 0 done, 1 an item could not be metered or a write or the audit failed after Resolve changed, 2 the call could not run, 86 a dialog stays open, 130 Ctrl-C. `resolve-audio` asks for the fades (`Suggested`, `Reel fades` or `Own length`) and sets none unasked. All of `apply` is UNTESTED on a live Resolve.
- `dvr-render run --plan PLAN` reads the gain, fades and switch of each sound item before the render, sums the mix the timeline held from the files and compares the master with it over the whole master and while each item plays: `mix_residual` past -30 dB is reported and gates nothing, since the limit rests on one master (UNTESTED beyond it), and a mix the sum cannot model is `mix_not_modelled`.
- `dvr-render run` reads the page Resolve is on before it renders and afterwards opens the Edit or Color page it found and reads it back; any other page, a page it could not read, a render still running when the wait ended or an `OpenPage` that failed is the warning `page_not_restored`, which names the page left. The plan's `run would` line says so.
- The conform audit also fails a sound item the plan plays that reads switched off, and `dvr-prepare reel` leaves out the sound of each take that `project.take_sound` mutes, as the conform does. The ducking order is the contract's, the higher `duck_priority` on top, and the take's own sound on A1 is never lowered and lowers nothing; `Audio tracks` names a stem that dips under a higher stem with no placed bed as `dips under a higher stem at <windows> (carried, not applied)`. Whether the AAC priming delay raises `ducked_bed_stale` on a bed that fits stays open.
- For scripts: `set_fades(item, Fades(fade_in, fade_out), what)` of `dvrkit.audio_items` sets the two ends apart and reads both back (`Fades.both(frames)` for one length at both ends), and `ExpectedItem` takes `fades` in place of `fade_frames`.
- Traps measured in the sandbox project on 2026-11-04: `AddTrack` audio without a subtype adds a mono track, and with one adds stereo, mono, 5.1 or quad, which `GetTrackSubType` reads back and `DuplicateTimeline` keeps; `DuplicateTimeline` gives every item a new `GetUniqueId` and copies volume and fades, while a clip moved by hand keeps its id; `AppendToTimeline` reads the range of an audio-only item in timeline frames; a mono clip on a stereo track plays at clip level on both channels; `AudioVolume` +12 plays exactly 12 dB louder; a one-sided fade on an audio item reads back and renders linear; a render leaves Resolve on Deliver. The traps and their pages carry them; the mix code and `item-properties.md` still treat the volume above +6 dB, the mono clip on a stereo track and the one-sided fade as unmeasured.

## 0.10.0 - 2026-11-03

- Contracts of this release that `davinci-resolve` reads or writes: `dvr-manifest` reads and writes `assembly-manifest` 1.0.0, `dvr-manifest bind` reads `generation-ledger` 0.1.0 and 0.2.0 (a `qc` list on each file), and `dvr-review-page` writes its section as `review-page` 0.4.0, whose bundled page draws QC rows by shot and knows `shots[].muted`; the Resolve section carries neither. The plugin reads neither `production-package` 0.9.0 nor `generation-plan` 0.6.0. Upgrading: a `davinci-resolve` older than 0.10.0 refuses a 1.0.0 manifest, which the skeleton export of `dramaturgy` 0.10.0 writes, and its bind refuses a 0.2.0 ledger, which `falkit ledger export` of `fal-media` 0.10.0 writes, so the plugins move in lockstep.
- `dvr-manifest check` and `bind` read assembly manifests of 0.1 to 0.4 and 1.0.0. An older document is lifted in memory: a file check stored as `level`, `code` and `message` becomes a QC record of source `check` (`fail` a `blocker`, `warn` an `issue`, both `open`), and `sources.ledger_id` a one-item `ledger_ids`. A document that still carries a field 1.0.0 removed (`handles_in`, `handles_out` or `marks` on a shot; `words`, `language`, `dir`, `style_id` or `position` on a cue) fails `removed_field`, once per field: `<field> was removed from the <shot or cue> in assembly-manifest 1.0.0, and nothing read it; delete it`. The checks of word times went with `words` (`word_range_inverted`, `word_outside_cue`, `words_overlap`). `bind` lifts a skeleton the same way and writes 1.0.0: `shots[].qc` as QC records, `sources.ledger_ids` with every ledger read, the oldest export first, and `attempt` as the attempt bound.
- `dvr-manifest bind` weighs what a ledger says of each file. An attempt whose review is `redo`, or that holds a QC `blocker` not closed as `best_possible` or `creative_intent`, is passed over (`review_redo`, `qc_blocker`), and a shot left with no usable attempt is `refused` with that reason; the note of the shot names every attempt passed over and why. The newest take whose review passed wins, and recency decides only among takes nobody reviewed. A skeleton shot that names a kept `attempt` and its `file` keeps that take against any newer one nobody passed; a kept take that no longer plays is refused with its reason, never swapped for another. The QC records of the chosen file go into the shot's `qc` beside the file checks.
- `--ledger` is given once per export, in any order: the calls of all exports are read in the order they started (`started_at`; the order given breaks only a tie), a call two exports hold is read from the newer export, and attempts at one shot that collide across exports are counted again in that order.
- Without a ledger nobody's verdict on a generated take is known, so `bind` refuses such a take (exit 1, nothing written: `give --ledger, or --accept-unjudged REASON to bind such takes unjudged`). `--accept-unjudged REASON` binds it on the user's words, carried in each such shot as the QC record `qc_unknown` (an `issue`, `best_possible`, decided by the user). Footage binds as before.
- `dvr-conform` gives each audio track the channel layout its files share: `apply` adds it mono or stereo (`AddTrack` with a subtype), reads it back with `GetTrackSubType` and stops on another layout, and the audit reads it again (`audio_mismatch`). The plan fails `track_channels` for a track whose files differ in channels, have an unknown count or more than two (for those it points at `dvr-prepare`). UNTESTED on a live Resolve.
- `project.fit` (`fill`, `fit`, `crop`) is set on the new timeline as `timelineInputResMismatchBehavior` (`scaleToCrop`, `scaleToFit`, `centerCrop`) after its size and rate, read back, and read again by the audit after the save (`fit_differs`). Left out, it is `fill` on a manifest with a generated take and unset for footage alone, which keeps Resolve's own setting. The plan text names the fit and the take sound. The names come from the stubs; how each one scales an off-size take on a rendered frame is UNTESTED.
- `project.take_sound` (`by_content` when left out, `all`, `none`) decides which generated takes keep their own sound: `by_content` mutes a take whose shot says `audio_content: none` and keeps one whose shot does not say, since it may carry speech, naming each such take in the plan; footage always plays. A muted take's sound is placed under its picture on A1 as an item of its own, switched off (`SetClipEnabled(False)`, read back with `GetClipEnabled`), and the audit fails `audio_mismatch` when it plays. The review page labels that clip `<name> (own sound muted)`. The call is UNTESTED on a live Resolve, as are the silence in a render and its survival of `SaveProject`.
- `dvr-prepare` makes the clips that stand in for a shot without a take of its own, and the conform places them as video from the prepare report: a still is looped into a ProRes clip of its planned length (`still_clip`), a shot whose `fallback` is `hold` gets a freeze of the last frame shown before it (`hold_clip`), and a title shot without a picture, or a shot whose `fallback` is `title`, gets a card drawn from its title cues (`title_card`: DejaVu Sans Bold in warm white on black, centred, H.264 4:2:0). Made clips play at the timeline's exact rate, 24000/1001 included. It refuses a picture or clip of no size of at least 2x2 (`still_size`, `hold_size`), a clip whose frame count is unknown (`hold_frames`), a missing font (`title_font`) and text that cannot fit (`title_fit`). A shot whose `criticality` is `must` gets no stand-in and stops the plan as before; a fallback nothing stands in for is black with `fallback_unavailable`, and `fallback_not_implemented` is gone. Without a prepare report a still stays a gap (`image_not_supported`). The loop and the freeze were measured with ffmpeg 6.1.1, a held frame equal to its source frame encoded alone (2026-11-02). How Resolve reads the untagged ProRes loops and holds and the H.264 card, made clips at 24000/1001 on a 23.976 timeline and the look of a card in a real master are UNTESTED.
- A shot whose `transition_in` is `dissolve` gets one: the plan gives it half a second centred on the cut, shortened to the frames both takes hold past their windows, and cuts with `transition_not_applied` where a side has no take or too few frames. `apply` adds each dissolve with `AddTransition` after the clips are placed and stops only when Resolve refuses the call; the audit warns when one is missing (`dissolve_missing`), spans other frames (`dissolve_span`) or V1 holds one the plan lacks (`dissolve_unexpected`). The plan text names each dissolve. The call, the span read back, a dissolve shortened to the handles and whether clip starts stay put are UNTESTED on a live Resolve.
- `insert_sound` `duck` keeps the sound under an insert and plays the insert's own sound on a lane beside it. A stem with a `duck_priority` is lowered under an `own` or `duck` insert and where a stem of a higher `duck_priority` sounds (the manifest does not say which way the number runs, so the higher one counts as on top): `dvr-prepare` bakes it again as a bed (`duck_bed`, `<stem>.ducked.wav`) with the window dip of `resolve-audio`'s bed recipe (8 dB down, half-cosine ramps of 0.15 s into a window and 0.35 s out of it), and the conform places the bed only when its dips match the plan's own layout to the frame, else the plain stem with the warning `ducked_bed_stale`. The prepare report records the dips of each bed (`duck`), each placed stem says whether it is `ducked`, the plan text names the ducked beds and lists a stem that has no bed as carried, not applied, and the review page draws a `duck` insert's sound on its lane. A test with real ffmpeg 6.1.1 on a generated file measures 8.0 dB between inside and outside a window (2026-11-02); the recipe's values on a film's beds under voice and under `own` and `duck` inserts, the `duck` insert's sound on its lane and the refusal of a stale bed are UNTESTED.
- The conform report is version 3. `items` maps each clip found where the plan puts it, by a label of track, frame and owner such as `V2@24:i01`, to its kind, track, start frame, owner, role and Resolve's id, which is a hint only (null when Resolve gives none; what `GetUniqueId` returns is UNTESTED), so a clip is found by its place; a timeline that cannot be read lists no items and warns `items_unread`. The audit fails `media_identity` when a clip plays another file than the plan's (`media_unread` warns when Resolve names none) and warns `timeline_length` when the timeline ends elsewhere than the plan, naming a closing gap that holds no clip, so a render stops early. The report's `untested` list names thirteen things.
- The plan warns `add_over_sound` when an `add` insert lies over pictures whose sound plays on, so both are heard (`own` plays the insert instead). Findings of one code fold into one line with their count and up to five more places, in the plan text and among the needs of the review page.
- `dvr-prepare reel MANIFEST [--out FILE]` cuts the round reel with ffmpeg alone, before anything reaches Resolve: every shot of a checked manifest in story order at its planned place (the top insert where one covers a frame), the shot id burnt in at the top on a dark box, a slate where a shot has no take to show, and the song (a music stem with no shot) under it, else the sound of the takes. The reel is an H.264 and AAC MP4 with no container tags; without `--out` it gets a new name in the film's `resolve/` folder (`reel.mp4`, `reel_v2.mp4` and on). It never overwrites; a manifest that fails its checks, a taken name or a failed cut is exit 1.
- `dvr-mix plan --plan PLAN [--json]` (limit 1800 s) meters every sound item of a conform plan over the window it plays with ffmpeg's EBU R128 meter: integrated loudness, the body (the median momentary loudness above the -70 LUFS gate), true peak, and the loudness range only from 10 s, since it is built from 3 s short-term values. An item whose integrated level sits more than 10 LU above its body is bursty: its gain is read from the body and its loudest block is named. It only measures and sets no gain. The 10 LU was set from two takes of one film (2026-11-02) and is UNTESTED. Exit 0 every item metered, 1 some item was not, 2 the call failed.
- `dvr-render run` judges the master's sound from its samples, read from ffmpeg in 10 s blocks (needs numpy): digital silence where the plan has sound fails `silent_window`, a stereo stem folded to mono in its window fails `stereo_lost`, and a true peak above 0 dBTP or a run of 3 or more samples at full scale warns `clipping`. The stereo windows come from `--manifest MANIFEST`, the manifest the timeline was conformed from; without it the whole master is judged and `stereo_not_checked` says so, and a sound that cannot be read to the end warns `sound_unchecked`. The run of 3 samples is UNTESTED.
- `dvr-render review MASTER` writes `<name>_review.mp4` beside a master and needs no Resolve: H.264 at crf 18 and AAC at 256 kb/s, container tags dropped, the sound not normalised; it checks that `gst-discoverer-1.0` finds a sound in the copy and that the copy measures within 0.5 LU of the master. A long PCM `.mov` master can play mute in GStreamer players, so `dvr-render plan` and `run` warn `gstreamer_index` from 6,553,600 sound samples (about 136.5 s at 48 kHz): GStreamer 1.24.2 played a PCM `.mov` of 6,528,000 samples and refused one of 6,624,000, and a 200 s master from Resolve played mute (2026-11-02). The 0.5 LU, crf 18 and a review copy of a real master are UNTESTED.
- The master check judges the colour tags of a master rendered in Rec.709 (Scene) as well, bt709 for matrix, transfer and primaries, read from the render report of one film master (2026-11-02) and UNTESTED beyond that project; other output spaces are still recorded, not judged (`colour_not_judged`). A retag by `dvr-deliver --platform` names the output space Resolve tags with the transfer it changes.
- `dvr-deliver ... --profile review` delivers a master of any size and rate at its own size, rate and colour tags, with the same loudness finish (within 1 LU of -14 LUFS, at most 12 dB of gain, the peak limiter); an odd width or height is refused, and `--platform` with it is refused. `dvr-review-page --render` also reads the `<master>.render.json` of `dvr-render run`, which stands for the master and its review copy, and the report of `dvr-render review --json`: a row for each finding and one for the whole check.
- `dvr-project open|create --project NAME` (limit 180 s) replaces only an empty, never-saved `Untitled Project` (that exact name, not in the project list, with 0 timelines, media-pool items and bins) by the named project, opened or created and saved. Any other open project is refused with its reasons (exit 2, nothing changed), and a project already open under NAME stays. The name is read back before anything is saved, and the backup of `dvr-backup` follows at once (`switch:`, `backup:` and `project:` lines). It never calls `CloseProject`, `Quit` or `Delete*`. UNTESTED on a live Resolve.
- `dvr-doctor launch` (limit 150 s) starts Resolve where no Resolve process runs and nothing holds port 1144: detached, with `HOME` set to the account's home folder from the password database, since Resolve started under a session `HOME` opened an empty project database (2026-10-21), waiting up to 90 s for scripting and opening no project. A running Resolve gives exit 0 and no start. It reads no crash record, so after a crash only `recover` starts Resolve, which now also starts it under the account's home. UNTESTED on a live Resolve.
- `dvr-manifest notes --plan PLAN --master FILE --notes FILE --out DIR` maps notes a viewer took by time on a master (one per line: `SS`, `M:SS` or `H:MM:SS` and the text) to the conform plan the master was rendered from. Each note lists every shot, gap and insert that overlaps \[t − 1 s, t + 2 s), since two of 13 whole-second notes on one film fell one shot early (2026-11-02); the new folder gets a PNG of the master at each note and at each listed shot's cut, and `notes.json` keeps the master frame of every note. The master must run at the plan's rate. A real master with a hand-made dissolve is UNTESTED.
- Skill `resolve-assemble-ai-media`: step 1 opens or resumes the run state (`.mz/task/<task>/state.md`, the suite's shared block: `Status` `running`, `blocked` or `complete`, the plan of record, the homes, the plugin versions, the delegation and the holds), starts a missing Resolve with `dvr-doctor launch` and switches an empty `Untitled Project` with `dvr-project`. The timeline rate is stated as the takes' own with its blocker (30 fps blocks every 24 fps take), and the user may object. The plan is approved with **Approve** on a question that names its hash and project, after the review page; an unjudged bind waits for the user's reason, never one the model writes. It teaches the several ledgers, the fit, the take sound, kept attempts, stills, holds, title cards, dissolves, the ducked beds, the audit rows and the review copy.
- The hard rules of every skill: with no project named, or no answer when asked, nothing is written; a pick goes to the user through `AskUserQuestion`, and where nobody can answer (a subagent, `claude -p`, `dontAsk`) the skill stops and names what waits, since silence is never a yes. `resolve-entry` runs the gate again when the last one is over 5 minutes old and a step depends on it (a starting value, UNTESTED), switches an empty `Untitled Project` with `dvr-project`, and routes a burn-in in Resolve's own look to `resolve-render` and a styled burn-in in a platform's safe zone to `resolve-deliver`. `resolve-render` and `resolve-audio` take the target as numbers before the first call and ask for it when the request names none; `resolve-deliver` asks **Deliver anyway** or **Stop** on a preset whose rows are stale, and **Keep one file** or **Make second file** on the size warning of `x` and `linkedin`, delivering nothing more without an answer. `resolve-colour` runs `dvr-backup` before the first `grab_stills.py`, whose still export is a write the hook cannot see, and `resolve-verify` reads only the `claims:` block when `dvr-verify --platform master` judges a ProRes master.
- The skill descriptions were rewritten capability first: what the skill covers, then 'Use when', then 'Not for' with the nearest sibling, and those of `resolve-timeline`, `resolve-entry`, `resolve-render` and `resolve-fusion` were widened again after the first run on them. The trigger evals hold 77 cases (39 that should load a skill, 38 near misses), ten of them new near misses between siblings that share words: a -14 LUFS platform file (`resolve-deliver`, not `resolve-audio`), subtitles burnt into a master (`resolve-render`) or styled in a platform's safe zone (`resolve-deliver`, both not `resolve-captions`), proof of a render (`resolve-verify`, not `resolve-deliver`) and a platform file judged by its specs (the other way), a video file of the cut (`resolve-render`, not `resolve-interchange`) and a timeline file for another editor (the other way), an SRT on the timeline (`resolve-captions`, not `resolve-timeline`), and a batch of AI takes turned into one cut (`resolve-assemble-ai-media`, not `resolve-media-pool` or `resolve-timeline`). Before the rewrite the baseline of 2026-11-03 passed 75 of the 77 cases, one run each on Sonnet: `captions-negative-1` (a title card) did not load its owner `resolve-fusion`, and `timeline-positive-3` (a copy of a finished cut as a new timeline) loaded nothing. After the rewrite 71 of 77 passed, one run each on Sonnet the same day: both baseline misses passed, and six cases loaded no skill at all (`entry-positive-3`, `interchange-negative-3`, `media-pool-negative-1`, `timeline-negative-2`, `timeline-positive-1` and `timeline-positive-2`); the four descriptions widened after that run are not measured again.
- The traps ledger says what 0.10.0 does: its fit entry is `assemble-ai-media-fit-scaling-unrendered` in place of `assemble-ai-media-fit-left-to-project-default`, and its entries on stills, a closing gap, the Rec.709 (Scene) tags and a 24 fps delivery name the looped still, the `timeline_length` warning, the second measured output space and the review profile.
- The guard's prefilter reads the hook input with one `jq` run in place of two: a Bash or Monitor command that cannot reach Resolve is let through in 3.5 ms in place of 5.6 ms (median of 50 runs of `guard.sh` on one machine at load 6, 2026-11-02). Input that is not one JSON object with a text command, such as two documents in a row, still goes to the Python check.
- The guard's Python check loads its log rotation, digest, date and argument-parsing code only when it writes a log line or regenerates its table, so a Bash command that runs Python is checked in 52 ms in place of 60 ms (median of 20 runs of `guard.sh` with `python3 -c pass` on one machine at load 7, 2026-11-02). The log files and their lines are unchanged.
- The guard blocks a call with a reason (exit 2) when its code fails to load, for example on a syntax error, or fails outside its own error handling. Such a fault used to exit 1, which Claude Code does not treat as a block, and only `onFailure: "block"` in `hooks.json` stopped the call.
- `data/contracts/production-package.schema.json` is no longer shipped: nothing in the plugin read it, so each install is 41,385 bytes smaller (the size of the copy at 0.8.0, 2026-11-02) and a change to that contract no longer touches this plugin.
- The input checks of `dvrkit` refuse a `Fraction` where they took any finite real, as those of `falkit` and `dramakit` do: a script that passes one as a spec number, a cover time, a time limit, a look setting or a tempo gets the usual refusal. A number read from a command line or a JSON file is never a `Fraction`, so the commands behave as before.
- Library code that no command, hook or skill used is gone: the modules `dvrkit.findings` and `dvrkit.master_files`; the picture matcher of `dvrkit.frame_match` (`FrameReader`, `best_source_frame` and their helpers; `frame_filter` stays); `stage.run_stage`; `MusicAnalyzer.measure_grid` with `phase_of` and `GridFacts`; `audio_measure.fit_scales` and `worst_blocks`; `beatgrid.snap_to_beat`, `snap_cuts` and `BeatGrid.bar_and_beat`; `picture_metrics.region_mean`; `PlatformSpecs.safe_zone` and `report_only_rows` and `PlatformPreset.level_cap_idc`; `prepare_report.load_report` with the `from_dict` readers behind it; and `prepare_ffmpeg.ConvertResult`, so `FfmpegConverter.convert` returns nothing and its time and stderr are logged as before. Commands and their output are unchanged.
- JSON that `dvrkit` reads now refuses an integer a float cannot hold, such as one of 400 digits, as it already refused `1e400`; a JSON number of more than 4,300 digits is refused as JSON instead of escaping as a plain `ValueError`, and a refusal message names such an integer (`an integer beyond the range of a float`) instead of printing hundreds of digits, inside a size pair or a list too. A size with a side past that range is refused as well.
- Every JSON that `dvrkit` reads goes through its strict reader: the hook input and the config file of the guard, the MCP registrations that `dvr-init` scans, the output of `ffprobe`, the API class table, the traps ledger and the plugin's own manifest. A repeated key, NaN or an integer past float range is refused: the guard's Python check blocks the call with the reason (G14), a broken config file blocks guarded calls and is named, a file of MCP registrations is reported as not valid JSON, and `ffprobe` output is refused by name (`ffprobe printed JSON that is refused for FILE: ...`). A Bash or Monitor command that the `jq` prefilter lets through never reaches the Python check. That `ffprobe` prints a repeated key for a real file is UNTESTED here.
- Internal: the version tests read each contract's version from its schema, the conform, `dvr-prepare` and the reel share one planned layout of a manifest and one rule for the windows a stem dips in, and the mirrored `strict_json` and `validate` modules share one docstring wording with their kin in the other plugins. No output changes.

## 0.9.0 - 2026-11-02

- The bundled review page and its `review-page` schema are at 0.3.0: an attempt of the `fal` section may carry the decision `redraw`, the seconds of a judge finding (`from_s`, `to_s`) and the request a redraw draws again; the section `dvrkit` writes is unchanged.

## 0.8.0 - 2026-11-02

- The bundled review page and its `review-page` schema are at 0.2.0: an attempt of the `fal` section may carry the physical judge's decision and the picture a fix repaired; the section `dvrkit` writes is unchanged.
- The bundled copy of the `production-package` schema is at 0.8.0 (sizes and hidden faces); nothing the plugin reads from a package changed.

## 0.7.1 - 2026-11-01

- The bundled copy of the `generation-ledger` schema says that an entry can stand for a plan request by an adoption; nothing the plugin reads changed.

## 0.7.0 - 2026-11-01

- The bundled copy of the `production-package` schema is at 0.7.0 (the last frame of a take); nothing the plugin reads from a package changed.

## 0.6.0 - 2026-11-01

- The bundled copy of the `production-package` schema is at 0.6.0 (the turn of a face and the view a picture shows); nothing the plugin reads from a package changed.
- `dvr-manifest bind` counts a ledger call that the export gave no `attempt` (a recast of a take, an H3 take) in ledger order, after the earlier calls of its shot, so the newest usable delivery counts; before, a recast and the take it was made from both claimed attempt 1 and the shot was refused as `ambiguous_files`. A recast that failed or does not play leaves the earlier take, with a note.

## 0.5.0 - 2026-11-01

- `resolve-assemble-ai-media` puts the conform plan on the film's review page before the yes that builds it (`dvr-review-page --conform-plan FILE --gate conform`), and the delivered file with its QC after `dvr-deliver` (`--gate render`).
- Assembly manifest 0.4.0 is read beside 0.1 to 0.3: `film_folder` is the folder of the film, relative to the folder of the manifest file. `dvr-manifest bind` keeps the `film_folder` of its skeleton, restated for the folder of the new manifest, and writes 0.4.0.
- With a `film_folder` in the manifest, `dvr-conform plan` and `dvr-prepare plan|apply --manifest` may leave `--out` out: the plan goes to `<film>/resolve/conform_plan.json` and the copies to `<film>/resolve/prepared`, and a name already taken moves to `_v2`, `_v3` and on. `--out` wins when given; a manifest without a film folder, or with one that is not there, ends with exit 2 and asks for `--out`.
- `dvr-deliver MASTER --film DIR` delivers into `DIR/delivery/` under a new name (the film's, `_ID` after it for a platform, `_v2` and on when taken), with the cover and the QC report (`_qc.txt`, or `_qc.json` with `--json`) beside the MP4. `OUT` and `--film` are two ways to say the same thing and are refused together. Without `--film` nothing changes.
- The cover is written under its name as given (`-update 1`), so a film named with a percent sign is never read as a frame-number pattern.
- The bundled copy of the `production-package` schema is at 0.5.0 (film folder, kept generated plates); nothing the plugin reads from a package changed.
- `dvr-review-page` writes the Resolve section of the review page of a film, `review/data/resolve.js`: the timeline from the conform plan, or from the manifest alone, and with `--render` and `--qc` the render and its QC rows. It checks the data against the `review-page` schema when `jsonschema` is installed, and opens the page unless `--no-open`. `--gate ID --asks TEXT` puts the gate the page is written for in the section, and `--message FILE` the whole gate message, so the chat keeps a short summary.

## 0.4.2 - 2026-11-01

- No change of its own; the version follows the suite.

## 0.4.1 - 2026-11-01

- The bundled copy of the `production-package` schema is at 0.4.0 (silent song sections); nothing the plugin reads from a package changed.

## 0.4.0 - 2026-10-31

- Assembly manifest 0.3.0 is read: a shot with `insert_over`, `at_s` and `insert_sound` is an insert over another shot. The cut is the shots that are not inserts, in `order`, and every length and gap check reads that main line; a stem or cue naming an insert counts from the start of the insert.
- `dvr-manifest check` fails an insert whose anchor names no shot (`unknown_reference`), the insert itself (`self_insert`) or another insert (`insert_over_insert`), that ends after the cut by more than half a frame (`insert_beyond_timeline`), whose `transition_in` is not a cut (`insert_transition`) or that continues from a shot (`insert_continuity`), and a shot that continues from an insert (`continuity_from_insert`). `dvr-manifest bind`, `dvr-probe` and `dvr-prepare` handle an insert like a shot of its origin.
- Conform plan version 2 (version 1 is still read, and a manifest without inserts plans as before): `inserts` hold each insert with its video track from V2 up, its frames and its sound mode. Later inserts lie above earlier ones they overlap; an insert that cannot be placed is left out with a reason and the pictures under it show (`insert_past_end`, `anchor_skipped`; warnings `insert_trimmed`, `insert_no_sound`).
- `insert_sound` `under` leaves the sound below as it is, `add` puts the sound of the insert on a lane of its own after the stem tracks, `own` cuts A1 under the insert and puts the insert's sound in the gap; the pictures it covers keep their source offsets.
- `dvr-conform apply` adds video tracks, places inserts as pictures alone, builds A1 in audio-only pieces under an insert that plays instead, reads every piece back and audits inserts (`insert_missing`, `insert_length`, `insert_source`, `insert_unexpected`). The report is version 2 with `inserts` and `inserts_left_out` in `counts`, and its `untested` list names nine things.
- Two ledger entries, both UNTESTED: `timeline-append-picture-only-upper-track` and `timeline-append-video-sound-range`.

## 0.3.0 - 2026-10-31

The version goes from 0.1.0 to 0.3.0 so that the plugins of the suite carry one number; there is no 0.2.0 of davinci-resolve.

- Assembly manifest 0.2.0 is read beside 0.1: `in_s` and `out_s` on a generated shot are the window of its take, and `take_from` names the generated shot whose take a shot shows.
- `dvr-manifest check` and the bind judge refuse a `take_from` that names the shot itself, no shot, a footage, still or title shot, or a shot that itself takes from another (`self_take`, `unknown_reference`, `take_from_not_generated`, `take_from_reuse`), and a window that ends before it starts (`window_range_inverted`); they warn when a reuse names another file than its take (`take_file_differs`) and when `planned_s` is not the length of the window, to half a frame (`window_length_differs`).
- `dvr-manifest bind` gives a shot with `take_from` the attempt, file, sha256 and generation of its take, and every windowed shot its source frames from `in_s` and `out_s`. The attempts of a take are weighed as whole files, then the window is laid on the winner; a window that does not fit a shorter retake is refused (`source_range_invalid`). Frames round half up on exact decimals, so bind and the conform count the same frames.
- The conform places frames `in_s` to `out_s` of a windowed generated shot and holds it to its window, not to `planned_s`; `source_range_ignored` now fires only for a stated range that differs from the window. `dvr-probe --manifest` passes no planned length for a windowed shot.
- Known limit: `dvr-prepare` still keys its copies by shot id, so each reuse gets its own copy of the shared take.

## 0.1.0 - 2026-10-31

- Guard hook with 14 rules, a bash prefilter, a fail-closed launcher and a private audit log.
- API class table generated from the Resolve 21.1.1.10 stubs, with a generator and a coverage test.
- Traps ledger with a schema, a loader, a canonical text form and a renderer for the skills' references.
- 283 ledger entries: measured on 21.1.1.10, researched ones marked `UNTESTED`, and delivery behaviours of ffmpeg reproduced without Resolve.
- `dvr-doctor` (`status`, `preflight`, `probe-build`, `watch`, `recover`) and `dvr-backup`, each behind a wrapper in `bin/` that puts a time limit on it.
- Guard rule G9 asks for `generate_lut` and `update_dctl` as well as `run_script_unsafe`: the first runs Python, the second writes a file Resolve compiles.
- `dvr-init` (`detect`, `plan`, `apply`): finds the Media Storage volumes, the config file and every MCP registration of the vendor's server, flagging those the guard cannot see, proposes the render folders and the permission rules as diffs, and writes only the items approved by digest, keeping each replaced file as `.bak-<stamp>`.
- Skills `resolve-entry`, `resolve-init` (user-invoked), `resolve-python` and `resolve-verify`, checked by `tools/lint_skills.py`.
- Standalone file tools, each behind a wrapper with a time limit: `dvr-deliver` (ProRes master to a vertical H.264 and AAC short with loudness gain, limiter, cover and QC report), `dvr-music-plan` (request for a sectioned music model), `dvr-make-look` (parametric `.cube` look) and `dvr-transcribe` (word-level transcript with a local faster-whisper model). They were ported from one vertical reel built by the author and refuse to overwrite a file.
- `dvr-analyze-music` (tempo, beat steadiness, section levels, hits and loudness of music files against the plan they were made from) and `dvr-manifest check` (an assembly manifest against its JSON schema and the rules a schema cannot state, with `--files` for existence and hashes).
- Library modules `dvrkit.master_facts` and `dvrkit.master_files`: what a rendered master must look like and how to read its pictures and sound back with ffmpeg.
- The assembly manifest schema in `data/contracts/`, shared with the other plugins of the suite through the repository's `contracts/` folder.
- Skills `resolve-media-pool`, `resolve-timeline` and `resolve-interchange`; their code samples were type-checked against Resolve's stubs and run against fakes, never against Resolve.
- Skills `resolve-audio`, `resolve-fusion` and `resolve-colour`, with the same checks on their scripts. `resolve-colour` also carries `measure_stills.py`, which judges a grade from rendered stills (`stats`, `compare`, and `predict` for a LUT cube), and `drx_params.py`, which reads and edits the float parameters of a DRX file offline.
- `dvrkit.timecode.seconds_to_frames` (exact half-up seconds to frames) and `dvrkit.srt` (`SrtCue`, `format_timestamp`, `cues_to_srt`): frame-based SRT text for Resolve import.
- `dvr-probe` and `dvrkit.probe*`: ffprobe facts of media files (frames counted from packets) and 19 shot rules, four that fail and fifteen that warn, also read from the shots of a manifest.
- Platform specs: `data/platform-specs.json` (236 dated rows over 32 sources for six platforms, a `master` preset, three safe zones and an eight-check QA gate) and the loader `dvrkit.platform_specs`; every row goes stale after 90 days.
- `dvr-manifest bind` (a clips folder, a generation ledger and a skeleton to an assembly manifest of what really exists; probes and hashes each file, never overwrites, refuses to write what `dvr-manifest check --files` would fail).
- `dvr-render` (`plan`, `run`, `status`): renders one timeline to a ProRes 422 HQ master and checks the file against the timeline; backup and render-root rules, size estimate, dialog watchdog, `.render.json` report. Tested against fakes and tiny ffmpeg files, never on a live Resolve.
- Conform plan library (`dvrkit.conform_*`): a plan model with a strict JSON round trip and a planner that turns a checked manifest and an optional prepare report into placements, gaps with reasons, stems on tracks, captions and markers, without touching Resolve.
- `dvr-testmedia` (`list`, `clip`, `dataset`, `sheet`): presentable synthetic clips imitating defects measured on 226 real generator files (32 kHz mono AAC, timestamp drift, 846x484, no audio, HEVC 10-bit, the `AIGC` tag, audio length offsets, a truncated file), the datasets `ai-batch` and `footage`, and a labelled contact sheet. Each clip is checked against its claims with ffprobe before it is placed; nothing is overwritten.
- `dvr-verify` checks a finished file against a platform preset (eight checks) and a table of claims (verified, contradicted, unverified); an MP4 box walker `dvrkit.mp4_boxes`; shared `dvrkit.cli_io`.
- `dvr-prepare` (`plan`, `apply`) and the `dvrkit.prepare_*` modules: make media safe for Resolve before import with ffmpeg and never touch an original (PCM sound at the project rate fitted to the picture, silence for a silent clip, constant frame rate for a drifting one, a MOV copy otherwise, stems as WAV), refuse what MOV cannot hold by codec name, and write `prepare_report.json`, which the conform reads.
- `dvr-conform` (`plan`, `show`, `apply`): `apply` builds an approved plan as a new timeline in its own bin of the open project, checks it against the plan before and after saving, parks a failed timeline under a new name, and writes a report and the caption file without overwriting; it takes no backup. Tested against fakes and tiny ffmpeg files, never on a live Resolve.
- Skills `resolve-render` (master renders, the job queue, formats and codecs, audio-only and per-clip renders) and `resolve-captions` (cue rules, transcript to SRT, alignment to a known text, SRT-first import, Resolve's own captions, SRT export); both routed from `resolve-entry`, their scripts byte-identical to checked files and run offline only.
- `dvr-deliver --platform ID`: delivers a master to one platform's preset rows (keyframe gap and closed GOP, level, colour tags, bit rates, loudness and true peak, no edit lists, AAC priming trimmed, oversampled limiter), refuses a wrong length or too little disk before encoding, and runs the preset's eight checks on the file; `--json` prints the report. Without `--platform` only `-nostdin` was added to the ffmpeg calls, which now get no input (`commands.run_with_closed_stdin`). Run on tiny ffmpeg files for all six presets, never uploaded: at 1080x1920, 30 fps `x` and `linkedin` pass with one `video` warning each.
- Platform rows can carry `warn_only` (a note saying why is required): a failure that only such rows ask for is reported as a warning, and the gate runs the check again without them to tell. Two rows carry it, X's `size_max` (S22, a box its own page contradicts) and LinkedIn's `fps_range` (S23, wording that excludes exactly 30 fps, which S24 accepts); values, quotes and confidence are unchanged, the pages behind them were read again on 2026-10-30 except the X help page, which answered 403. Before this, `x` and `linkedin` failed their video check at 1080x1920, 30 fps and `dvr-deliver` exited 1; `dvr-verify --strict` still fails them.
- Skill `resolve-assemble-ai-media`: AI-generated clips to one Resolve cut through a manifest, prepared media and the conform, with the approvals of each step.
- Skill `resolve-deliver`: a platform file from a finished master with `dvr-deliver` and `dvr-verify`, the presets and their age, the AAC remux, loudness, burned-in captions inside the safe zones, AI labels and container tags, and the second delivery for X and LinkedIn. It never uploads. Its platform references are generated from `data/platform-specs.json`, one file per platform (`scripts/render_platform_specs.py`, `--check` for drift).
- `dvr-deliver` grabs the cover before the encode: a cover time past the last frame now stops the run before any video is written, where it used to leave an MP4 without QC behind (exit 2).
- JSON inputs of the tools are read with a 32 MiB cap (`dvrkit.cli_io`); a larger file is refused with its name and the limit. The guard's config file too: one over the cap blocks guarded calls like a broken config.
- `dvr-deliver` gets its output onto a file system without hard links by rename, after a check that the name is still free; it used to fail there after the encode. With `--platform` it probes the master once instead of twice.
- Generated sound reaches the manifest: `dvr-manifest bind` joins a ledger entry to the stem it names (`links.narration_id` to a `voice` stem, `links.cue_id` to a `music`, `sfx` or `ambience` stem), picks the take as for a shot and fills `status`, `file`, `sha256` and `duration_s`; in `dvr-conform plan` a `voice` stem with `lip_sync: true` on a `speech_lipsync` shot is that clip's own speech and is not placed, and a `lip_sync` stem that cannot be one fails the new `lip_sync_contradiction`.
- The plugin ships no MCP server: Resolve is reached through Python scripting only, and `dvr-init` adds no MCP permission rules. The guard still checks the tools of a Resolve MCP server registered by hand under a name with `davinci` or `resolve`.
- Shipped skill text, the trap ledger, the platform rows and code comments no longer cite the author's private working material: identifiers and time stamps of measuring runs, notes, record and repository names became dated source lines (what was measured, on what, when). `tests/test_internal_sources.py` keeps them out of every file the plugin ships, wrappers without a suffix included, and reads a phrase wrapped over two string literals or two comment lines as one.
