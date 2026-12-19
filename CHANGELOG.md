# Changelog

All notable changes are listed here. The format follows Keep a Changelog; versions follow semver.

## [Unreleased]

## [0.49.1] - 2026-12-19

### Improvements

- Document Python 3.11 and 3.14 checks and separate real speech tests from the baseline ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))

### Changes

- Relicense from Apache-2.0 to MIT ([#17](https://github.com/DoctorMozg/mozg-video-plugins/pull/17))

### Fixes

- `make validate` no longer fails on the claude.ai `bin/` folder warning, and still fails on every other warning and error ([#18](https://github.com/DoctorMozg/mozg-video-plugins/pull/18))
- `animation` Prevent raster imports from crashing on Python 3.14. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `animation` Replace migrated scenes and stages atomically. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `animation` Report encoder stalls during the final flush. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `davinci-resolve` Distinguish inaccessible files from missing files in manifest checks. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `davinci-resolve` Treat a trailing dot as an empty extension. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `davinci-resolve` Preserve integer frame rates at 1 fps. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `dramaturgy` Check CLI help, invalid paths and malformed JSON across Python versions. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `fal-media` Detect files rewritten or truncated during uploads. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `fal-media` Handle unbuffered binary reads in the locale test. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `ffmpeg-render` Report encoder stalls during the final flush. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `ffmpeg-render` Preserve integer frame rates at 1 fps. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `publish` Reject missing or incompatible package and manifest versions. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `publish` Count hashtags in upload text and check each title separately. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))
- `publish` Reject duplicate, unexpected and out-of-order chapter lines. ([#19](https://github.com/DoctorMozg/mozg-video-plugins/pull/19), [SGO-155](https://linear.app/sgonai/issue/SGO-155/fix-plugin-review-findings-and-python-314-failures))

## [0.49.0] - 2026-12-03

### Features

- animation: Add take receipts ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))
- animation: Add resumable stage comparisons ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))
- animation: Add coverage for judge-sheet checks ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))
- ffmpeg-render: Add a shared render preflight ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))
- ffmpeg-render: Add reproducible verification receipts ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))
- ffmpeg-render: Show live frame progress ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))
- ffmpeg-render: Add evidence for montage picks ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))

### Fixes

- Preserve the encoded frame count of animation takes when assembled in FFmpeg, including at 23.976 fps ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))
- FFmpeg: Check bound media hashes before encoding ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))
- FFmpeg: Detect unexpected frozen tails ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))
- FFmpeg: Refresh graphics when a declared dependency changes ([f897ff5](https://github.com/DoctorMozg/mozg-video-plugins/commit/f897ff5de432dd16881883f80aa1548cc79b1b0e))

## [0.48.3] - 2026-11-30

### Fixes

- fal-media: Answer a fix's redraw decision with a redraw added after it, so `plan status` and `plan next` no longer wait on it ([72ff9d5](https://github.com/DoctorMozg/mozg-video-plugins/commit/72ff9d57bb84ae530f634d7181bc4e22d5b77e81))

## [0.48.2] - 2026-11-28

### Improvements

- fal-media: Note in `plan check` a Kling avatar take whose `shows.motion` names an action or an end state ([8861c80](https://github.com/DoctorMozg/mozg-video-plugins/commit/8861c80c0b48286a9fa4ac854be10bb3ba5a4a48))

## [0.48.1] - 2026-11-28

### Changes

- fal-media: Note in the H3 skill that a Kling avatar take may burn in subtitles and animates a still ([23aeab2](https://github.com/DoctorMozg/mozg-video-plugins/commit/23aeab2ac12adb4c1975da6a65d9fefb0588586b))

### Fixes

- fal-media: Read a call found in two ledgers once, from its fuller copy, in `ledger export --home`, instead of refusing ([c9ceffe](https://github.com/DoctorMozg/mozg-video-plugins/commit/c9ceffe62e34863aa00d1d45d24a722f0de620fa))

## [0.48.0] - 2026-11-28

### Features

- fal-media: Price and hold `submit_jobs` batches item by item in the guard (reply parsing UNTESTED) ([6dfdd99](https://github.com/DoctorMozg/mozg-video-plugins/commit/6dfdd9919a3f489120665255813ba28ba93da961))
- fal-media: Add Kling AI Avatar v2 Pro, priced by the seconds of its voice ([d8616a0](https://github.com/DoctorMozg/mozg-video-plugins/commit/d8616a05d4d0c0640de54a85c2a417178b1656fc))
- ffmpeg-render: Add `--take-gain FILE`, the level of a take's own sound by shot ([8c8583b](https://github.com/DoctorMozg/mozg-video-plugins/commit/8c8583b62f60d95ada8d4f8faeff9d736c3046c8))

### Improvements

- fal-media: Note in `plan check` that an H3 voice in `target_audio_url` drives no lips ([be49045](https://github.com/DoctorMozg/mozg-video-plugins/commit/be4904548096e75107429a0beb47d1e698f6122d))

### Changes

- Known limit: the lip-sync price still counts a started minute; the billed figure of a settled relip would settle it ([880c880](https://github.com/DoctorMozg/mozg-video-plugins/commit/880c8800be868688525c2f3f30a03b0a097e2fd6))

### Fixes

- fal-media: Stop a measure window from starting after the take's first speech, so a speaking take keeps its first word at the bind ([babd3a4](https://github.com/DoctorMozg/mozg-video-plugins/commit/babd3a483cdef926e73d3dd11fa417f642f0fba6))

## [0.47.0] - 2026-11-28

### Features

- Contracts: Add generation-plan 0.20.0 with `shows.people[].build` ([0eca840](https://github.com/DoctorMozg/mozg-video-plugins/commit/0eca840ca43f89a47e40b3f5bc1630321c5ffeec))
- fal-media: Read `shows.people[].build` in the physical judge (`build:NAME`) ([4db193b](https://github.com/DoctorMozg/mozg-video-plugins/commit/4db193b9c63dfc2c7f504a7486df59637f197faf))
- fal-media: Add a relip on the user's word without a measured offset ([1859a38](https://github.com/DoctorMozg/mozg-video-plugins/commit/1859a3820d5555e7a07bb800b7479a244f1262ef))
- fal-media: Show the root picture on the sheet of a chained fix ([cba8df3](https://github.com/DoctorMozg/mozg-video-plugins/commit/cba8df31e0e3ad4b0dac32cb2ef26b638597cd57))

### Improvements

- fal-media: File `judge fix` and `judge redraw` by the user over takes that already have calls ([4d702e9](https://github.com/DoctorMozg/mozg-video-plugins/commit/4d702e9fcf9a952077a0a402f3a8a074b3a74224))
- fal-media: Name the takes that a user's `judge fix` and `judge redraw` are filed over ([6dc51c4](https://github.com/DoctorMozg/mozg-video-plugins/commit/6dc51c468206638693d7706418ad8265d51dc307))
- fal-media: Read in the guard hook the data folder the CLI pinned in the same session ([98d30b7](https://github.com/DoctorMozg/mozg-video-plugins/commit/98d30b79bfa850f77d283091f6915fdb2320b9b3))

### Changes

- Close eleven reports from a production run of lip-synced takes; one stays open ([7ff08ac](https://github.com/DoctorMozg/mozg-video-plugins/commit/7ff08ac404db4df3327c4beb35c01aaa906f8698))
- fal-media: Known limit: the guard still refuses `submit_jobs` batches (send jobs one by one); holding a batch needs a ledger change and one billed call to learn the reply ([7ff08ac](https://github.com/DoctorMozg/mozg-video-plugins/commit/7ff08ac404db4df3327c4beb35c01aaa906f8698))

### Fixes

- fal-media: Fix relip of a take whose voice is a trimmed file ([188eaa8](https://github.com/DoctorMozg/mozg-video-plugins/commit/188eaa8411a5da60435f49a38abdbfd5648232f0))
- fal-media: Price a lip-sync of local files in `plan check` ([fcb3ee0](https://github.com/DoctorMozg/mozg-video-plugins/commit/fcb3ee051ec2421463f074b34d44279a7cea13be))
- fal-media: Keep the user's fix sentence whole ([a558cf9](https://github.com/DoctorMozg/mozg-video-plugins/commit/a558cf9f0b9f905ba05c8f5e26e49f040f007195))
- fal-media: Keep the first word of a lip-synced take at the bind ([631d42a](https://github.com/DoctorMozg/mozg-video-plugins/commit/631d42a62d47b351035786a63d26782917cdee20))
- ffmpeg-render: Give a custom graphics page its font ([f9713ed](https://github.com/DoctorMozg/mozg-video-plugins/commit/f9713ed851745d57d3a16e13fcedc643c664f950))

## [0.46.0] - 2026-11-28

### Features

- ffmpeg-render: Add the `venetian-blind` transition ([b181079](https://github.com/DoctorMozg/mozg-video-plugins/commit/b1810795cdbd17d33abccb96f865c233d7f00467))
- ffmpeg-render: Add the `template:slam_banner` graphics page ([ee46174](https://github.com/DoctorMozg/mozg-video-plugins/commit/ee46174d3acccbc4f6ef8846ad4903bd5667cbfb))
- fal-media: Add `judge pair --supersede` for a joint retaken on one side ([6b9cbf9](https://github.com/DoctorMozg/mozg-video-plugins/commit/6b9cbf9921cf1e1e63541b63bf0909825c156f12))
- fal-media: Add `ledger derive --step` for a cut that belongs to one request of a shared call ([4e3b631](https://github.com/DoctorMozg/mozg-video-plugins/commit/4e3b631b22c223685bc8b149056100a6c9ce83e9))
- dramaturgy: Add `series plates retire` and `replace` ([69a0e9a](https://github.com/DoctorMozg/mozg-video-plugins/commit/69a0e9a28828c41ab5903a0a99c36c0b2f69064d))
- dramaturgy: Add `narration[].start_s` for a line that starts later in its shot ([9748579](https://github.com/DoctorMozg/mozg-video-plugins/commit/974857970db4a5de22d555ff492eff2ba21a0c94))
- dramaturgy: Add SND-020 for a vertical piece with speech and no captions ([10529c0](https://github.com/DoctorMozg/mozg-video-plugins/commit/10529c0e96b81281f62690a9f9cd8234823e6155))

### Improvements

- fal-media: Keep the stretch the user typed on the same take in a later user pass ([fcc4062](https://github.com/DoctorMozg/mozg-video-plugins/commit/fcc40623f1615a7ff2331684e59ac85405f0ec12))
- ffmpeg-render: Size a portrait end card for the portrait frame ([0b85d42](https://github.com/DoctorMozg/mozg-video-plugins/commit/0b85d426fe2b6f8c2e2b380850724e569b3026b7))

### Changes

- Close ten reported gaps ([7c25c8e](https://github.com/DoctorMozg/mozg-video-plugins/commit/7c25c8e79c404ca8898b4bb9a26d74ee0f95388f))
- Contracts: Move production-package to 0.27.0, additive ([9748579](https://github.com/DoctorMozg/mozg-video-plugins/commit/974857970db4a5de22d555ff492eff2ba21a0c94))
- Contracts: Move generation-ledger to 0.14.0, additive ([4e3b631](https://github.com/DoctorMozg/mozg-video-plugins/commit/4e3b631b22c223685bc8b149056100a6c9ce83e9))
- Contracts: Move series-bible to 0.8.0, additive ([45ec084](https://github.com/DoctorMozg/mozg-video-plugins/commit/45ec084e825dc342e19ac7ca88f0b42ad6ce6a43))

### Fixes

- ffmpeg-render: Plan a title shot that only carries an end card ([69ec910](https://github.com/DoctorMozg/mozg-video-plugins/commit/69ec91058f204a8355a278220243782b68c53022))
- ffmpeg-render: Stop treating black under an end card as unplanned ([0b85d42](https://github.com/DoctorMozg/mozg-video-plugins/commit/0b85d426fe2b6f8c2e2b380850724e569b3026b7))
- fal-media: Skip the gap check of a root take replaced by a passed redraw ([60b8057](https://github.com/DoctorMozg/mozg-video-plugins/commit/60b8057cdaaad5b0f65185ea56b95d01173b803f))
- fal-media: Bind both lines when one voice call is cut into two lines ([4e3b631](https://github.com/DoctorMozg/mozg-video-plugins/commit/4e3b631b22c223685bc8b149056100a6c9ce83e9))

## [0.45.0] - 2026-11-28

### Features

- ffmpeg-render: Add three 1990s DVE transitions, `card-flip`, `spin-away` and `ripple`, for a parody of a cheap local TV ad ([95f49ec](https://github.com/DoctorMozg/mozg-video-plugins/commit/95f49ecfa497b0f3cf0e35b9d5af038b79cd5d6b))

## [0.44.2] - 2026-11-27

### Fixes

- fal-media: Move a request on a redraw, fix, keep or relip when its only calls were proven sent with another input, such as those of the plan before a re-export ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.44.1] - 2026-11-27

### Fixes

- animation: Test the camera against a solid's faces in `stage probe`, so a camera within an open-topped box or a room is no fault; a camera shut in by faces, or nearer a face than the near plane, still is ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.44.0] - 2026-11-27

### Features

- dramaturgy: Add SHT-100, a warning when a generated close-up of a body part holds a character the staging does not place ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Ask `face_shown:NAME` in the judge for a face staged out of the frame (UNTESTED; a hidden face is not asked) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Tell apart in `measure faces` a person with no matched face from faces that match nobody the request shows ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.43.3] - 2026-11-27

### Changes

- fal-media: State in the docs that a redo's reason is the fault seen ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Quote the fault whole in an `earlier_fault` question of a judge sheet ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.43.2] - 2026-11-27

### Features

- animation: Add the `animkit cut` spec key `upper_stub_r` (a round elbow on the upper arm) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add the `animkit cut` spec key `keep_largest` (stray specks dropped) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- ffmpeg-render: Keep a number's `%` or currency sign at the edge of a caption ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.43.1] - 2026-11-27

### Fixes

- dramaturgy: Accept in CAN-004 a library plate of the implicit state `base` for a subject that lists no states ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.43.0] - 2026-11-25

### Features

- animation: Fault in `stage probe` a solid that passes through a card's drawing (`card_cross`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `--every-frame` to `stage probe` to check `card_cross` on every frame ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit stage scale`, which makes a life-size stage tabletop size, keyed focus and lights included ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit stage cards`, which turns an alpha take into a card's frames with its feet point ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit cut`, which cuts a flat ink master into part sheets for `import --key` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.42.6] - 2026-11-25

### Fixes

- fal-media: Count the file records `ledger export` leaves out without the derived files, which could make the warning say -1 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.42.5] - 2026-11-24

### Fixes

- davinci-resolve: Fix `dvr-manifest bind` binding the untrimmed file of a trimmed voice line or cue (`falkit ledger derive --how trim`) in place of the trimmed one; the stem ran past its shot ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.42.4] - 2026-11-24

### Improvements

- fal-media: Name in the refusal of an unpriced endpoint the priced one that differs only by the `fal-ai/` prefix ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- dramaturgy: Renew a ruling in `series ruling record` when a later canon round rewords its finding, so the episode's export is no longer blocked by a finding the owner already ruled wrong ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.42.3] - 2026-11-24

### Fixes

- dramaturgy: Mark a voice stem `lip_sync` in export only when its shot's take carries sound; an animated shot's take is silent, so its line is now a plain voice stem ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Mix with a warning a `lip_sync` voice stem whose shot file has no sound; it was left out of the film and nothing said so ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.42.2] - 2026-11-24

### Fixes

- ffmpeg-render: Keep in a burned caption line a quote or bracket whose partner stays in the line; the edge punctuation cut took one quote of a pair and left the other ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.42.1] - 2026-11-24

### Fixes

- dramaturgy: Take a logo overlay of the brand's logo in `series cast` instead of refusing it as a library logo named 'None' ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.42.0] - 2026-11-24

### Breaking changes

- animation: Move scenes to `scene_version` 2 and stages to `stage_version` 2; version 1 files are refused ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Make each part or object a node that moves, turns and scales with its parent; a stage object resting `on` or `against` another is its child and now turns with it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Make scene keys of x, y, rotate and scale hold the value itself, and stage keys channels: `x`, `y`, `z`, `pitch`, `yaw`, `roll`, `scale`, `opacity` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Take `parent`, `position` and `rotate` on stage objects in place of `at`, `offset`, `lift`, a number `faces`, `pitch` and `roll` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- animation: Add `animkit migrate FILE [--dry-run]`, which rewrites a version 1 file in place with the same poses frame for frame, keeps `FILE.v1.json`, and names each object that now turns with a turning support ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- tools: Add a named shared block, `<!-- shared:NAME:start -->`, that holds a plugin's `data/shared/NAME.md` word for word; the scene and stage references share their Nodes section through it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- dramaturgy: Take in `series close` a loop that the bible already planned for the episode instead of failing on a repeated id ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.41.2] - 2026-11-23

### Features

- fal-media: Add `judge fix --by user --sentence TEXT` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `--drop QUESTION` on `judge fix` and `judge redraw` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Answer the earlier redraw's redo with a later redraw of a chain, so `plan next` can reach "every request is verified" ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.41.1] - 2026-11-23

### Features

- ffmpeg-render: Add `--caption-places FILE`, which moves manifest captions off faces ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Warn in `verify` of a caption over a face and of a logo too narrow to read ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add a price row for ElevenLabs sound effects v2 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Fix findings from two series run on 0.41.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- dramaturgy: Stop giving a plate brief that names its own ground (such as chroma green) the grey backdrop sentence as well ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Report a ledger row written by a newer falkit as needing an upgrade, not as damaged by hand ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.41.0] - 2026-11-23

### Features

- fal-media: Add `falkit plan adopt --call TOOL_USE_ID --step ID`, which lets a verified call made outside any plan stand for one request, so `ledger export` carries the request's links and the edit binds it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Draw `logo` cues (new `logo` template) in `ffkit render` from a bound manifest ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Burn `caption` cues in `ffkit render` from a bound manifest ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Allow an `adopted` ledger row to name no old plan file; an older `falkit` reads such a row as damaged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.40.0] - 2026-11-23

### Features

- animation: Test in the stage probe whether two solids' triangles cross (three-mesh-bvh 0.9.18, vendored); `--json` lists the crossing pairs per moment ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- animation: Stand an overlap warning between two solids only where their meshes cross or one's box holds the other's; cards keep the box test ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- animation: Known gap: faces that only touch count as crossing, so two set pieces placed face to face without a relation still warn ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.39.0] - 2026-11-23

### Features

- animation: Take `pitch` and `roll` on stage objects, set or keyed, about a `pivot` in their own box; the layout keeps the untilted place, so a lever swings about its hub ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Let a stage object's `scale` and `opacity` start below 1, so an entrance can start tiny or hidden ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Report in `animkit stage probe --json` each object's world box at every moment it checks, under `boxes` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- animation: Check a tilted object in the probe against its own support and skip its floats and sinks checks ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- animation: Known gap: a tilted object's box is the box of its turned bounds, so it can be larger than the mesh; overlap warnings about tilted objects are coarse ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.38.1] - 2026-11-23

### Fixes

- dramaturgy: Replace `est_duration_s` with `measured_duration_s`, where `package measure-voice` set it, in the voice stems of the edit manifest (length, the start of the next line of the shot, the caption that writes the line), insert anchors, the reaction window, the caption reading speed, the least target audio of a lip-sync generator, `dramakit view audio` and the review page; the export read only the estimate, so `dvr-manifest check --strict` warned `stem_beyond_shot` on lines that fit their shot ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.38.0] - 2026-11-22

### Features

- animation: Add per-object `keys` on a stage (`at` or `offset`, `lift`, `faces`, `scale`, `opacity`), relations solved on every frame, and card `play` (start, rate, `loop`, `once`, `hold`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `camera.focus` for depth of field from a thin lens, with focus pulls by camera key and a tilted plane of focus; realistic and miniature focus by default ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Check moving objects at their key times in `animkit stage probe` and warn on an entrance from off-frame ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- animation: Make miniature's tilt-shift a plane of focus tilted -45 degrees at f/0.7 instead of a 1.2 px blur by screen row ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- animation: Known gap: miniature's focus strength was set by eye on one stage; on other stages it is UNTESTED; blur follows a stage's real scale, so a set far from the camera blurs little ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Known gap: where a blurred foreground edge crosses a surface that passes through the plane of focus, its blur can be about a pixel narrower on those rows (seen at 6x zoom on a test stage) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- animation: Tone-map looks with post effects in their own last pass; they drew a light rim around objects over a colour background ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.37.1] - 2026-11-22

### Improvements

- animation: Default the room environment to `intensity` 0.5 (an HDRI keeps 1), so a stage's sun casts a shadow a viewer sees; on two stages the sun changed under 2% of the pixels at 1.0 and 52 to 81% at 0.5, the frames about 15% darker ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Print the draw time and fps of `animkit stage render` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- animation: Known gap: the match loop has not been run again since these fixes ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- animation: Draw the ambient-occlusion pass of a cutout card with its own alpha-tested shader; the card drew its whole rectangle into that pass, so a wall behind it showed a dark box around the figure ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Count a prop cut by the frame's edge as a fault in the stage judge (S6) and ask how far the camera stands and how big the objects are in the frame (S2); on a planted crop pair S6 went from a tie to the whole frame ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Set the toon outline to 8% of an object's smallest side, at most 0.025 m, so small props keep their shape ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation, ffmpeg-render: Compare frames in the stage test within the noise of SwiftShader's antialiasing, which varied a few card-edge pixels by up to 17 levels in 8 of 18 paired renders, and stop promising identical software frames in the docs; no GL is bit-exact under parallel load ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.37.0] - 2026-11-22

### Features

- animation: Add the stage file (`stage_version` 1: objects in metres placed by `at`, `on` or `against`, a camera with an intent and keys, sun, point and spot lights, a room or HDRI environment) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit stage check|render`, drawn by three.js r187 in headless Chrome in three looks: miniature, realistic and toon ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Make `animkit takes export` and `takes manifest` read a stage file where they read a scene ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit stage camera REF`, which estimates the lens, pitch, roll and height of a reference frame with MoGe-2 on onnxruntime (pinned weights, `animkit doctor --fetch moge-2-vitl-normal`), or reads fal moge-3's intrinsics; the lens was off by a median of 4.7 degrees on its test set, and the height is a guess ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit stage probe` (objects never seen, a camera inside an object or under the ground, blank frames, page errors; floating, sunken and overlapping objects, scale and exposure as warnings) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit stage compare` (SSIM per region, palette, edges, tone) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit stage judge sheet|record` with the `stage-judge` agent, calibrated on 4 planted pairs (recall 4 of 4) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add the `anim-stage` skill; `anim-shot` and `anim-render` point to it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add prices for Hunyuan 3D 3.1 Rapid, Tripo H3.1, Meshy T2.5, fal moge-3 and SAM 3D ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Inspect each GLB (triangles, texture sizes, compression, size) in `falkit fetch` for a stage ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add the `fal-assets` set-pieces reference (source image, model per job, face caps, a three-model bake-off on one prop, n=1) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- contracts: Add `three/`, which holds the vendored three.js r187 and its addons for animation and dramaturgy ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- contracts: Add `weights.json`, which pins MoGe-2 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- ffmpeg-render, animation: Draw WebGL in a graphics page on the graphics card when Chrome finds one and fall back to SwiftShader with a warning; `$FFKIT_GL` set to `gpu` refuses the fallback and `software` forces it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render, animation: Stop a graphics render only when its encoder stalls, not after a fixed time ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- dramaturgy: Take three.js for the blockout from `contracts/three/`; its output is unchanged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Known gap: the match loop ran once per look on 2026-11-22 (6 rounds each, 17 judge runs) and none of the three stages reads as its reference yet; the room light drowns the sun, the judge does not count an object cut by the frame edge, and the toon outline swamps small props ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Known gap: the probe measured turned boxes by their world box until the last commit of this release ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.36.2] - 2026-11-21

### Breaking changes

- dramaturgy: Name answer files `open.runK` and `probes.runK` in every arm of the blind viewer round; rounds written before must be run again with `viewer view` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- dramaturgy: State in the blind viewer round an open answer as stating the brief's outcome when it gives the outcome's main feeling, thought or action; detail clauses may be missing ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Give the narration arm one open run per probe run, and take the outcome and open coverage by the majority of runs ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: A live calibration of 2026-11-21 found one false alarm in four films from a grader that wanted every clause ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Both changes are UNTESTED live ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.36.1] - 2026-11-21

### Breaking changes

- dramaturgy: Run `viewer key` again for old keys ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- dramaturgy: Stop asking an outcome probe in the blind viewer round, which was answered `cannot_tell` in every calibration film ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Mark in the grader whether each open answer to "What is the point of the film?" states the brief's outcome, and report a narration that misses it as a finding (UNTESTED live) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.36.0] - 2026-11-21

### Features

- dramaturgy: Make each stage skill invoke the next running stage after its hand-over unless a gate stops it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit shots set` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add TIM-025 (explainer poster frame) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SCR-043 (chapter dividers) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add CAN-018 (next-episode card) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add series-bible 0.7.0 `format.next_card` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add production-package 0.26.0 `brief.brand.clear_zone`, exported to the manifest ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add `ffkit graphics still` and `ffkit graphics keepout` (pages sampled through the shared renderer's new `sample`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add `render --review-crf` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add `render --refresh-graphics` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add verify `stem_short`, `music_ends_early` and `poster_solid` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add assembly-manifest 1.8.0 `project.brand.clear_zone` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: List post overlays (`--at`) and design facts (`--facts`) in judge sheets ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: List text running past the frame edge in judge sheets; the anim-judge reads these lists ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- publish: Add upload-listing 0.2.0 (declared series, Short tags, category id) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- publish: Add `--script` and `--earlier` with several files ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- publish: Add the `listing-pick` agent ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit media split` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Name its price source in `falkit estimate` and show fal's saved quote with a mismatch line ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Fix findings of three earlier productions (two cartoon series and a product explainer) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- animation: Draw zooms in judge sheets for figures under an empty group holder and shoulder tiles on scaled arms ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Stop TIM-018 holding a shot broken by inserts against its whole length ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Make SHT-085 and the export agree on where a second voice line starts ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Make PKG-011 name a stale finding ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- publish: Stop LST-012 flagging a series line's numbers in any language ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Keep a `get_pricing` answer for several endpoints ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.35.0] - 2026-11-21

### Features

- ffmpeg-render: Add `ffkit viewing MASTER --out DIR` and the film-viewing contract 1.0.0 (transcript of the mix, timed contact sheets) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add a blind viewer round, in which a judge that never sees the package reads the words heard in the finished film and its answers show which meanings the narration carries: `dramakit viewer key|ask|view|grade-sheet|gate` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add the `drama-viewer` (blind) and `viewer-keeper` agents ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add the `viewer.md` reference of drama-review and a calibration board with a live test ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- ffmpeg-render: Make `jsonschema` an optional requirement ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.34.0] - 2026-11-20

### Features

- animation: Make `animkit takes manifest` pick the newest take of a folder, so a film of animkit takes reaches ffkit without hand glue ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Make `animkit takes manifest` read `--stems FILE` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Make `animkit takes manifest` write `project.series` from `--series` and `--episode` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add a chain test that renders takes through `ffkit render` into the series folder ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add uniform `scale`, `show` and `hide` actions ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add stem `target_lufs`, `filter: phone`, `trim_from_s`, `fade_in_s`, `fade_out_s` and `loop` (assembly-manifest 1.7.0), so ffkit mixes stems the way five productions had scripted by hand ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add `--graphics-cache DIR` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add file overlay `w`, `h` and `fit` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add progress lines per pass ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add `ffkit verify --graphics` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add a `frozen_without_voice` warning ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit note --failed` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit judge keep` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add the speech check at an H3 fetch ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- ffmpeg-render: Report `unplanned_freeze` as one warning per shot, so verify speaks per shot ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Plan holds under graphics ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Move assembly-manifest to 1.7.0, owned by ffmpeg-render; dramaturgy writes it, davinci-resolve reads it and ignores the stem processing fields ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Drop `dvr-deliver` from the `next:` line ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Record `facing: center` as `camera` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- ffmpeg-render: Fail `verify` on a voice stem cut at the film's end ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Accept touching moves ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Land a held key on an odd frame on twos on its frame ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Draw zero-height art under `boil` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Measure a group part by its children ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.33.0] - 2026-11-20

### Features

- animation: Draw in a part's `image` a painted PNG, JPEG or WebP layer from the scene's folder, with depth, camera, blur and visibility masks like any part ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit depth`, which writes a 16-bit relative depth map with Depth Anything V2 Small (Apache-2.0) on onnxruntime, an optional package; the 99 MB model is pinned by size and SHA-256 and fetched only by `animkit doctor --fetch depth-anything-v2-small` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit panel split`, which peels a flat panel into layers from its clean plates, guided by depth, and writes a multiplane scene with a push in; `anim-shot` walks it in `references/panel-depth.md`, with a pan bound that shows no edge ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add a scene's `effects`: camera shake, haze by depth and film grain, each a pure function of time and seed ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- ffmpeg-render: Write an episode of a series from `ffkit render` into a folder named for its `series_id` under `--out` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Contracts: No contract changed shape; the shared weights pins gain one model ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.32.0] - 2026-11-20

### Features

- fal-media: Add `falkit allow-once CALL [--reason TEXT]`, which records a yes given in the chat to a refused call; the identical call may then run once within 30 minutes, caps still in force ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Refuse in the `auto` and `bypassPermissions` permission modes a call the guard would ask about, as `ask_unheard`, and tell the agent to ask with `AskUserQuestion`; in auto mode a hook's ask ran the call with no prompt (2 calls, 2026-11-19 and 2026-11-20); other modes ask as before; whether a prompt shows in the default mode is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Flag in `rig check` a limb sheet more than twice its parent's size ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Place a pivot within 40 px of its joint ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Measure in import a keyed sheet's ground before keying and refuse one far off the key ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Carry in `tempo.qwen3_tts` three built-in voices (2.69 to 3.10 words per second, 14 lines, 2026-11-19) beside the one cloned voice ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Contracts: No contract changed shape ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.31.0] - 2026-11-20

### Features

- dramaturgy: Add SHT-099, an error with no waiver that stops, at the shots stage, a generated shot held tight in a place with no close view and no first frame drawn over the plate; `falkit plan check` refused such a take only after export ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media, ffmpeg-render, animation, dramaturgy: Put measured numbers, with source, population and date, in place of UNTESTED claims, the late results of the UNTESTED pass in the docs ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: No contract changed shape ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.30.0] - 2026-11-19

### Improvements

- ffmpeg-render: Warn in `reframe --box` when the tracker loses the box for good ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Set the series luma limit to 10 (was 3) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Read British and American spellings in `dvr-transcribe --check` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Read more vehicle motion in SHT-092 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Read WebP and TIFF EXIF, XMP and IPTC in the location check ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- All plugins: Put measured numbers, with source, population and date, in place of UNTESTED claims; the claims still open are marked UNTESTED in the docs ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: No contract changed shape ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- ffmpeg-render: Play in order the shots of `fadeblack`, `fadewhite`, `dip-black`, `dip-white`, `flash` and `zoom-punch`, which showed the next shot first ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Burn captions with complex shaping (Devanagari conjuncts form) and drop letter spacing for Arabic and Indic text ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Fix judge-sheet frames that were up to half a step later than their labels ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Measure art under `translate`, `scale` and `rotate` in `rig check` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Print 30% once in `scene visibility --help` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Read Resolve's files under the account home in `dvr-doctor recover` and its log ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Block timeline sizes Resolve cannot set in `dvr-conform plan` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Accept a rate-rounded audio length in `dvr-tracks apply` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Write only the text inputs of title macros ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Skip in CAN-001 an exit the episode records itself ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Skip verbs and body words in CHR-033 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.29.0] - 2026-11-18

### Features

- animation: Add `animkit scene visibility`, which lists a part that moves while hidden, flickers or never shows ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Flag raised rest arms and sleeve stubs in `rig check` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `import --rest` to set a rest turn ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `animkit judge sheet` and `judge record` with the `anim-judge` agent, dispatched by `anim-render`, a judge for animated takes from a second field report of the same 60 s cutout cartoon ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add a part's `draw_in`, which paints it among an ancestor's children, so a forearm can cross in front of the torso ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- animation: Prefix the ids of mask panes on one page, so a clipped part is measured in every pane ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.28.1] - 2026-11-18

### Features

- animation: Add `animkit takes manifest` for a film of takes alone, rendered by `ffkit render` with no package or bind (from a field report of a 60 s cutout cartoon made with the suite) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `import --mirror` for an off-hand limb ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `walk` on one-piece legs ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add a part's own `scale` and `rotate` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- ffmpeg-render and animation: Follow symlinks in the page renderer, which served no file under a symlinked folder (`..` still cannot leave a mount) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render and animation: Fail the render when a page's script is missing or throws; the page renderer rendered blank frames with exit 0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Settle a sound billed by the second (ElevenLabs sound effects) at the asked length when its file runs that long, where its worst case stayed held ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation docs: Say that moving a pivot means moving `at` with it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation docs: Say that part ids are lower case ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.28.0] - 2026-11-18

### Features

- animation: Add the `animation` plugin, a release for classic animation: it draws a shot from a scene with `animkit` on this machine, and brings basic animations and cartoons made the classic way, without fal's generative networks ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add `bin/animkit` (`doctor`, `scene check`, `render`, `lipsync`, `inbetween`, `import` with `--key` and `--palette`, `rig check`, `takes export`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add the skills `anim-rig`, `anim-shot` and `anim-render` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Add cutout rigs with pivots, mouth and eye sets, the principles as presets, Rhubarb lip-sync, a multiplane camera, motion graphics and kinetic type, and drawn frames with exposure sheets and in-betweens ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Take art as SVG, as PSD layers or as keyed PNG part sheets that an image model drew, flattened to the film's palette on import ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `engine: animated` and `animation.technique` on a shot and a character's `rig` (production-package 0.25.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Leave the take of an animated shot out of the generation plan, render it by animkit, export it as a ledger and bind it beside fal's takes in one manifest that Resolve and ffmpeg-render read ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Read in SHT-045 a continuation across the fal and animated engines ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Take several ledgers in `dvr-manifest bind` and write each take's `generation.provider` (generation-ledger 0.13.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Note in `falkit fetch` each glTF extension a GLB requires, such as Trellis 2's WebP textures ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media, davinci-resolve, dramaturgy: Write review-page 0.12.0, which adds the `animation` section ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Make its page renderer a synced copy of `contracts/pagerender/`, shared with animation ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Drop in the guard the 20 library writers the fal server replaced and point polls at `wait_for_jobs` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: production-package goes to 0.25.0, generation-ledger to 0.13.0 and review-page to 0.12.0 (all additions); the other contracts stay ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Test with two films (2026-11-18, $0.26 on fal): a lip-synced showcase and a fox rigged from six Nano Banana part sheets ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Whether the lip-sync reads as the words when heard and how the fox's joints look at full size wait for a person to watch the films; AI-art parts beyond that one character are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- animation: Run a paid trigger eval of the three animation skills: 14 of 15 cases met (44 of 45 trials, $2.80); the case that missed fired the right skill and then chained into anim-rig in a session limited to the Skill tool ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.27.0] - 2026-11-15

### Features

- dramaturgy: Plan an ad's deliverables, not only its story: a call to action with its link, legal supers, a brand kit, the product and its packshot, cut-downs and aspect versions ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add ad fields in the brief and the package, PKG-021 to PKG-023, CHR-036, SCR-042, SHT-097, SHT-098, TIM-021 to TIM-024 and SND-019 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `package export --assembly-manifest OUT --version ID --aspect RATIO` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add ad guidance in the brief, bible, shots, audio, review and package skills ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Draw end cards and legal supers from the manifest inside the safe area of each placement ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add the `legal_super` template, `data/aspect_safe.json` and `ffkit reframe-film`, which reframes the master's takes for another aspect ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- publish: Add LST-016, the call-to-action link in every description and caption ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Check and keep in `falkit fetch` the files of a 3D call (GLB by its layout; OBJ, MTL, FBX, USDZ by their opening) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Price and pin Trellis 2 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Let `search_request_history` through the guard as free, and make the guard know the 23 other tools the fal server lists (17 free readers, 5 library writers asked, `send_feedback` denied) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit judge ingest`, which files a judge agent's answer and lists the sheets left in waves; judge sheets print an answer skeleton ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- davinci-resolve: Read assembly-manifest 1.6.0 and mark end-card and legal cues as markers ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Take `low` and `high` in SHT-004 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Name in CHR-015 the voices it knows ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Say in TIM-009 how many words to cut ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Stop refusing judge answers for slips that break no verdict ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Refuse ElevenLabs Music v2.5 chunk lines over 200 characters ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Take a scale tag as printed in `review --code` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Quieten ledger notices ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Contracts: production-package goes to 0.24.0 and assembly-manifest to 1.6.0 (both additions); the other contracts stay ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: The hold of a legal super rests on BCAP guidance, the shortest cut-down on Google Ads Help, and the safe areas on YouTube's and Meta's pages (all read 2026-11-15); TikTok's safe area comes from a third party and is UNTESTED, and the whole ad path is UNTESTED on a real ad ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Release the judge's answer skeleton and `prop_shape` under a waiver, UNTESTED against a calibration round ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Run a paid trigger eval of the six dramaturgy skills the ad work touched: 43 of 45 cases met (2026-11-15); the two that missed fail the same on 0.26.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render, publish: The ff-render and publish ad cases were not run with a model and stay UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.26.0] - 2026-11-15

### Features

- dramaturgy: Draw a place's floor plan as grey-box blockouts: floor plans of a place (production-package 0.22.0, series-bible 0.6.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit blockout render` and `doctor` (three.js 0.187.0 vendored, optional playwright) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Stage each face's eyes: eyelines (`eyes`, `looks_at`, production-package 0.23.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add props held by a character (`positions[].by`, production-package 0.21.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add judge questions on the set and staging, asked by the physical judge from blockouts and eyes: `set_layout`, `facing_whom`, `eyes_off_lens`, `eyes_to_lens` and `prop_shape` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `held_track` for a held prop ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit ledger derive` for a file made from a take ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit measure speech` (YAMNet) for unplanned talk ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit review --by agent --use` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add generation-plan 0.17.0 to 0.19.0 (`held_by`, `in_frame` faces, `shows.extras`, `blockouts`, `eyes`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add eased template motion with `counter` and `end_card` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Refuse in `plan check` a take of a set drawn from words alone ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Count in `plan check` a plate of the same floor plan under another name ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Refuse in `plan check` fields fal takes only beside another and `has_audio: false` on H3 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: File a job fal refused after submit as `failed` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Allow in `extra_person` the people the prompt asks for (its round held) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Treat a lost prop picture as unverified ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Bind a crop of a take in the take's place ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Fail the check on a last voice stem past the pictures ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Say in `plan` and `render` which cues go undrawn and how much of a voice stem is cut ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Contracts: generation-plan goes to 0.19.0, production-package to 0.23.0, series-bible to 0.6.0, generation-ledger to 0.12.0 and review-page to 0.11.0 (all additions); assembly-manifest 1.5.0 and song-analysis 0.2.0 stay ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: In one 12-shot ad (2026-11-14) judges passed takes whose set contradicted the plan and the shot before, and a woman speaking into the lens with her back to the man she addressed; the new set and staging questions come from that run ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Calibration rounds of 2026-11-15 on fresh takes of that ad, labelled before judging: `set_layout` and `facing_whom` held (6 of 6 held-out fault rows caught, 1 of 8 control judgements failed), `eyes_off_lens` held (3 of 3 fault rows, 0 of 8 controls) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: `prop_shape` caught props that drifted from their pictures but passed every prop the prompt renamed for the shot, and is released under a waiver, UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: `eyes_to_lens` is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.25.0] - 2026-11-14

### Features

- Contracts: Add generation-plan 0.16.0, an added field: a request's `context` may carry `prompt_chars`, the characters of its prompt; `dramakit` writes it beside `prompt_words`, and `falkit` reads 0.1 to 0.16 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Count prompt budgets in characters and raise them: in 814 judged calls of the plugin's own films (H3 327, Nano Banana 484; journal, 2026-11-14), with the film and the picture count held, each 1,000 characters moved the odds of a pass by about x0.8 (not significant) while each reference picture moved them by x0.67 to x0.78 (significant), so the text budget rose from 250 words (about 1,450 characters) to 3,000 characters and the cap of 4 pictures stays ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Set a soft budget of 3,000 characters for a take on references and a first frame; over it SHT-089 warns with the characters of each part and the prompt is sent whole ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Trim in the exporter only past a ceiling of 6,000 characters, under MiniMax's 7,000 for H3, in the same order as before ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Cite the journal analysis and the vendor limits in SHT-089; keep CHR-034's 40 words of anchors with a new reason ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Cap the prompt writers at 3,000 characters for every model (`max_chars` in `data/writer_profiles.json`, `max_chars`, `draft_chars` and `aim_chars` in the brief), and refuse by characters in `falkit write check` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Drop the word range of the plates reference, and give in the recast reference its 2,000-character prompt limit and fal's advice to leave the prompt out or keep it to one line ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0 and song-analysis 0.2.0 stay ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Cover every new path with tests; the budgets are UNTESTED as thresholds ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.24.0] - 2026-11-14

### Features

- fal-media: Add a `Run contract` line to the run state of `fal-run`, written when the run opens from `dramakit autonomy <Package>`, or from the user's own words for a plan written by hand; each round reads the line, so the takes mode survives a compaction ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Mark in `ffkit cuts check` a cut that clips nothing but sits under 60 ms (`--guard-ms`) from a word as `tight-out` or `tight-in` and warn under the table; the exit status does not change ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Drop expired and damaged lines from `plan_offers.jsonl` whenever an offer is written, so it no longer grows with every `plan next` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Drop in `ffkit captions cards --words-time output` each word whose middle lies outside every voiced shot and name it in a warning, so a word heard over a voice-off shot becomes no card ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Contracts: No contract changed shape (generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0 and song-analysis 0.2.0 stay) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Keep the 0.23.0 run contract through a compaction, bound the guard's offer log, and close two field reports of a phone-footage reel build ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Cover every new path with tests; the live effect is UNTESTED where an entry says so ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.23.0] - 2026-11-14

### Features

- dramaturgy: Add `dramakit autonomy PACKAGE`, which shows or records the run contract in `autonomy.json` beside the package: gates `every`, `brief-and-final` or `final-only`, takes `every` or `flagged`, findings `ask` or `auto-fix`, with the user's words; `drama-brief` asks it once per film ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Record in `plan_offers.jsonl` of the fal-media home each input `falkit plan next` offers, with its worst case ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- dramaturgy: Merge in `dramakit gates` the questions of a row by the run contract: `brief-and-final` keeps the first question and asks every later gate once at the package, `final-only` asks every gate once there; drama-story and drama-bible ask nothing when G2 is merged into the last gate ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Hand under `findings auto-fix` a proposed Fix of `drama-review` to its owner without a question (`Fix (run contract)`); Waive, Dismiss and Resolve proposals are asked, up to four per call ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Give consent to upload by default; no skill asks before an upload and the reply names each file that went up; the series-bible consent stop of `falkit upload` and `plan check` stays ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Stop the guard asking "more than half of what remains" for an input `plan next` offered in the last 24 h, when its price is within the worst case shown; the confirm threshold and the caps are unchanged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Ask in `fal-run` under `takes flagged` only about flagged takes, prefilter fails and picks; a clean take keeps the judge's pass, and Go or Stop is asked only with another question or a layer over the shown estimate ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Cut the approval prompts of a film run: in the transcripts of one film workspace, 286 of about 416 answers to a question that offered a recommended option took it (read 2026-11-13) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: No contract changed shape (generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0 and song-analysis 0.2.0 stay); the run contract is a file of dramaturgy's own, not a contract ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Cover every new path with tests; the effect on a whole film run is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.22.1] - 2026-11-13

### Breaking changes

- davinci-resolve: Remove `dvr-analyze-music --plan`, `--bpm` and `--json`, a clean break: use `ffkit music check-plan`; librosa left the requirements ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- ffmpeg-render: Add `ffkit doctor weights [--fetch beat-this-final0|yunet-2023mar]` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add `ffkit music check-plan` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Draw frames of a video reference in the judge sheet ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Accept `judge record --by agent` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make `plan next` wait on a decided redraw (exit 5) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add a shared media-probe module (`contracts/mediaprobe`) and a shared weights module (`contracts/weights`), vendored with a sync check ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Price a local motion reference in `estimate --plan` by its measured length ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Read a declared look in the colour_holds judge question and fail a drain by default ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Give each hook in davinci-resolve, dramaturgy and fal-media hooks.json one `command` string and no `args`; both forms ran in Claude Code 2.1.322; Codex is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: The 0.22.0 line saying the Beat This! weights come from `dvr-doctor` is superseded; `ffkit doctor weights --fetch` fills the same cache ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: No contract changed shape (generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0 and song-analysis 0.2.0 stay); two vendored modules joined `contracts/` (`mediaprobe`, `weights`) and are not schemas ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Fold fixes from the 0.22.0 field reports: hook command strings, fal-media judge and estimate gaps, ffkit weights and music-plan check, a shared media probe ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Cover every new path with tests; the live effect is UNTESTED where an entry says so ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Queued: a held-prop question was tried for the judge and reverted because it did not catch the case it was written for; a scan-side check is queued ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.22.0] - 2026-11-12

### Breaking changes

- ffmpeg-render: Remove `ffkit reel snap`, a clean break with no compatibility path: use `ffkit cuts check` and `ffkit cuts snap` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Remove `loudnorm` from the reel and delivery path ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Remove `dvr-analyze-music --downbeats` and `--hits-share` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Drop the Beat This! packages (`beat-this`, `einops`, `soxr`, `rotary-embedding-torch`, `tqdm`) from the requirements ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Move beat and downbeat analysis to `ffkit beats`; `dvr-analyze-music` reads its file with `--beats FILE`, and the Resolve-side skills point at `ffkit beats` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- ffmpeg-render: Add `ffkit cuts check` and `snap` (decay-aware cut points on the frame grid, no-room and overlap cases reported) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add a 40 ms fade at a phrase end ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add speech islands and a voice cut ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add music sections with a bed plan (`fit --length`, `--drop-at`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add reel `titles` and `labels` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add `render --master prores|dnxhr_lb|none` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add per-language words for a card with no end ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add 12 trigger evals for the two skills (12 of 12 passed, one run, no ablation) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add a shared ffmpeg runner (`contracts/mediarun`), vendored into all five plugins with a sync check; every plugin reports a missing program the same way ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- ffmpeg-render: Fit loudness by trial AAC encodes of the delivered file (gain and limiter ceiling) instead of `loudnorm` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Apply the limit on the legal range after the caption and title burns ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Write dips, fades, flashes and zoom punches as written-out expressions with peaks on the cut ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Tone-map HDR sources or refuse them ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Stop `verify` flagging colour jumps between shots of one source, and warn on loudness, true peak and a voice cut that is too short ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Stop light commands importing numpy or opencv ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Count reference images per shape in the H3 Max token estimate (1,824 for the shapes measured), and count an insert's reference images at that figure (UNTESTED for inserts) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Drop from a review record judged findings whose quote is gone from the package ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Shorten the exporter's role sentence for whole-person pictures (UNTESTED on fal) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Say "is not on the PATH of this run" for a missing program in every plugin ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0 and assembly-manifest 1.5.0 stay; the `song-analysis` description now names `ffkit beats` as a writer and its shape is unchanged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Cover every new path with tests; the live effect is UNTESTED where an entry says so ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.21.0] - 2026-11-12

### Features

- ffmpeg-render: Add the `ffkit-reel/1` edit format with `render`, `plan` and `verify` and a phone voice chain with two-pass loudnorm ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add `ffkit captions` (faster-whisper on the GPU with a CPU int8 fallback, corrections, cards, a check against the voice, `doctor`, `--download-model` as the only model download), mandatory for vertical video with speech ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add a static font roster (54 faces, 31 families, Latin and Cyrillic, OFL) with `ffkit fonts` and a font guard ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add text styles by look and safe zones ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add a transition grammar, `peak_at` beat placement, J and L cuts, four new effects and `ffkit transitions suggest` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add an opt-in speech mode for `scan` (`--mode speech`; it did not beat motion ranking on the one clip measured) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add `ffkit music` (Openverse search, per-use licence policy, licence record, Jamendo `get` for personal use only, `fit`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add a speech-led product reel example and a rule against a commercial song without a licence ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add the optional dependency `faster-whisper` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Say in `fal-assets` and `fal-run` to call `submit_job` once per job; the batch tool is refused by design ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy, davinci-resolve, publish and the suite bundle: No change of their own; versions move with the suite ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: No contract changed (generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0, assembly-manifest 1.5.0 stay) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Cover every new path with tests; the live effect is UNTESTED where an entry says so ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.20.0] - 2026-11-12

### Features

- ffmpeg-render: Add the new plugin (`ffkit`), which renders the bound edit manifest with ffmpeg alone, a ProRes master and an H.264 review file, then `verify` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add grading (.cube, CDL, looks, shot matching) and a catalogue of transitions and effects ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Lay HTML/CSS/SVG/canvas graphics as alpha overlays through headless Chrome ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add a montage chain from long footage (`scan`, `reframe`, `beats`, `beatfit`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add the optional Python dependencies `numpy`, `opencv-contrib-python` and, optionally, Beat This! (`torch`, `beat-this`, `einops`, `soxr`, `rotary-embedding-torch`); the render path needs none ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- ffmpeg-render: Add the skills `ff-render` and `ff-montage`, UNTESTED with a model; films of 100 shots or more are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add Kling motion control (v3 and v2.6, pro and std) as video requests, billed by the reference's seconds ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add prices for nine post endpoints ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add restage advice after a failed redraw and a note on a chain over the redraw cap ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Note in `plan check` a request whose `shows` copy another shot's place ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `review --keep` on a lone take and `review --step` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `brief.allowances`, `shots[].camera.hold_required`, `narration[].measured_duration_s` with `dramakit package measure-voice`, a producibility class per shot (`dramakit producibility`, SHT-095), CHR-033 (recurring objects without a prop, place or character) and CHR-034 (anchor words over 40) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add series-bible `format.wordless`, `text_mode`, `youngest_viewer_age`, `inserts` and a world-rule `exception` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add grading of every video track ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Take in `dvr-deliver` the `ffmpeg-render` master for its review profile ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Ask a size pair only where both subjects can be in the picture, and make an unverified size answer a warning ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Ask in a redraw sheet one question per earlier fault and a mid-turn shape question ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Give the take and still writers a word-cap block ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make a static shot's drift critical only where a hold is required ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Skip numbers already used in redraw, fix and relip ids ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Never cut identity facts in the export trim, and keep an over-budget prompt whole, flagged by SHT-089 with a breakdown ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Export a slow push-in for static shots without `hold_required` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Send face-out shots image-to-video from a generated first frame ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Fire the printed-prop rule only for a printed item ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Contracts: generation-plan 0.15.0, production-package 0.20.0, series-bible 0.5.0, review-page 0.10.0 (see `contracts/README.md`); assembly-manifest stays 1.5.0 and is now also read by ffmpeg-render ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Cover every new fix with tests that fail on the old code; the live effect is UNTESTED where an entry says so ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Three judge wordings were waived for this release: the reworded text has not been run in a calibration round ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Fix a wave of field gaps from earlier films ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- davinci-resolve: Bind a kept stretch whole ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Map QC words from other vocabularies to one ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Name the joints that wait on stale records in the judge backfill ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Name the questions that differ in a refused judge answer ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.19.2] - 2026-11-10

### Features

- dramaturgy: Add `dramakit review decide ... resolve` for a finding the owner's fix cleared without changing the quoted text; it needs a note, is refused while the package is unchanged since the round (findings now carry `judged_sha256`), clears the export gate, and reopens if a later round finds the same thing ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Move production-package to 0.19.0 (both new fields optional) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Document the canon re-check inside a round as the route when a fix after round 2 stales `tail.canon`; the export refusal names it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Warn in `dramakit check` (CAN-004) of each fact the episode establishes about a subject the series bible lacks, through the check `series close` refuses on; the warning holds no export ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Draw a plate of a printed prop (a card, licence, ticket or page in its brief or spec) whose brief forbids text, built on a source photo, from the brief's words with no photo sent, because an edit of a photo of a printed item copied the item and its lettering ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add CHR-032, a bible-judged rule for a spec that excludes a component yet names a part on it ("no bonnet" with a bonnet ornament); its catch rate is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Set `tempo.qwen3_tts` to 2.437 words per second, measured on 6 takes of one cloned voice (UNTESTED on others); TIM-015 still skips qwen3_tts ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add the judge question `part_placement` (a named part drawn away from its place fails) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add the judge question `copies_reference` (a picture that copies its reference goes straight to a redraw that drops the `@file` references, never to another edit); catch rates of both questions UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- dramaturgy: A plate already redrawn from a blanked copy of the photo is changed by a re-export; keeping it means pointing the request at the blanked copy by hand, as no package field marks a file as blanked (UNTESTED beyond one card) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: The reworded judge text of the static-camera, size and ratio questions is UNTESTED against a calibration round (waived 2026-11-10) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Fix field gaps from a series episode run on 0.18.2 and 0.19.1; cover every fix with tests that fail on the old code; none is measured on a live film yet, which stays UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- dramaturgy: State in an insert the positions in force at the shot it is cut over (`insert_over`), not those at the end of its scene ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Order inserts after every master; their prompts used to place props where a later shot leaves them ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Keep a short body core (kind, the first clause of the build, any clause that names body parts such as heads, horns or a machine body) in a prompt over its word budget that cuts people to their clothes; a two-headed animal had lost its second head from the prompt ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Let a prompt stay a little further over its budget, and say so in its note ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Stop describing the face, hair, age or expression of the person in a shot with the face out of frame ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Leave one full stop, not two, in a view of a place whose spec and light were dropped as sentences of their own ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Keep a review quote shorter than three characters when it is the whole value at the quoted path (such as a fact id); decision keys are unchanged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Stop `dramakit view --out` replacing its own earlier view silently when the content differs; pass `--replace` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Accept a voice embedding (`.safetensors`) in `falkit plan check` and upload by its layout instead of sending it to ffprobe; a broken one, or one on a field that takes a sound, picture or video, is still refused ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Read the colour check of a plate drawn on a plain ground also from the subject alone and keep the better reading, so a grey backdrop no longer reads as lost colour (three field plates went from 12-49 % kept to 74-109 %; the same plates drained of colour are still flagged; tolerances UNTESTED beyond three screenshots) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Ask in the judge's static-camera question for a fixed subject's size and place in the first cell and the last frame, and fail a push-in, pull-out or drift ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Show a size question's measured and unverified answer forms side by side ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Quote the replacement in a refused ratio ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.19.1] - 2026-11-10

### Features

- fal-media: Add `falkit judge redraw --by user --sentence TEXT`, a path to a new prompt for a user's redo of a picture or take, the same redraw as a judge's and through the same guard ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Live film UNTESTED for the re-export carry-over of the judge's fix chain; other plugins move with the suite ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- dramaturgy: Keep the place's spec and lighting in the prompt of a view of a place that is the only picture of that place; drop them only where a plate of the place is sent as a reference ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Mend the brief when the spec and lighting are dropped, so that no colon, double space or dangling "The same" is left ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Keep the style to the last in a first frame or take over its word budget and cut it only to its first clause, with the other steps going first; the note names each step ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Keep the judge's fix chain on a re-export: `falkit plan adopt NEW --from OLD` writes the old fix requests into the new plan where the plate is unchanged and repoints its dependents, so their calls and verdicts carry over without a new call; a changed plate brief is not carried ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.19.0] - 2026-11-10

### Features

- Add the film's review page at `<film>/review.html`, a small forwarding page, written with every section and refused over a file that is not its own ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add `--refresh` on `dramakit review page`, `falkit review-page` and `dvr-review-page`, which rebuilds a section from the files on disk with no gate, no browser and no approval; an open gate stays on the page until `--close-gate` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add a PostToolUse hook in each plugin that runs the refresh when the inputs changed ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Reload the data of an open review page tab every four seconds and redraw only when it changed, keeping the scroll and the open folds ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Ship one hook (the refresh); the spend guard of fal-media and the Resolve guard are untouched ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Contracts: review-page unchanged (0.9.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Measured 2026-11-10 in headless Chrome over file:// on the contract examples: the root entry forwards, a changed data file redraws within one poll with the scroll and open folds kept, and a dropped gate shows `no gate open`; other browsers, a real Claude Code session running the hooks, macOS and Windows are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.18.2] - 2026-11-10

### Features

- fal-media: Add price rules for `bytedance/seedream/v5/pro/text-to-image` and `/edit`, `fal-ai/hunyuan-3d/v3.1/pro/image-to-3d`, `meshy/t2/image-to-3d`, `meshy/v7.1/multi-image-to-3d`, `fal-ai/meshy/rigging` and `tripo3d/p2/image-to-3d`, read from the model pages of 2026-11-10; the guard no longer denies them as `unknown_endpoint` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add the model kind `mesh` in the price data only; a plan cannot request it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Meshy 7.1 `geometry_resolution: 2k` stays a price question; Meshy t2 and rigging use the page figures where fal's pricing API shows more (see the fal-media changelog) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- No change in the other plugins; they move with the suite ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.18.1] - 2026-11-10

### Changes

- Carry on: the price of `thinking_level: high` on Nano Banana 2.1 (F5) still waits for the six settled arm-E calls and moves to the next release ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- dramaturgy: Enter a package fact into canon as `e<NN>-<id>` in `series close`, and write the exits, returns and replacing fact of the same delta with it; `series close` of a second episode was refused because every package numbers its facts from `f1` and close copied those ids into canon; a superseded `fact` keeps its canon id, and ids already in a bible are not renamed; measured on a copy of a two-episode series: the second episode closes ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Name in a close that meets a subject the bible lacks (an exit, a return, a started state or the `subject_id` of an established fact) the delta entry and the `series edit` step that adds it, naming every missing subject at once before any write; the export notes such a subject and blocks nothing ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.18.0] - 2026-11-10

### Breaking changes

- Upgrade dramaturgy, fal-media and davinci-resolve 0.18.0 together with `publish` 0.18.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Move generation-plan to 0.14.0 (optional `requests[].keep_out` and `requests[].prompt_source`); `falkit` reads 0.1 to 0.14, and a 0.13 `falkit` refuses a 0.14 plan that carries either field, so update fal-media and dramaturgy together ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Move production-package to 0.18.0 (optional `keep_out` on a place, scene and shot, `owner_notes`, `seen_in` on a person in a shot, `plate` on `series_delta.states_started` items); `dramakit` reads 0.1 to 0.18 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Move review-page to 0.9.0 (see below); the writers of a section check it with the schema of their own plugin, so update them together ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Re-export a package to get state plates, keep-out sentences and `seen_in`; an exported 0.17 plan is not rewritten; a package and a plan that use none of the new fields read and run as before ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- dramaturgy: Add `keep_out` on a place, a scene and a shot, written as what is there; the exporter drops any sentence that names a kept-out thing, adds the `instead` sentence and writes `requests[].keep_out` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit notes add`, which keeps the owner's words in `owner_notes`; a note that says "no X" adds a `keep_out` entry at once and the next review page lists it so the owner can lift it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add CHR-030 (warn), which names an object that is only said to be absent or out of frame; drama-bible and drama-review recommend removing X when the owner says "no X", never hiding it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add states that change inside an episode: `series_delta.states_started[].plate` names the state plate ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-094 (warn), which flags a shot whose action changes a subject's look while later shots keep the old look and no state starts there ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Plan in drama-bible the state plate as an edit of the parent look plate worded as what is there now; CHR-031 warns on an absence wording ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Send the state plate from the shot where the state starts (that shot keeps the parent as its start) instead of the old look ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Carry a state into the next episode in a `serial` series and revert it at the end of the episode in a `standalone` series in `series close` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add CAN-017 (warn), which flags a bible whose rules say episodes stand alone while `continuity` is serial or unset ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Name the carried or reverted state on the review page ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Export `shows.people[].seen_in` from the package's `seen_in` on a person in a shot, so the mirror question can name the person in front of the glass ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Show on the review page the author of each prompt (code or writer agent), the kept-out list and QC rows tied to an attempt ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit write brief PLAN --step ID`, which prints the whole input of the redraw writer (code draft, hard facts, model profile notes, attempt history, keep_out and owner notes) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `write check`, which refuses a prompt that changes an anchor, a role sentence or the reference order, drops a named thing, names a kept-out thing or runs over the profile cap (exit 3 with reasons) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `write freeze`, which records a checked prompt in the plan with `prompt_source` and, after one failed retry, falls back to the code draft and says so ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `write stats`, which compares first-retry pass rates of agent and code redraws from the ledger ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add two Opus agents, `stills-writer` (Nano Banana) and `takes-writer` (Seedance, H3, H3 Max), which write one new prompt from the brief; fal-run dispatches the matching one on a redraw, and the review page shows who wrote each prompt ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Let `falkit write` run on every request at export as the first-draft writer ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `write ab`, which builds a paired plan (on an endpoint whose seed marks the take, each arm draws two takes per shot with seeds of its own), and `write ab-report`, which compares judge pass rates by arm ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Name the code arm of an A/B plan as the control in `plan check` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Refuse in `falkit` a submit whose prompt names a kept-out thing ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add measured checks on the judge sheet: saturation per frame cell (a frame or one figure gone black and white) and height against a known prop ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add scale marks: the judge marks pixel points on the sheet's grid (the prop's top and base, the person's head top or, when the head is out of frame, a named visible body part), code measures the person against the prop's planned size and records a scale finding, and its repair words the person too tall or too short, never the prop ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add figure colour: the first-frame sheet asks for a box around each person and code measures the colour inside it against that person's look plate, holding the take when the figure lost its colour ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Cover in the mirror question a person drawn inside the glass (`seen_in`) and a figure planned inside it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `@ref:ID#N`, which names image N of a call that made several, and `falkit measure faces --image N`, which measures one ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Carry the plan id in the judge sheet code ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Write a plural possessive in fix prompts without "dancers's" ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make the review attempt field a written part of the review-page contract in place of the "step tN:" note prefix ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-render` with `--range` and `--name`, which puts the range in the file name ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Read on the review page the prompt author, kept-out list, carried states and attempt of a QC row ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add generation-plan 0.14.0, production-package 0.18.0 and review-page 0.9.0 (`keep_out`, `carried`, `states` on a shot, the `prompt` author of an attempt and the `attempt` of a QC row, all optional); the contracts README lists each ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Word a plainer end-state `holds` line ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Allow a group in the end state to stand on both sides of the frame ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: The first-draft prompt writer (W4) is not the default: its paid A/B on H3 Max (2026-11-09, 20 takes, $14.87 held) was a tie, code prompts 4/10 passed against agent prompts 4/10, so `falkit write ab` and `write ab-report` ship but fal-plan does not dispatch the writer ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: The redraw writer ships; whether it beats the code redraw is UNTESTED (`falkit write stats` reads the ledger once a film has both) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- publish: No change of its own; moves with the suite ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Known limit: UNTESTED or not catching yet: the mirror question for a figure planned inside the glass is answered but does not catch the two known faults; scale marks have never produced a finding in either round (the head-out-of-frame fields `top_part` and `top_point` were not used on the case they were added for); figure colour has not run on colourless references, so how well judges place boxes is unknown; the spread group was never used; state plates, keep_out and owner notes are tested on fixtures only, with no live film ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Known limit: carried to 0.18.1: the price of `thinking_level: high` on Nano Banana 2.1 still asks (`price_unstated`) until the six arm-E calls of the 0.17.0 A/B are settled ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Two calibration rounds (64 slots, two isolated judges per held-out record; recorded in `tests/calibration/motion_round.json` and `a10_round.json`): first round: held-out rejected takes 7/7 caught by both judges, decision agreement 16/19, question agreement 0.954, named-fault catch 4/13; second round, after three judge wordings: 7/7, 15/19, 0.946, 3/13 (the named catch on one take was lost); a judge pass is not a quality claim, and the rounds are small ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.17.0] - 2026-11-09

### Breaking changes

- Upgrade dramaturgy, fal-media and davinci-resolve 0.17.0 together with `publish` 0.17.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Move generation-plan to 0.13.0 (`shows.people[].identity`, the identity master); `falkit` reads 0.1 to 0.13, and a 0.12 `falkit` refuses a 0.13 plan that carries the field, so update fal-media and dramaturgy together; a plan without `identity` reads and runs as before, and its face check keeps comparing with `references` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Move generation-ledger to 0.9.0 (cover decision); `dvr-manifest bind` reads 0.1 to 0.9, but `dramakit takes` reads 0.9.0 only, so re-run `falkit ledger export` after the update before `dramakit takes` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Re-export a package to get the new prompt formats; an exported 0.16 plan is not rewritten ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- dramaturgy: Write generation-plan 0.13.0 in the exporter and put `shows.people[].identity` on every request of a person who has an identity master (see fal-media for the face gate) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Write an H3 and H3 Max image-to-video take in the vendor's I2VA record (the exact first line, `integrated_multimodal_description:` with an anchor sentence, onset, development and result, `overall_soundscape:` with real ambience and speech only when written, `non_diegetic_music: N/A` unless a cue is planned, one camera sentence, one move, "one continuous shot"; `prompt_expansion_mode: disabled` stays) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Give an H3 Max reference take one role sentence per image, the identity image first, a look plate's face named as not used when a master is sent, one continuous static shot for close sizes and both sound fields ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Always give Nano Banana plates and frames `aspect_ratio` and layered full sentences, with `thinking_level: high` on 2.1 with several images; UNTESTED against the prose prompts until the A/B ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Make looks from one identity master: drama-bible names each character's identity master (a signature photo or a faces sheet made from it); a look plate is master plus garment (a crop or words), never an edit of a photo of the person in the outfit and never of another look ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Warn in CHR-028 when a look's source is another photo of the person ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Give close, insert and no-face shots a close view or a crop of the plate as Image 1 (never the wide plate), a face or upper-body crop of the person (never a turnaround sheet), no screen-position sentence at close sizes, and no descriptors of what lies out of frame; close plates list only what is in frame ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-089 (warn): a reference-to-video prompt is held to about 250 words, a first frame to 4 references and 300 words; the exporter trims in a fixed order (out-of-frame detail, repeated style, light detail), first frames keep 4 pictures by priority and trim steps meet the budget ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-090 (warn): a take's setting comes from its attached view's own spec, and the colour words of a place and a shot must agree (it reads lining colours too) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-091 (warn): dance routines, spins, lifts and couple dances on H3 Max and Seedance; drama-shots and drama-brief suggest small sharp moves, and a brief constraint that puts dance in every shot is warned ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-092 (warn): a big vehicle that moves inside a take, or a gangway without a size; a departure is two cuts ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add CHR-029: a door, window or stair in a place spec is set in a named wall, and the plate prompt names the wall ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Make place views from text with the base plate as a reference, and flag in `dramakit plates compare` a view that did not move the camera from its base ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add per-view light: a place view may carry `light` (production-package 0.17.0, optional), which replaces the place's lighting in the view's plate and in every take staged from it, so an apron view is not lit by the cabin's lamps ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-093 (warn), which flags an outdoor view of an indoor-lit place that names no light; its word lists are English and UNTESTED against a corpus of packages ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Take `shows.medium` from the style line when the brief names no `style_family` (watercolour, anime, stop motion and the like), so the judge's `medium` question is asked; the plan notes the medium it took, and a line that names no medium or two is left as it was ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit rework` and the `drama-rework` skill: one creative change in words is applied across every layer from brief to export in one pass, the checks and exports re-run, and one combined review page lists the diff of each layer; `rework begin`, `diff`, `approve` and `reject` keep the layers beforehand, and a rejection restores every kept file; UNTESTED on a real film ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Redesign the review page template for a quick look (see fal-media); the copy in this plugin is the same file ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Read in `dramakit view story` a beat table with the `anchor` column, without it, and with only some beats anchored, blanking the rest ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add the identity master: `shows.people[].identity` (generation-plan 0.13.0) names the one picture that fixes a person's face, such as a signature photo or a face sheet made from it; `falkit measure faces` and the judge sheet compare a plate or a first frame of that person with it (else with `references`, as before) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Hold with a critical `face_unlike` finding a result below the face floor (0.5, `data/face_identity.json`), and show the master on the sheet with a question whether it is the same person ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Compare a take whose request sends a wrong plate with the master anyway, so a look plate drawn off-model is caught whatever the request carries ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Keep in `falkit fetch` the endpoint's `expanded_prompt` in the ledger when the output has one, and print it in `falkit judge sheet` beside the sent prompt ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Speak per model in falkit's own builders (fix, redraw, cover, fill): Nano Banana 2.1 gets `aspect_ratio` always and `thinking_level: high` with two or more images; every image is named by position and role ("Image 1 is ..., used only for ..."); "keep exactly as designed" is replaced by the attributes to keep; exclusions are written as what is there; an H3 fill keeps its master's record format and names what stays untouched ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make the Nano Banana 2.1 profile (`google/nano-banana-2.1/edit`, about a third of Pro's price and higher on Google's own ranking) the default for edits; Pro stays selectable ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add the redraw hold: one redraw per shot unless the judge's failure tag changes; after a second failure with the same tag `falkit` refuses another word-only redraw and names what to change (refs, Image 1, size or endpoint), and an input the content filter refused is never resent unchanged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Word a scale fix as a direction plus a body-part anchor ("shorter: the top reaches her hip"), never a ratio or centimetres, and drop "oversized"; let the scale question allow perspective and say how far off counts ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Word a colour fix by subject kind (people keep skin, hair, eyes and clothes; a prop, a printed thing or a place gets its own wording) and never ask a reference photo's scene back ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Split the judge tag `other` into `action`, `start_state` and `end_state`, and add `style` for redos the judge passed (too clean, look); the registry and the journal read old rows as before ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Ask on the sheet of every place plate whether each door, window and stair stands in a wall, none free-standing in the room; the question passes when none is in view ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Accept `@ref:ID` in a one-request plan and a plain relative or absolute path in `falkit judge sheet`; both were refused as NOT FOUND in the 0.16.0 live check ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Name the ledger `falkit` reads (path, rows, cap) on every paid or plan command, and warn when the HOME of the run differs from the one the hooks write, after a 0.16.0 run read another HOME's ledger and cap ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Stop test hooks that set `FAL_MEDIA_HOME` overwriting the account's hook-home record, which had made every command warn falsely ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `--frame FILE` and `--plate FILE` to `falkit plan cover` in place of `@frame:` and `@ref:`, for a film whose takes ran elsewhere ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Keep in `falkit ledger export` `files[].cover.subject_box` and the judge's decision for a cover the judge failed, marked not kept, so a failed cover is never delivered silently and its box is not lost ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make `falkit review --no-trim` export no measure-based `usable`; make `--keep` over a redraw chain keep the newest passed take of the chain and say which; make an `unverified` judge answer (part out of frame) a note at bind, not an open blocker ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make the scale judge question compare a thing that stands on or against another with it by contact and read each person by body part, and make the reflection question fail a person drawn inside the glass instead of on its face ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add an overlay judge question that asks whether a hit effect sits flat over the scene or a person or prop vanishes, is replaced or jumps in size at an impact, and wants evidence even for a pass ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add a stays-clear judge question that reads a part kept out of the frame ("her head and shoulders stay out of the frame") ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `colour_holds`, which asks whether the colour of a take holds from the first cell to the last, in the picture and in each person, reads a figure or frame that turns grey too, and is not asked of a monochrome plan ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Spare in the reflection premise only the figure the prompt places inside the glass, not everyone else ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Write `files[].cover.decision` (the judge's decision and the tags of its findings as `codes`) in `falkit ledger export` for a judged cover, kept or not (generation-ledger 0.9.0, optional and additive) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Redesign the review page template for a quick look: a one-screen summary, deduplicated one-line events, small plate thumbnails split into global and per-scene, only the latest version of a take with the others on hover, and compact rows for each shot; the data contract is additive; UNTESTED on a large real film beyond the page's own tests ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Say in the `dvr-deliver` TikTok line whether a given cover file or the frame at `--cover-at` is used ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Give the tiktok preset audio rows (and `av_sync`), so a picture longer than its sound fails there too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Split `deliver_cli.py` along its parts, with no change of options ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Fill a refused shot with no passed take from the longest clean window of a refused take: `dvr-manifest bind` lists each stretch the review marked usable as a `clean_window` QC record and lays the longest, `dvr-conform plan` places it instead of a gap and warns `clean_window_fill`, and the review page shows the same warning; a passed take always wins; UNTESTED on a live run ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-project open NAME`, which opens a listed project, backing up the open one first when it holds work (an unsaved Untitled Project with work is refused, since saving it opens a dialog); make `dvr-project create` take over an empty Untitled Project in place of making another and refuse to replace a project that holds work; UNTESTED on a live Resolve ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Take `--range IN-OUT` in `dvr-render plan` and `run` (frames from the timeline start or timecodes, OUT the first frame left out) to render only that part, reading the queued marks back and refusing other ones; the default name ends in `_r<first>-<end>`, but with `--name` no range suffix is added (open item); refused beside `--plan` and `--manifest`; UNTESTED on a live Resolve, including sound on a part ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Redesign the review page template for a quick look (see fal-media); the copy in this plugin is the same file ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Contracts: generation-plan 0.13.0, production-package 0.17.0 (`light`, optional) and generation-ledger 0.9.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Calibrate the judge (`tests/calibration/motion_round.json`, `a10_round.json`; one judge for each record): on the held-out takes none of the reviewer-rejected passes (redraw 3, flag 2); the agent-rejected give redraw 2, the reviewer-accepted redraw 2 and flag 3, the reviewer-clean pass 1 and redraw 1; the a10 named fault is caught in 3 of 13 takes (5 of 13 in the round before, two of them for the wrong reason); known misses: an oversized person passes the scale question, a frame or figure turned black and white passes `colour_holds`, and a faulty reflection passes once the premise spares the planned figure in the glass; about a third of the verdicts moved between rounds on unchanged wording, so a difference of one or two records is noise; UNTESTED on other films ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: The floor of the face check was calibrated on one film (scores 0.38 held, 0.59 passed) and is UNTESTED elsewhere; whether Nano Banana 2.1 passes more often than Pro on hard plates is UNTESTED until the A/B ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- publish: No change of its own; moves with the suite ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Check the new prompting with a paid A/B (H3 record against prose, expansion disabled against balanced, Nano Banana views from text against edits, 2.1 against Pro); every claim that the new prompts pass first time more often is UNTESTED beyond it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- A/B of the new prompting (2026-11-09, 33 requests from one film, $12.90 including holds; first attempts scored by the physical judge against the recorded attempts of the same requests under the 0.16 prompts): take inputs that agree with the shot (close view and face view in place of the wide plate and turnaround, role sentences, 6 takes): 2 pass where both had been redrawn, 2 flag only on questions the frame cannot answer, 2 redraw; none repeats the recorded pull-out or cut faults ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- A/B result: H3 I2VA record with expansion disabled (4 takes from the recorded first frames): 1 pass where it had been redrawn, 1 flag as before, 2 redraw, both on a prop drawn too large in the first frame the take starts from; with expansion balanced (3 takes) 2 flag and 1 redraw on the same prop, but the seeds differed from the disabled arm, so the two settings are not cleanly compared ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- A/B result: place plate and views on Nano Banana 2.1 (4): all pass, the door now set in its wall ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- A/B result: Nano Banana 2.1 against Pro: four first frames on 2.1 fail no visible check (4 flags on parts out of frame) where the recorded Pro attempts had 6 redraws or fixes, and on the one shared request 2.1 flags where Pro needs a fix; on fix edits Pro passes 1 of 2 and 2.1 fails both on prop size, so falkit's fix endpoint stays Pro and 2.1 stays the default for plates and first frames ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- A/B result: identity master: a look plate drawn from the master scores 0.59 and 0.61 against it (the recorded plate 0.38) and two takes from it 0.72 and 0.65, above the 0.5 floor; one redraw (action), one flag (its view picture showed the outside) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- A/B result: small sharp moves in place of a spin (2 takes): 1 flag, 1 redraw that a second attempt did not cure ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- A/B: each arm is one to six requests from one film: the rates are UNTESTED beyond them ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Known issues found by the A/B run: the fix prompt writes a plural possessive as "dancers's"; `@ref:` to a call that made two images always names the first; `falkit measure faces` cannot pick one image of such a call; two plans can give the same judge sheet code; a judge answer cannot describe a group on both sides of the frame; in an unattended session the guard's price question on `thinking_level: high` reads as a refusal ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Open: the four first frames from one film's briefs still run over 300 words and are flagged by SHT-089 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- dramaturgy: Fix text in plates on plain ground (drop place words and say "flat empty grey ground, no scenery"), take audio ("no speech, no voices" unless lines are written), "keep exactly as designed" (adds no readable text unless the asset names it) and grammar ("The his card", plural possessives) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Fix exporter faults: no face view for a shot whose face is out of frame; a view brief drops the repeated place spec and light ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.16.1] - 2026-11-09

### Breaking changes

- fal-media: Link ledger rows written before 0.16.0, which carry no plan id and count for no plan, with `falkit plan adopt PLAN --legacy --reason TEXT` once, when upgrading from 0.15 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- fal-media: Add `--set FIELD=VALUE` (repeatable, JSON when it parses) on `plan fill` and `plan cutins`, which sets an input field of the new request; the plan check still holds it to the schema ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-manifest fill MANIFEST --after SHOT --seconds S --out NEW`, which adds a planned fill shot to a skeleton or a bound manifest (a new file, never over one), with the id `falkit plan fill` gives, so the take binds to it later ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Lay a planned fill with no take yet as black of its length and warn `fill_pending`, so the shots after it keep their places; `fill_needed` no longer fires beside it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- davinci-resolve: Place cuts on the rounded running sum of planned lengths, so no cut is more than half a frame from its planned time; rounding each shot on its own had drifted a 200 s music video by up to 3 frames; fills run inside their parent's slot ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Check the edited plan in `falkit plan fill` from the plan file's own folder, so relative `@file:` and `@slice:` tokens no longer refuse every fill ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Run the same full check in `plan cutins` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Carry in a fill or a cut-in every input field of its master that the target endpoint's schema has (for example `prompt_expansion_mode`), except the fields it sets itself (prompt, the opening picture, duration, sound, seed); a required field nobody provides is still refused ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Open a continue on the take bind would use: a picked take first, and a take that a judge finding holds never wins, so the fill no longer opens on the end of a newer take the judge sent back ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Give a fill after a redraw, or a cut-back placed after one, its own `out` folder, so `falkit fetch --step` finds it and names the take after the request ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.16.0] - 2026-11-08

### Breaking changes

- Upgrade dramaturgy, fal-media and davinci-resolve 0.16.0 together with the new `publish` 0.16.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Move generation-plan to 0.12.0 (`shows.cover`) and generation-ledger to 0.8.0 (`files[].cover`); a 0.15 `falkit` refuses a plan that carries a cover ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Move production-package to 0.17.0 (`brief.keywords`) and start `upload-listing` at 0.1.0, owned by `publish` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Carry the plan id in take markers in the ledger: rows written before 0.16.0 match no plan until `falkit plan adopt --legacy` links them ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Move `drama-listing`, `dramakit listing` and the LST rules to the new `publish` plugin, with no compatibility path ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- publish: Add the plugin (the fifth plugin) with the `publish-listing` skill, `pubkit` (listing check, view, targets, facts, sheet, gate), rules LST-001 to LST-015 and the `listing-judge` agent; LST-015 holds every title and caption to what the film has ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-088 (craft default, overridable with a reason): a cut-in of a listener over a lip-synced line starts after the line's first word ends and ends before its last word starts, so the speaker's lips stay seen where the speech starts and ends; drama-shots plans such reaction cut-ins and `plan.reaction_window` checks them ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Keep in production-package 0.17.0 `brief.keywords`, the search words a listing takes from the brief ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit plan cover PLAN --from REQUEST --at S [--title T] [--add]`, which writes one priced cover request on `google/nano-banana-2.1/edit` (about $0.044 with one frame and one plate): a frame of the key shot plus the bible plates of who it shows, 9:16, the subject inside the central 3:4 band and room at the top, a title only when asked and quoted exactly (spelling UNTESTED); covers run on the user's yes per film (fal-run `references/cover-art.md`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `cover_band`, `cover_faces` and `cover_title` or `cover_no_text` to the physical judge's cover sheet ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Store in `falkit judge record` the subject box in pixels, and write in the ledger export (generation-ledger 0.8.0) `files[].cover` with `subject_box`, `title` and `kept` on the cover that passed; add `shows.cover` in generation-plan 0.12.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Scope take markers by plan: `plan status`, `plan next` and `fetch --step` count only this plan's calls, so a fresh plan that reuses a request id of another plan shows nothing sent (live repro of 2026-11-07) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit plan adopt PLAN --legacy --reason TEXT`, which links old unscoped calls with a ledger `link` note ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Set step-id room to 109 characters ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit plan cutins`, which proposes `reaction` cut-ins from the kept master inside the SHT-088 window, priced and not run ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Make `dvr-deliver --profile platforms` the default last step: it writes `<film>/delivery/<video-id>/` with one MP4 per platform of the vertical cut (`youtube_shorts`, `instagram_reels`, `tiktok`) and a horizontal cut as `youtube.mp4`, never overwriting; the old plain delivery is `--profile simple` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-verify --platform ID`, which holds each file to its recipe: SAR 1:1, exact size and exact frame rate (1080x1920 at 30 fps; a 29.97 pass is refused) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Write one `upload.md` in each folder: per platform the file, its QC line, the cover and the upload fields read from `listing.json` (`publish`); fields a listing cannot know are DECIDE, and the AI toggles are on by suite rule ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `--cover [PLATFORM=]FILE`, which puts a 9:16 JPEG beside each MP4; a cover within 1% of 9:16 (the 768x1376 the cover model returns) is trimmed evenly to 9:16 and scaled, and a larger mismatch is refused ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `--subject-box [PLATFORM=]X,Y,W,H`, copied in pixels from the kept cover's `files[].cover.subject_box`, which checks Instagram's central 1080x1440 grid band; without it the band is reported unchecked ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `--cover-at`, which names TikTok's cover second ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Find with `hold_not_shot` a held stretch of any length with ffmpeg `freezedetect` (0.5 s; the threshold was measured on test clips and is UNTESTED on real takes); pin bind's usable fit on a trimmed shot ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Measured live on 2026-11-08 ($1.02): the camera-first view prompt did not move the camera on two edits of a wide plate; a placed position passed the judge on a retake; one cover of a real episode was made, judged and delivered in a platform folder; upload to a platform, a kept cover passing the band and a cover with a title are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.15.2] - 2026-11-07

### Features

- dramaturgy: Add TIM-020 (reviewed invariant, waivable with a reason): no stretch of picture plays longer than 4 s without a cut, in every family; shots joined `continuous` are one stretch, and the start and the end of an insert are cuts ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Set the limit of TIM-020 as `max_uncut_s` in `data/families.json`, a rule of the suite, 2026-11-07, UNTESTED as a measure of attention; run it on the planned lengths and in the bound-cut re-check of SHT-077 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Say in TIM-012 and the register bands that a master runs past 4 s only where inserts break it; the band numbers are unchanged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Carry a user waiver for TIM-020 in the two shipped examples ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Warn `uncut_stretch` in `dvr-conform plan` where V1 and the V2+ inserts leave more than 4 s without a cut, naming the timeline seconds and the shot; the limit and its source are in `data/pacing.json` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add to `falkit plan cutins` a `pace` insert proposal at the middle of each kept master stretch longer than 4 s that no insert breaks, priced and not run; pace inserts do not count toward the per-master insert count ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add a suite test that keeps the three plugins on the same limit ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.15.1] - 2026-11-07

### Fixes

- dramaturgy: Stop SHT-022 flagging shots over a `source photo`, which no shot is sent; flag the plate the shots get when that plate is drawn from a real photo, whether kept or still to be drawn, once per plate, and end the chain at a photo of a place, since it carries no face ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Stop SHT-081 counting a window of another shot's take (`take_from`) as a shot sent the setting plate: a window makes no request, and a take that opens on a first frame sends no plate ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.15.0] - 2026-11-07

### Breaking changes

- Upgrade the plugins in lockstep: series-bible 0.4.0, production-package 0.16.0, generation-plan 0.11.0, generation-ledger 0.7.0, song-analysis 0.2.0 and assembly-manifest 1.5.0 carry place views, positions, inserts, trims and gap fills (see `contracts/README.md`); readers read every earlier version, and the 0.14 tools refuse the new ones by their version ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- dramaturgy: Ask in every family's brief `inserts` (none, at key moments, dense; absent reads as key moments), and stop an export in SHT-084 under the brief's insert floor until it is met or waived with a reason ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add views of a place: drama-bible plans a plate for each side, size and angle a scene stages a place from, the exporter sends each shot the view it is seen from and says so in the prompt, and SHT-081 warns when shots of different sizes or angles share one setting plate ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Open the view prompt with the camera and the framing, take only the materials, fittings, colours and light of the base plate, and say on side b that left and right swap (UNTESTED) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add positions: `positions` on a package shot says where a subject is (in a booth, on a boat) until a later shot clears it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-082, an error when a shot shows the holder while a subject is held there and does not show the subject; the exporter writes the position into the prompt and `shows.*.placed` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-083 (judged), which asks a move into, onto, out of or off something for a position ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add a judge placement question ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add inserts and coverage for every family: anchors on narration breaks, song hits, key actions and named props ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Write `hits_s` in `dvr-analyze-music`, the strongest bars by onset strength, top quarter by default (UNTESTED) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-084 (insert floor), SHT-085 (an insert on no anchor), SHT-086 (a scene of three or more shots without a far and a close size) and SHT-087 (a cut inside a scene that keeps the size) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit plan cutins`, which proposes inserts from the kept takes (an impact, a prop the narration names, a cover over a timed fault), each priced and made only on the user's word ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit review --covered-by INSERT`, which keeps a master whose only fault lies under an insert, and make bind hold such a master back until the insert sits over it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit measure window`, which finds a held head, an idle tail and drift ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit plan fill`, which builds a generated fill for a gap that a trim leaves, continuing from the last kept frame or cutting back, priced and on the user's word ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Report fill needs in drama-audio ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Fit each take's window into its usable stretch in `dvr-manifest bind` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Warn `fill_needed` in `dvr-conform` and say a hold, slow-down or push-in is no fill ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Warn `hold_not_shot` in `dvr-probe` on a one-frame footage clip ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Treat a `source photo` asset as the edit input of the plates that name it, sent to no shot ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- dramaturgy: Stop CAN-016 asking an episode of a standalone series (`format.continuity: standalone`) for a look of its own ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Check the quote of `series ruling record` against the finding word for word ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make the judge sheet mark its size questions; `scale_everyday` takes a result ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Keep the measured window of a take by default in `falkit review` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Ask a video request for 1 s of handle at each end (UNTESTED as a default) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Give plan fills a shot id of their own, `<shot>-fill` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: The calibration replays of the motion and A10 rounds skip under the new wording until a fresh round is recorded; that round was waived for this release (2026-11-07), so the judge's new wording has no calibration check ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Measured on 2026-11-07: of three nano-banana-pro edits of a wide plate, one moved the camera (close, low); a side-b wide came out as the base plate again and a side-a medium as the base mirrored ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: On one live H3 Max take the judge failed placement: the character read as standing behind a pane, not inside the booth ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Known limit: drift is reported, not cut, since a difference from the first frame cannot tell a camera move from a subject's move (a live take where the subject leaned back read as drift at 0.83 s) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Make `falkit judge pair` read the kept window of each take ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Let a take the user passed stand over a newer one sent back ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: File the user's pick in `falkit review --keep` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Stop `falkit plan next` offering a new candidate of a key request whose take the user passed ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Stop a user photo that was the parent of one look plate reaching every shot of the subject or look (ten pictures on a shot where H3 Max takes nine) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Tell apart on the sheet a size question answered with a ratio and a plain question answered with a result ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Name the expected form in a refusal of `falkit judge record` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.14.0] - 2026-11-06

### Breaking changes

- Upgrade the plugins in lockstep: series-bible 0.3.0, production-package 0.15.0 and assembly-manifest 1.4.0 carry the series library of music, sounds, footage, graphics and voices (see `contracts/README.md`); readers read every earlier version, and the 0.13 tools refuse the new ones by their version ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Mute in the conform a footage shot whose `audio_content` is `none`, where it played its own sound ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- dramaturgy: Add a series library beside plates, the look, the intro and the outro: music (a theme, a sting or a bed), sounds, footage, graphics (a logo or a Fusion title template) and voices ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit series library add KIND FILE`, which measures and records each item; `series check` fails a changed or missing file of any kind, `series cast` copies what an episode uses into its package, and the handbook lists every kind ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SND-017 (a cue or overlay names a library item of its kind and no longer than the file) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SND-018 (a music cue made from a request while the library holds a theme) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-080 (a footage clip matches its library item) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make series assets in fal-assets, a theme or a sting on Eleven Music, a sound on Stable Audio and a voice by Qwen design, clone and keep, each ending in `series library add` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Stop in `falkit plan check` an episode plan that would make a library music or sound item again, or make one `asset_id` twice ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add the `qwen3_tts` voice profile, a character voice held as a speaker embedding and sent as `speaker_voice_embedding_file_url`, and `max_new_tokens` planned from the length of the line, so a long line is not cut at the endpoint's default; the 12.5 tokens a second behind it and the 2.583 words a second of `tempo.qwen3_tts` are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Refuse a MiniMax voice as the voice of a cast character or a library voice, since its id expires ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Lay a library logo (position, size, fade) and a Fusion title template with its text slots filled, measured in Resolve on one logo and one title; the `crop` fit, a template of more than two slots and vendor macro titles are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Keep the series look off footage marked `graded` (UNTESTED in Resolve) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-voice`, which compares each scripted voice line, or a lip-sync take's voice, with the character's approved reference lines (SpeechBrain ECAPA-TDNN embeddings) and warns `voice_drift` below a cosine of 0.5; a line under 3 s of speech is reported as low confidence ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add a tenth check to `dvr-verify --manifest`, `theme_level`, which warns when a music stem plays more than 2 LU from its own file's level plus its gain, metered over stretches of 3 s or more that no voice covers; both limits are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add the optional package `speechbrain>=1.1.1` for `dvr-voice`, which fetches the ECAPA weights (about 85 MiB) once into the weights cache ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- davinci-resolve: The `dvr-voice` bar was measured on synthetic voices only: it caught every voice of another kind and about two thirds of the sound-alike voices of one casting brief, so it finds a changed kind of voice, not a changed take of one design; UNTESTED on real recordings ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Cover in falkit's consent stop a library voice of a person with no recorded consent, a cloned voice whose character carries no person, and footage that shows a person with no recorded consent: their files are refused by `falkit upload` and `falkit plan check`, as plates are ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: File a `wait_for_jobs` reply job by job as `check_job` files one, so a job it returned finished no longer stays in flight: `falkit fetch` sees its result and an identical retake asks as `duplicate_finished` instead of being refused; the `duplicate_in_flight` refusal says so ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Settle a speech call priced per character at its counted characters instead of keeping its worst case; a figure entered with `falkit settle --usd` still wins, and calls settled before are left as they are ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Keep in `falkit fetch` a voice clone's `.safetensors` speaker embedding, typed as an embedding ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Class `mcp__fal__search_guidance` as free ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.13.2] - 2026-11-06

### Breaking changes

- davinci-resolve: Name the recipe that platform files are made to `delivery` inside as well as on the command line: the top-level key of its `data/platform-specs.json` is `delivery`, and its row ids and source label read `delivery.…` where 0.13.1 printed `master.…` (in `dvr-deliver` plan lines too); `--platform master` and `--platform delivery` behave as in 0.13.1; a script that matched the `master.` row ids of the recipe needs the new prefix ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Upgrade the plugins in lockstep; no contract changes ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- fal-media: Price four voice endpoints, so the guard reserves them instead of refusing an unpriced endpoint: `fal-ai/qwen-3-tts/text-to-speech/1.7b` and `fal-ai/qwen-3-tts/voice-design/1.7b` at $0.09 per 1,000 characters (voice design counts the voice description in `prompt` beside `text`, since whether it is billed is UNTESTED), `fal-ai/qwen-3-tts/clone-voice/1.7b` at $0.0008 per minute of reference audio (5 minutes, the 300 s cap, held when the length is not measured) and `fal-ai/minimax/voice-design` at $3.00 per designed voice plus, as a worst case, $0.03 per 1,000 characters of `preview_text` (up to 500; whether that fee comes on top is UNTESTED) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: List the four voice endpoints and the traps of the Qwen route in `fal-assets` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Prices of the four voice endpoints were read from the fal pages and the pricing service on 2026-11-06, which agree; no call to any of the four was made ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- dramaturgy: Fail the `episodes` check naming the episode and the reason in `dramakit series check` when the package of an open episode is not valid JSON, and run the other checks; it stopped with a usage error and printed none of its checks ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.13.1] - 2026-11-06

### Breaking changes

- Upgrade the plugins in lockstep ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Read `series-bible` 0.1 and 0.2 and write 0.2.0: a bible of 0.1.0 is read as it stands, and the first `dramakit series` command that writes it lifts it to 0.2.0 (the file before it stays in `series/history/`), which a dramaturgy and a fal-media older than 0.13.1 then refuse ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Read a `series-bible` of 0.1 and of 0.2 for the consent of a person ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Write a new package as `production-package` 0.14.0 and still read 0.1 to 0.14; a dramaturgy older than 0.13.1 refuses a 0.14 package ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Keep the versions of the plan (`generation-plan` 0.10.0), the manifest (`assembly-manifest` 1.3.0), the ledger (`generation-ledger` 0.6.0) and the review page (0.8.0), so a fal-media and a davinci-resolve of 0.13.0 still read every export, and the take markers of a series plan are those of 0.13.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Judge a finished ProRes or DNx master with `dvr-verify --platform master`, and name the recipe that platform files are made to `--platform delivery`, with no alias: a script that passed `master` for a delivery file now gets the master check, which an H.264 and AAC file fails ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Read 768x1344 instead of 768x1366 for an H3 Max take at 768p and 9:16 from the export frame, which now comes from the size recorded in the generator profile; a manifest exported before this release reads 768x1366, where the takes measure 768x1344, so export again; the conform also takes the size of the takes when the manifest differs from them in the long side alone, with the warning `timeline_size_from_takes` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- fal-media: Add standing approvals: the user's words for a class of trim, recorded once in the run state with `falkit run allow --class head_trim|tail_trim --max-s SECONDS --words "..."`, let `falkit review --verdict pass --standing CLASS --use FROM-TO` pass the blockers that one cut removes, as the user's pass citing their words, within the limit; every other finding, a redraw, a pick and a relip still stop for the user, and a run with no one to ask stops and reports; whether users give such words is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit series resync N`, which writes the current bible sha into an open episode's package and lists what the bible changed since ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Name in `series check` an open episode whose sha is stale and warn on one that stands behind an earlier episode that is not closed ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit series plates add`, which records the plate of a state that an open or released episode's `series_delta` starts (series-bible 0.2.0, `pending_episode`), which the close takes off and `series cast` copies ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit series plates swap PACKAGE --old PLATE --new PLATE`, which points a package, sealed or not, at another plate of the same subject, leaves the identity anchors and seals it anew; the export that follows changes only the requests of the shots that show the subject, and `falkit plan adopt` carries over the work that passed ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-verify --platform master` and its master spec: four dated rows (a QuickTime `.mov`, ProRes or DNx, linear PCM sound, the decode) with no GOP, size, rate or loudness row, so the project's size and rate are given with `--expect size=768x1344 --expect fps=24` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-make-look --display`, which writes the cube for Rec.709 display codes, which the series look of a project without colour management needs: it decodes by gamma 2.4, applies the look as in Intermediate and encodes again ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit fetch --plan PLAN --step ID --call CALL`, which fetches one call of a request ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit ledger export --call CALL`, which exports a call that no request takes ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add series-bible 0.2.0 (`states[].until`, `changes.base_expression`, `changes.build` and `changes.drops`, a prop's `states`, `library[].pending_episode`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add production-package 0.14.0 (the same state fields in `series_delta.states_started`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Read in `falkit judge record` the reply from a fenced block or with prose around it, an answer keyed `Q11:anatomy` or by the question's name or text where the numbers shifted, and a stray field or an `observed_ratio` on a question that is no size question ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Keep in `falkit judge record` a failed motion question without `cells` and a prop the plan's `shows` does not list, each with a note; refuse only an answer it cannot read ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Hold a critical or major question, or a size, that the judge left `unverified` as an open finding of that weight with a flag decision, which the user clears; it is no longer a pass ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Match in `falkit plan status` a call to a request under every address the bytes of its local files went up under, not the newest alone, so a second upload of a file no longer offers a paid request again ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Fetch with `falkit fetch --plan PLAN --step ID` every call of the step that has a result (a candidate take too) where it fetched one, and with several calls print a heading over each and, with `--json`, one document `{"calls": [...]}` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Export with `falkit ledger export --plan` the calls that the plans' requests take and those named with `--call`, and say on stderr how many calls of the shared ledger it left out, where it took in every call of the data home ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Stop a character, look or prop plate carrying the clauses of the style line that name a place on a plate on a plain ground (the place words gained lighthouse, tower, island, coastline and canyon) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Let a state end (`until`) and replace or drop an identity anchor, give a prop states as a character has, and tell each character in `dramakit package export` as of the state in force when the episode starts ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Make CHR-009 and CHR-019 agree on the wording of the plate of a state, make CAN-001 and CAN-005 say that an earlier episode counts only once it is closed, and make CAN-016 accept an exit shown by the empty place or a closer shot aboard ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Send a shot where a character's face is hidden that character's front view, else the first view the package holds, as the anchor of their look ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Take a manifest's frame from the size recorded for the tier and ratio of the brief, 768x1344 for H3 Max at 768p and 9:16 (28 of 28 takes of the three-episode pilot, 2026-11-06); a tier or generator with no recorded size derives it from the ratio as before ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Print in `dramakit package export` the requests carried over from the earlier revision's plan ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Pad a lip-sync line under 2 s on H3 Max with the sound around it to the 2 s the model takes, which `falkit plan check` says in its refusal; whether the model keeps its mouth still on the padding is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `--max N` (1 or 2) to `falkit judge record`, `fix` and `redraw` so the run can set the redraw limit; flag a chain at the limit with the limit named, and make `judge redraw` refuse it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- davinci-resolve: The `dvr-verify --platform master` rows rest on encyclopedia and library pages of low to medium confidence; a 2 s ProRes 422 HQ file made with ffmpeg (2026-11-06) passed container, video, audio and decode; no master from Resolve was judged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: `dvr-make-look --display` wrote a 33-point cube (2026-11-06, no Resolve); how it looks on a series picture is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Stop `colour_kept` firing on a state edit that puts a person on a plain ground (48 percent in the pilot); measure an edit from a face picture inside the face, as a picture made from several are ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Take the size of the conform timeline of a series episode from the takes: it was 768x1366 while the takes are 768x1344, and `dvr-probe` warned on every shot ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Say "every text but the written words" in the `artefact` prevention of a plan with a shot about writing, which asked to keep written text out ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add a repo test that keeps any fenced skill example from starting a line with `sleep` or `==`, which the harness refuses or the shell runs as a command ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Give the fixture of the series tests the voice ids, a hook for the character whose face is hidden, a supported resolution and a shown fact it lacked ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.13.0] - 2026-11-06

### Breaking changes

- Upgrade the plugins in lockstep ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Write production-package 0.13.0, generation-plan 0.10.0 and assembly-manifest 1.3.0 for every package, series or not, which an older dramaturgy, fal-media and davinci-resolve refuse ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Write generation-ledger 0.6.0, which an older davinci-resolve and an older dramaturgy refuse; dramaturgy 0.13.0 refuses a 0.3.0, 0.4.0 or 0.5.0 export with both versions named, so the ledger is exported again after the update ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Write each plugin's review-page section as 0.8.0; the bundled page still reads a 0.7 section ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Keep reading: dramaturgy every package from 0.1, fal-media every plan from 0.1 and davinci-resolve every manifest from 0.1 and every ledger from 0.1 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Mark the takes of a plan with a `series` block with six characters of a hash of its plan id, so the calls that an earlier build of this release made for such a plan no longer match their requests and `plan status` would offer them again at full price; a plan without a `series` block marks as before; do not resume a series plan whose calls an earlier build made ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- dramaturgy: Add a series: the `drama-series` skill and `dramakit series` run a series of episodes from one bible, `series/bible.json`, which holds the static part (premise, world rules, format, style, cast, places and props) and the running canon (facts, loops, secrets, states, status, the window of the next three to five episodes, the library of plates, the look, the intro and the outro) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Hold every bible write to the contract, keep the file before it in `series/history/`, log it with the date and the user's words, and render it again into `series/handbook.html`, a page with no script and no network, light and dark, whose episode log is paged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit series init`, `show [--as-of DAY]`, `handbook` and `check`, which start, read and check the bible ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `series open`, which makes the film folder of an episode and the brief of its package from the bible, and `cast`, which copies the cast, places, props and the plates current at the episode's story time (a character who has exited or died is left out, unless the episode is set before the exit or returns them) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `series window`, which plans the next episodes, and `release` and `close`, which take a released episode's `series_delta` into canon ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `series adopt`, which proposes a finished package as an episode and moves it into canon one group at a time ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `series plates`, `look`, `intro` and `outro`, which record the library ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `series edit`, `retcon` and `ruling`, which change canon; each command that changes canon takes `--words`, the user's own words, and refuses without them; whether they are verbatim is the skill's rule, which no code can check ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Make story time an integer day with an optional order inside it, so a flashback asks for the canon of its day ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Say in the five skills of a film what changes inside an episode, and add five trigger evals for `drama-series` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Hold the package to the bible with `dramakit check` rules CAN-001 to CAN-011 on an episode (a character who has gone, a secret nobody knows, a prop held twice, a plate of the wrong state, a loop closed that is not open, a cast field changed, a flashback that contradicts later canon, a real person without consent, a borrowed character that differs from its owner, a footage count that goes back, a brief that differs from the series), none of which is waived, before any money is spent ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Ride the judged pass `canon` (CAN-012 to CAN-016: voice, motive, the rules of the world, tone, and what the series delta misses) on every round but a cut round, with a numbered sheet that quotes the canon as of the episode ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Refuse in `dramakit package export` an episode while a scripted finding is open, while the canon round is missing or judged another bible or script, or while a judged finding stands that no ruling of the user clears; a waiver clears none ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add the retcon, proposed by the agent and recorded on the user's words, which supersedes facts and re-checks the episodes it reaches ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `series` to a plan, `falkit budget show --series SERIES_ID --plan FILE`, which sums what the calls of those plans cost, a `series` mark on each call in `falkit ledger export`, and `--series DIR` on `falkit journal list` and `stats` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Send a file that a series bible lists as a real person's source or plate only once the bible records their consent: `falkit upload` and `falkit plan check` refuse it, by the sha256 of the file alone, so a prepared copy or a person's picture nobody listed is not caught ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Say in `media prepare` and `plan next` how long ago a reused upload went up ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Link on the review page the take a repeated one may duplicate by its path ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Treat a manifest with `project.series` as an episode: the conform lays the series intro before and the outro after the main line, moves every stem and cue by the intro's length, puts the series LUT on node 1 of every picture and insert, and refuses a look or a clip whose bytes differ from those planned; a plan with no series is byte-identical to before ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Judge a master against `project.loudness_target` (`loudness_off_target`, past 1 LU) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `--loudness-target` and `--look-reference` to `dvr-verify`, the second a ninth check, `series_look`, from the luma histogram and the mean Lab colour difference against a reference episode ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Listen in `dvr-transcribe --check` also to every generated take whose own sound plays as ambience or effects, and record `speech_in_take` for speech nobody scripted and `speech_doubled` for a line the take already speaks while a voice stem says it again, with the seconds, the words heard and the route that draws the voice out with Demucs ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add series-bible 0.1.0, new, owned by dramaturgy and read by dramakit and, for consent, by falkit ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add production-package 0.13.0 (`brief.series`, `assets[].plate_id`, `series_delta`, `tail.canon`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add assembly-manifest 1.3.0 (`project.series` with the look, intro and outro, and the series loudness in the existing `project.loudness_target`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add review-page 0.8.0 (the drama `canon` list, whose open entries are among the needs) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add generation-plan 0.10.0 (`series`) and generation-ledger 0.6.0 (`series_id`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- davinci-resolve: Let the finishing gain of `dvr-deliver` reach 24 dB where it stopped at 12, and note a gain past 12 dB on the finish line as lifting the noise floor with the speech ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Take up to 8 passes in `dvr-deliver` where it took 4, since two pilot masters (-25.8 and -21.8 LUFS) needed 5 and 8 and 4 stopped 0.3 and 1.1 LU short ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Limit every `dvr-deliver` profile at the oversampled rate, since a 48 kHz limiter let a pilot master through at -0.8 dBTP after AAC where 192 kHz held -1.8 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Run the three launchers with `python3 -I -B`, so a run from a checkout writes no `__pycache__` into it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Measured on the package of one 3-minute music film that names no series (a copy, 2026-11-06): the 0.13.0 exports wrote the same 93 requests and the same manifest as 0.12.1, only `contract_version` and the creation stamp differ, no canon rule ran, and `falkit estimate --plan` gave $52.79 expected and $173.85 in the worst case, as under 0.12.1; a plan that names no series is untouched ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: A 2 s master at -28.0 LUFS took more than 12 dB, landed within 1 LU of -14 LUFS and held the true peak (real ffmpeg, 2026-11-06), and the pilot masters reach -14.2 LUFS at -2.0 dBTP; a gain past 12 dB on speech is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Condense the `SKILL.md` files of `drama-bible`, `drama-story`, `drama-package` and `fal-assets`, moving the text into references ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.13.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Series run on 2026-11-05 and 06 from an impersonal fixture: three episodes were made end to end (plates once, a state of the second episode edited from its parent plate, 39.3, 43.5 and 35.0 s delivered, released and closed, about $16 of fal); on a generated bible of 200 episodes the load took 0.05 s and 1,000 queries as of a day 0.004 s; a bible past 1,000 episodes is UNTESTED; series of footage and of music are proven by examples and tests only ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: In the pilot a planted break (a character who had left, cast in the third episode) was refused at export before any take of that episode; the judged pass ran once on a planted break and found a catchphrase given to another character at the planted line (CAN-012, $0.29 of tokens), and on the clean base it raised three warnings (CAN-013, CAN-015, CAN-016), all true leftovers of the synthetic base; its hit rate beyond that is UNTESTED, and it ships uncalibrated: the rulings are counted for each rule as the data for it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: A series bible's consent check catches a file by its sha256 alone; there is no window after which a reused upload is sent again, since an upload of 2026-11-01 still answered with the same bytes on 2026-11-05 and fal states no lifetime ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: In the sandbox project (2026-11-05) the series LUT held through the conform and through a save and reload, a master frame matched ffmpeg's `lut3d` (mean absolute difference 1.74), a graded episode read 0.88 and a colour difference of 0.18 against its reference, an ungraded control warned at 4.12 and 9.18, and a master at -15.3 LUFS passed a -16 target; the warning limits (a luma shift of 3.0, a colour difference of 2.0) and the 1 LU line are UNTESTED beyond that ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: `dvr-make-look` writes cubes for DaVinci Wide Gamut and Intermediate, barely visible in an unmanaged Rec.709 project, so a series look there needs a display-referred cube ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: On 12 takes of one series, 7 held no voice and 5 held 1.85 to 6.59 s, two of them doubling a stem; the bars of the speech-in-take check (1 s, 2 words, 60 percent of a stem's words) sit between those numbers and are UNTESTED beyond them ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- davinci-resolve: Prepare the series intro and outro in `dvr-prepare` with the shots, so the conform no longer refuses their AAC sound ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Fix colliding take numbers of episodes of a series that repeat their request ids in one ledger: a series plan marks each take with a hash of its plan id, which keeps the id of a marked request at 109 characters or fewer ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Count a redraw after the shot's own tries in `dvr-manifest bind`, which numbered it as attempt 1 beside the shot's own first take and refused two files for it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Stop holding a request that fixes a picture by the findings of that picture, the ones it exists to repair ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Say only "no other text" in the redraw of a shot about writing, lettering or a sign, instead of a blanket ban on text ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.12.1] - 2026-11-05

### Breaking changes

- Upgrade the plugins in lockstep ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Write production-package 0.12.0, generation-plan 0.9.0 and assembly-manifest 1.2.0, which an older dramaturgy, fal-media and davinci-resolve refuse ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Write generation-ledger 0.5.0, which an older davinci-resolve and an older dramaturgy refuse; dramaturgy 0.12.1 refuses a 0.3.0 or 0.4.0 export with its version named, so the ledger is exported again after the update ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Write each plugin's review-page section as 0.7.0; the bundled page still reads a 0.6 section ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Keep reading: dramaturgy every package from 0.1, fal-media every plan from 0.1 and davinci-resolve every manifest from 0.1 and every ledger from 0.1 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- dramaturgy: Mark in a package its opening image, its turn and its ending image (`shots[].key`) and let it name a register (`brief.register`) whose band bounds how long a shot holds, from a documentary-montage hold table (production-package 0.12.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-072, which warns at runs of shots of one length ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-073, which warns at a key shot that does not stand out ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add TIM-018, which warns at a hold outside its band ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Carry the key to the request (generation-plan 0.9.0) and the shot of the manifest (assembly-manifest 1.2.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make two candidate takes of a key request, priced in the estimate ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add a read-only `take-pick` agent that offers a pick between two passed candidates, asked in both orders and held only when both name the same take, which becomes the kept take only on the user's word (review-page 0.7.0); whether the pick agrees with a person is unmeasured ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Follow in bind the take the ledger marks kept, and lead each scene of the CDL proposal with its key shot; every value is UNTESTED on a film ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Let a brief record the user's lyric file (`brief.song.lyrics_file`), which the review round places against the shots ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Send a take made against the song the slice of the vocal stem, else of the full mix, with a `singing` block in its H3 prompt ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Let SHT-058 pass a wide performance sung from behind or in profile ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add SHT-074 and SHT-075, which keep story pictures in a music video and its interludes, and SHT-076, which has the judge look for a lyric illustrated literally ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Mark a take made against the song in the manifest (`song_sync`, assembly-manifest 1.2.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Hear in `dvr-transcribe --check` only such a shot's lip-sync line as sung; the values and the singing sentences are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add the cut round: `dramakit review view --cut` reads a bound assembly manifest and writes contact sheets of three frames a shot, scripted checks of the cut and a motion reading, for the `cut` pass of `drama-review` and its six rules (SHT-077, SHT-078, SHT-079, SCR-040, SCR-041, TIM-019) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit measure sound --speaker`, which compares each speaking person's voice in a take with their voice line by ECAPA speaker embeddings (generation-ledger 0.5.0, review-page 0.7.0), for display, with no threshold and no take measured ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add production-package 0.12.0 (`shots[].key`, `brief.register`, `brief.song.lyrics_file`), assembly-manifest 1.2.0 (`key`, `song_sync`), generation-plan 0.9.0 (`requests[].key`), generation-ledger 0.5.0 (`files[].metrics.speaker`) and review-page 0.7.0 (an attempt's `pick`, `metrics.speaker`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Ask for two candidates of each key request in a plan with key shots, so it costs one extra take per key request unless `falkit plan candidates PLAN --n 1` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Measured on a copy of the data home of one 3-minute music film (2026-11-05): the 0.12.1 export of its package changed only the prompts of its seven takes made against the song, a plan with no key request priced exactly as under 0.12.0 ($52.79 expected, $173.85 in the worst case) and adopted the same in a dry run, and the same plan with three key shots priced $2.59 more expected and $2.72 more in the worst case ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make the packages of the speaker measure (torch, torchaudio, speechbrain 1.1.1) optional: without them only `falkit measure sound --speaker` stops, and `falkit doctor` warns ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Check the vocal stem in the exports: a `brief.song.vocal_stem` whose file is gone or whose bytes no longer match its sha256 refuses both exports (exit 2, the path and both hashes named), since a take made against the song is sent a slice of it and the manifest passes its hash on ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Read `project.vocal_stem` without checking that hash ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: The cut round pass ships uncalibrated: a pilot of two isolated judge runs on one film's cut found its real late hook and showed that the planted boards need a redesign before a calibration round ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.12.1, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.12.0] - 2026-11-05

### Breaking changes

- Upgrade the plugins in lockstep ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Write production-package 0.11.0, generation-plan 0.8.0 and assembly-manifest 1.1.0, which an older dramaturgy, fal-media and davinci-resolve refuse ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Write generation-ledger 0.4.0, which an older davinci-resolve and an older dramaturgy refuse; dramaturgy 0.12.0 refuses a 0.3.0 export with its version named, so the ledger is exported again after the update ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Keep reading every 1.0.x manifest ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Require Python packages where a command measures: fal-media's measures need numpy, opencv-contrib-python and mediapipe, while its hooks and its plan, estimate and doctor commands import none ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Require davinci-resolve's numpy, scipy, soundfile, Pillow, librosa, jsonschema, faster-whisper, torch, beat-this with its four helpers, demucs and opencv-contrib-python, declared in `requirements.txt`; each command imports only what it uses, and a missing package fails that command with the one line that installs it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- fal-media: Find the faces of a still or a take (YuNet) and score each against the face pictures of the person the request shows (AuraFace), with the colour of the skin and its drift, and hear whether a take's sound follows the audio it was given and how far the voice leads or lags the lips (Face Landmarker, read against ITU-R BT.1359-1) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Put the measures into generation-ledger 0.4.0 (`metrics`) and onto the review page, with each person's face drift across the film's takes (review-page 0.6.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add a prefilter in front of the judge: a black, flat or repeated take fails without a judge and holds what takes it until the user passes it ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Offer a relip when a take's measured lip offset falls outside +90/-185 ms, and an H3 Max insert or extension offered and priced for a flagged take, written into the plan as `repairs` (generation-plan 0.8.0); each repair is the user's yes ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add a failure registry of corrections, priced restagings and prevention sentences per journal tag ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Price H3 Max reference audio, and refuse an entry that carries no voice of a person the take shows speaking ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Count in `journal stats` the passes made again and the verdicts the user overturned ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add a location's ambience bed (`audio_cues[].bed`, production-package 0.11.0), which plays under every scene of its place; with `source: generate` it is one request of kind `sound` to Stable Audio 2.5 (generation-plan 0.8.0, $0.20 a call, how it sounds UNTESTED) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Give beds and voice-over lines in the skeleton (assembly-manifest 1.1.0) a lead and a tail, which the Resolve conform places as J and L cuts, while a take's own sound and a lip-sync voice keep to their cut, a limit written down ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Ask in the prompt for the sound of its event (`sync_sfx` at `event_s`) of a shot whose take makes it, and hold in `dramakit takes fit` that second against the impact onsets of the kept take ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Find in `dvr-analyze-music` where the voice sings, in a vocal stem the user supplies or in one Demucs separates only behind `--separate`, find the beats and downbeats with Beat This!, and write them as song-analysis 0.1.0 (`--out`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Print song analysis with `dramakit brief song` for the brief, keep a singing or lip-sync shot inside one stretch of the voice in SHT-071, and draw the bar lines from the downbeats in PKG-019 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Hear in `dvr-transcribe --check` each voice line against its script, a sung line from the vocal stem ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Compare in `dvr-manifest skin` the skin of each face across the in-scene cuts ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Find in `dvr-render run --plan` a cut that slipped by frames, a black or a frozen cut, a colour jump at an in-scene cut, with a CDL proposal toward the scene's longest shot, and a jump of the noise floor at a cut; each check is reported and gates nothing ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-tracks plan|apply`, which gives an audio track another channel layout by rebuilding the timeline under a new name and names the level change of each item, run once live on a copy in the sandbox project; a loudness target may raise a gain by up to +12 dB ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add story facts (`script.facts`, PKG-020) and plot holes (SCR-039, whose finding is withdrawn unless it quotes two places) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Count review labels apart from the findings ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Judge every review pass by the read-only agent `dramaturgy:drama-judge` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Put `bin/dramakit` on `PATH` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Send H3 Max a sample of each speaker's voice, which takes effect once a probe sets `speech_audio` (UNTESTED) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add production-package 0.11.0 (`script.facts`, `sync_sfx` with `event_s`, `audio_cues[].bed`, `brief.song.vocal_stem`, `vocal_activity`, `downbeats_s`), generation-plan 0.8.0 (kind `sound`, `shows.people[].speaks` and `voice`, `repairs`), generation-ledger 0.4.0 (`metrics`), review-page 0.6.0 (the measures, the drift, a `relip` decision, a `sound` attempt), assembly-manifest 1.1.0 (`lead_s`, `tail_s`, `bed_for`, `sync_sfx`, `project.vocal_stem`), the first minor after its major, and song-analysis 0.1.0, new ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Of the measures, only the relip offer acts on one; every floor was set on one CC0 photo and synthetic sound, with no take measured (UNTESTED) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: The prefilter values come from one film's 139 takes, UNTESTED against takes a person labelled ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: `falkit judge relip` refuses every relip today, since a lip-sync is priced by the length of an output not yet made, and no repair has run on a billed call ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: The limits of the cut checks rest on one film (UNTESTED beyond it) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Ran the conform and the render with its cut checks on a live Resolve and found that a DRX applied to the timeline's own graph grades nothing, so the colour skill grades each clip's graph ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Load model weights on first use into one cache per user and plugin, `$XDG_CACHE_HOME/mozg-video/<plugin>/weights`, from pinned hosts, and keep them only when size and sha256 match: 265 MB for fal-media, up to 1.8 GB for davinci-resolve; dramaturgy still uses the standard library only ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Measured on a copy of the data home of one 3-minute music film: the 0.12.0 export wrote the same 93 requests with the same inputs as 0.11.0, only `contract_version` changed; `plan adopt --dry-run` kept the same outcome per request (35 adopted, 46 refused, 12 skipped; resolved input sha256 equal for 93 of 93), and `falkit estimate --plan` gave the same total ($52.79 expected, $173.85 in the worst case) with a relip reserve of $0, so 0.12.0 reopens and reprices nothing ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Condense the `SKILL.md` files of `fal-run`, `drama-audio`, `resolve-assemble-ai-media` and `resolve-colour` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.12.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.11.0] - 2026-11-04

### Breaking changes

- Upgrade the plugins in lockstep ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Write production-package 0.10.0 and generation-plan 0.7.0, which an older dramaturgy and an older fal-media refuse ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Write generation-ledger 0.3.0, which an older davinci-resolve refuses; an older `falkit` refuses a stored scan with an impact onset and reads the upload record of a frame as a damaged row ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Go stale on judge records filed before 0.11.0 where today's sheet differs; `falkit judge backfill` has them judged again ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- dramaturgy: Write in the plan export each joint between two takes on both requests (`joins`, generation-plan 0.7.0): every cut within a scene, every continuous joint and the cuts into and out of an insert, a reuse through its window of the take it plays ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Judge each joint as a pair once both takes passed their own judge (`falkit judge pair`), count the joints in the coverage and the done check, and draw them on the review page (review-page 0.5.0); a pair fault is a flag for the user: pair redraws stay off until the hits and false flags of the pair judge are measured ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Carry in the ledger export (generation-ledger 0.3.0) what the judge saw at each out point, the usable stretches and impact onsets of each take and the take each cut keeps ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Read the ledger export (`dramakit takes observe`, `takes fit`) and propose a start state, a carried sentence, a retake or a window, each the user's yes or no on the review page; run on the contract examples only ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Let a take open on the end of the take before it: `first_frame_source: take_end` in the package becomes the media form `@frame:<request>:<seconds>`, which fal-media cuts, refuses near black and mends by drawing the source take again; UNTESTED on fal ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Let the judge write a prior before it answers and gain the contact, reflection, clear-frame, end-state, light-on-people, medium and skin-colour questions ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Find impact onsets in the scan of a take (scan version 2) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Send one probe per premise class before the rest of its class, with a warning while a class is untried ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add production-package 0.10.0 (`first_frame_source`, `premise`, tracked `scope`, `style_family`, a location's `light` and `close_spec`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Put the light of the place and the close detail in the prompts ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add rules SHT-066 to SHT-070 and a ninth question for SHT-050 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Put every voice stem above the cues in the ducking order ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-mix` gain targets, suggested fades, the summed mix and `apply` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Compare the residual of a master against the mix the timeline held in `dvr-render run --plan` (reported only) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Return Resolve after the render to the Edit or Color page it found ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Record traps measured in the sandbox project on 2026-11-04 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add production-package 0.10.0, generation-plan 0.7.0 (`joins`, `premise`, `shows.light`, `shows.medium`, `shows.people[].seen_in`, `@frame:`), generation-ledger 0.3.0 (`impacts`, `observed`, `usable`, `kept`) and review-page 0.5.0 (judged joints, observed takes) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Describe in the production-package and assembly-manifest schemas the `duck_priority` order, the higher number on top, with no change of shape ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Measured on a copy of the data home of one 3-minute music film: the 0.11.0 export wrote the same 93 requests with the same inputs as 0.10.0 except `joins` on the 69 video requests, and `plan adopt --dry-run` kept the same outcome per request (35 adopted, 46 refused, 12 skipped; resolved input sha256 equal for 93 of 93), so 0.11.0 reopens nothing ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Ran a fresh calibration round of the judge on the takes of one film, one isolated judge per take on the 0.11.0 sheet; held out, 14 takes: of 5 rejected by the reviewer 4 redrawn and 1 passed; of 2 rejected by the agent 1 redrawn and 1 passed; of 5 passed with a named fault 1 redrawn, 1 flagged and 3 passed; both clean takes passed; the leaked take was flagged and is reported apart ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: The fault a reviewer named at the review of the cut was caught in 4 of 13 takes (1 of 13 under 0.10.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: One wording fix was made on the tuning half (the prior's example, an empty list where a plan lists no people or props, a take sent no first frame); 11 of 52 answers were refused for their format: the five before the wording fix were judged again on the new sheet, and each later refusal passed on one retry with the refusal message ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: `light_people` and `medium` were asked of no take, since no plan of that film sets `shows.light` or `shows.medium`: UNTESTED; hits on other films: UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Condense the `SKILL.md` files of `fal-run` and `fal-plan` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.11.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Correct the 0.9.0 calibration sentence "none of 4 clean ones", which was wrong: a review of the cut found faults in four takes of the round: two held-out clean takes are rejected (a broken mirror reflection, a figure inside the mirror), one tuning take gains an anatomy fault and one a swing that breaks the glass with no contact; the halves keep their membership; on the 14 held-out takes the recorded decisions are now: of 7 rejected takes 4 redrawn, 1 flagged and 2 passed; of 5 passed with a named fault 2 redrawn, 2 flagged and 1 passed; both clean takes passed; the leaked take is reported apart (flagged) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.10.0] - 2026-11-03

### Breaking changes

- Upgrade the plugins in lockstep: an older `falkit` reads a verdict row with `disposition` or `codes` as a damaged line, and an older `dvr-manifest` cannot read assembly-manifest 1.0.0, so update every install that shares a data home together ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add assembly-manifest 1.0.0, the first major of a contract: the fields it removes are refused with a message that names 1.0.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- Add quality records across the suite: a judge finding becomes a QC record of the file it judged (`blocker`, `issue` or `fyi`, with a category, a disposition and who decided it), carried by generation-ledger 0.2.0 and drawn by review-page 0.4.0 as QC rows by shot ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Hold every request that takes a picture with an open blocker or a newest user `redo`, and call a plan done only when each chosen file has a current judge record or the user accepted it unjudged in writing ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Bind no attempt with an open blocker or a newest user `redo` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Let only the user clear a blocker or waive an error: an agent's pass needs a written reason and never clears a blocker ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit judge status` and `judge backfill` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Make a picture that loses most of the colour of the one it was made from a finding (`shows.palette` exempts a monochrome film) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Refuse in `plan check` a prompt that lost a sentence of `context.prompt_literals` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add seed markers that tell the takes of one request apart on endpoints without `end_user_id` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit budget allow`, which records a retake allowance in the user's own words ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Hold a request refused twice ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add a ledger checkpoint ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add a `SessionStart` hook after a compaction or a resume ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Pin and price plain MiniMax H3 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add production-package 0.9.0 (`brief.palette`, the decider of a waiver, the insert sound `duck`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Write generation-plan 0.6.0 and the manifest skeleton as assembly-manifest 1.0.0 in the export ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add the profile `h3@1` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add rules CHR-026, CHR-027, SHT-063, SHT-064 and SHT-065 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Show at each gate the film's review page and ask Approve or Reject ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Read and write assembly-manifest 1.0.0 in `dvr-manifest` and lift 0.1 to 0.4 in memory ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Weigh in `bind` the QC records of one or several ledgers and refuse a generated take nobody judged unless the user gives `--accept-unjudged REASON` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Give each audio track the channel layout of its files in the conform, set `project.fit` and `project.take_sound`, mute the takes that should be silent, place stills, holds, title cards and dissolves, play the beds `dvr-prepare` bakes with dips under `own` and `duck` inserts, write report version 3 with an `items` map, and audit fit, length, muted takes and the file each clip plays ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Add `dvr-prepare reel`, `dvr-mix plan`, `dvr-project open|create`, `dvr-doctor launch`, `dvr-manifest notes`, `dvr-render review` and the `review` delivery profile, and judge the sound of the master check from its samples ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add production-package 0.9.0, generation-plan 0.6.0 (`shows.palette`, `context.prompt_literals`), generation-ledger 0.2.0 (`qc`), review-page 0.4.0 (QC rows, a muted shot) and assembly-manifest 1.0.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add trigger evals: each plugin ships `evals/` for `claude plugin eval`, 27 cases for fal-media, 77 for davinci-resolve and 43 for dramaturgy, each skill with three requests it must take and near misses a sibling owns ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- tools: Add `tools/lint_skills.py`, which enforces 20,000 characters for a `SKILL.md`, the description shape (the capability, then "Use when", then "Not for" naming the sibling in `(use name)`), a generated table of contents in every reference over 100 lines, and no emphasis caps in prose ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Rewrite every skill description capability first, cut each body's "When to Use" to one scope line with redirects that agree with its description, and replace emphasis caps such as NEVER and MUST with rules in lower case with their reasons ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Trigger evals before and after that rewrite, one run each on Sonnet (2026-11-03): fal-media 27 of 27 both times, davinci-resolve 75 of 77 then 71 of 77, dramaturgy 40 of 42 then 40 of 43; every miss after the rewrite loaded no skill at all, and the six descriptions widened after that run are not measured again ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Measured: the 0.10.0 export of one 3-minute music film's package writes the same 93 requests with the same inputs as 0.9.0, only the journal `context` and the contract version change; `falkit plan adopt --dry-run` keeps what it kept before, so nothing is reopened and nothing is to be priced again ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Remove the generation-ledger and review-page schemas, which only its tests read; each install is 34,195 bytes smaller ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Remove the production-package schema (41,385 bytes smaller) and remove library code that no command, hook or skill used ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- The Resolve calls behind the new davinci-resolve commands never ran live (UNTESTED) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.10.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- Block with a reason (exit 2) in the Resolve guard when its own code fails to load or fails outside its error handling; such a fault used to exit 1, which Claude Code does not treat as a block ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Refuse as JSON in every plugin an integer a float cannot hold and a number of more than 4,300 digits, and refuse by name `ffprobe` output with a repeated key (two FLAC comments joined, `ffprobe` 6.1.1) instead of reading it with one value lost ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.9.0] - 2026-11-02

### Breaking changes

- fal-media: Read the adoption row's optional `redraw_step` as a damaged line in an older `falkit`, so update every install that shares a ledger home first ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- fal-media: Make the physical judge watch a take's motion and draw a failed picture again: `falkit judge scan` decodes every frame once and finds a cut, a flash, black frames, a freeze and a bad start ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Show a take as contact sheets of 12 cells at four frames a second with its last frame large in `falkit judge sheet`, and ask timed questions that name cells: a person or prop that appears or vanishes, a count that changes, merged limbs, morphing, and from the shot's `shows.motion` whether the action happens, the end state is reached and a locked-off shot holds ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add the decision `redraw`: a take with a critical fault, a still whose two edits are spent and a first or last frame whose framing failed are drawn again by `falkit judge redraw` from the prompt amended with the judge's fix sentences, at most twice per request, inside a redraw reserve that `falkit estimate --plan` keeps; a take is judged against the request its call sent ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Write generation-plan 0.5.0 in `dramakit package export`, whose video requests carry `shows.motion` (start state, action, end state, camera words, `static`) for the motion judge ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Send a first or last frame at a medium close-up or closer its people ahead of the place plate with a sentence that keeps the camera close (UNTESTED on fal) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add generation-plan 0.5.0 (`shows.motion` on a video request, and `redraws` on a request that draws another again) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add review-page 0.3.0 (the decision `redraw`, the seconds of a judge finding and the request a redraw replaced) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Carry a passed redraw chain over in `falkit plan adopt`; the adoption row gains an optional `redraw_step` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Count a figure in a mirror or glass as a person in the physical judge unless it copies someone in view, after a calibrated take with two extra figures in a mirrored wall was passed as reflections ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Move the replay expectations of the two calibration rounds of 0.8.0 from `flag` to `redraw` for the takes with a critical fault (4 of the first round, 6 of the second), and add cells to a timed failed answer in the replay helper ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: A calibration round on the takes of one film is kept as a replay fixture: on its held-out half (14 takes) 4 of 5 rejected takes were redrawn and none of 4 clean ones; the scan's thresholds, the hit rate beyond that film and whether a redraw cures the fault are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.9.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Make the judge's last frame the last decoded frame, with every time from the decoded frames; in 0.8.0 it was the frame about one second before the end, so the ending of a take was never judged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.8.0] - 2026-11-02

### Breaking changes

- fal-media: Read the adoption row's optional `fix_step` as a damaged line in an older `falkit`, so update every install that shares a ledger home first ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- fal-media: Add a physical-world judge for every fetched still and take: `falkit judge sheet` builds a numbered question sheet from the plan (anatomy, support, interpenetration, duplicates, a flash of another scene, the people, faces and clothes, sizes measured as ratios, debris, the place, its light and the framing) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add the agent `physical-judge` (Sonnet, `Read` only), which answers the sheet with the picture alone, and `falkit judge record`, which decides pass, fix or flag; `fal-run` and `fal-assets` run it after each fetch ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Repair a still that fails a critical or major question with `falkit judge fix`, an edit on `nano-banana-pro/edit`, at most twice, inside the worst case that `falkit estimate --plan` now reserves for it; a take is flagged at the gate, and its motion is not judged ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add production-package 0.8.0, which gives a character `height_cm`, a prop `size_cm` with its `size_axis`, and a staged subject a `face` ruling (`out_of_frame` or `hidden`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add rule CHR-025, which asks for the sizes where a prop shares a shot ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add to the prompts the part `scale`, one size sentence for each sized prop against a person or another prop, and the part `cast`, a short look line for each person in a take that opens on a first frame; whether either holds on fal is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add generation-plan 0.4.0: a request carries `shows`, what its picture is to show (the people with their heights, clothes, face rulings and reference pictures, the props with their sizes, the place), and a fix carries `fixes`, the request whose picture it edits; the judge builds its questions from `shows`, so a plan without it gets the general questions only ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add review-page 0.2.0: an attempt shows the judge's decision, the failed questions with the judge's evidence, the minor remarks apart and the picture a fix repaired; a flagged take nobody answered is a need at the gate ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- fal-media: Carry a passed fix chain over in `falkit plan adopt` to a plan exported again, refuse a picture the judge flagged unless a user passed it, and stop when the generation journal cannot be read; the adoption row gains an optional `fix_step` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Two calibration rounds on one film by hand-started agents are kept as replay fixtures; the judge's hit rate and whether an edit repairs the fault are UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.8.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.7.1] - 2026-11-01

### Breaking changes

- fal-media: Read the new `adopted` ledger row as a damaged line in an older `falkit`, so update every install that shares a ledger home first ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Features

- fal-media: Add `falkit plan adopt NEW --from OLD --reason TEXT [--step ID]... [--dry-run] [--json]`: a package exported again with only the wording of its prompts changed no longer reopens the work already passed: a request of the new plan takes over the verified take of the same request in the old plan when the id, kind and endpoint match, the old take is not judged redo, and the resolved inputs differ in nothing but the prompt ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Write each adoption as one `adopted` row of the ledger, which holds only while the new request's input stays the same; `plan status`, `plan next`, `ledger export` and the review page count the adopted call as the take ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- fal-media: Tested `plan adopt` offline; UNTESTED against rows a live hook wrote ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.7.1, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.7.0] - 2026-11-01

### Features

- dramaturgy: Let a take end on a picture: production-package 0.7.0 adds `shots[].last_frame`, sent as `end_image_url` on H3 Max and Seedance 2.5 image-to-video: an edit of the shot's own first frame, the first frame of the next shot joined by a cut, or a frame drawn from the plates ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add rule SHT-062, which checks `last_frame`, and make SHT-060 read the brief of a synced shot's last frame ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Prompt a shot that opens on a first frame by motion alone (start state, action, camera, sound, end state), about half the words, without the cast and setting the picture already shows; a static shot adds that the camera stays locked off and the framing holds ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add a generation journal, `journal.jsonl` beside the ledger, with the exact input of each call, how it ended, and every verdict with tags from a closed list (`falkit review --by agent|user --tag`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit journal list` and `falkit journal stats` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add generation-plan 0.3.0, which carries the `context` of each video request into the journal ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- dramaturgy: Whether a take lands on its last frame is UNTESTED on fal; whether the motion-only prompt cures the pull-out of image-to-video close-ups is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.7.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.6.0] - 2026-11-01

### Features

- dramaturgy: Hold faces from shot to shot: production-package 0.6.0 adds `turn`, how far a staged face is turned from the lens, and `view`, which view of a face a picture shows ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit faces crop`, which cuts a kept face sheet into one picture per view, and make the export send each first frame and each shot that takes references the view that fits the facing and turn of its character ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Frame a face in a first-frame prompt by the body (waist up, chest up) instead of a shot size, repeat the identity anchors of each character, and light the face apart from the light of the style ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add four warnings for a first frame that is the only source of a face: SHT-058 (the face turned away or in profile), SHT-059 (framed wide), SHT-060 (an open mouth in the start state or the brief of the frame) and SHT-061 (the performance shots framed alike) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Add `falkit recast`, which offers a take rejected for its face a recast with `minimax/h3-max/recast` from the front view of the face sheet, priced at the takes gate and with consent for the photo; whether the lip-sync and the wardrobe survive is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- Take several plans in `falkit ledger export` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Count a call with no attempt number in `dvr-manifest bind` after the earlier ones of its shot, so the newest usable take wins and a failed recast falls back to the take ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- All four plugins carry 0.6.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.5.0] - 2026-11-01

### Features

- Add a film folder, `<project>/<FilmName>/`, named at G1: the package carries `brief.film_folder` (production-package 0.5.0), the plan `film_folder` and an `out` per request (generation-plan 0.2.0), the manifest `film_folder` (assembly-manifest 0.4.0) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Send the drama files to `drama/`, fetched files to `media/` by kind with every take attempt under `media/takes/<shot>/`, prepared media to `media/prepared/`, Resolve plans and copies to `resolve/`, the delivered film to `delivery/`; `.mz` keeps run state only ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add a review page at every gate (contract `review-page` 0.1.0), `<film>/review/index.html`: `dramakit review page`, `falkit review-page` and `dvr-review-page` each write their section and open it; it shows the whole gate message, what needs a decision, the brief and its beats, a timeline strip, storyboard cards with the shots changed since the last approval marked, the references, an animatic, every take attempt and the montage with its render and QC; the chat keeps a short summary before Approve or Reject ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Add `dramakit package export --sketch-plan`, which plans review-only sketches (nano-banana-2.1 at 1K) of the shots that changed since the last approval; a sketch never reaches an export ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- dramaturgy: Ask the resolution at G1 in `drama-brief` with its price per second of take ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Hold a place plate empty and warn in the new rule CHR-024 when the style line names a character, place or prop ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Compose a first frame's plates into the moment of the brief ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Put song beat edges on whole bars ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Keep judged rules with nothing to read idle ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- dramaturgy: Smaller rule fixes are listed in its CHANGELOG ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.5.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Treat a phone JPEG photo as a picture again; ffprobe gave it the length of one frame, so `plan check` and `media prepare` called it a video and refused it for `image_urls` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.4.2] - 2026-11-01

### Changes

- All four plugins carry 0.4.2, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Fixes

- fal-media: Stop recording as an output the preview that fal's MCP server adds beside a finished image; `falkit fetch` refused it, so the image was never verified and every request waiting on it stalled; verify a call stored with such a link from the file already fetched, with no new call ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.4.1] - 2026-11-01

### Features

- dramaturgy: Add silent song sections: `brief.song.sections[].silent` marks a stretch of the song file that holds no bars of the song (silence padded before or after it, a pickup before the first downbeat, the ring-out after the last hit) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Count the bar grid from the first section that is not silent (PKG-019) and warn of a take made against the song that follows silent sections alone (SHT-057) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add `production-package` 0.4.0 with that field; dramaturgy reads 0.1 to 0.4 and writes 0.4.0; `assembly-manifest` stays 0.3.0, since it carries no sections ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- All four plugins carry 0.4.1, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.4.0] - 2026-10-31

### Features

- Add inserts across the suite: a short shot laid over the picture of a longer one (`insert_over`, `at_s`) that adds no time, its sound under, added or its own (`insert_sound`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Plan and check inserts (SHT-054 to SHT-056) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Cut the sound a synced insert follows (`@part:`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Place inserts on V2 and up and lay or cut their sound (see the changelog of each plugin) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Let a face speak or sing on H3 Max: a shot may open on a drawn first frame (`first_frame`, an asset of kind `first frame`), and its request goes to image-to-video with the voice or the song as target audio ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add `production-package` and `assembly-manifest` 0.3.0: `insert_over`, `at_s` and `insert_sound`, and in the package `base_sync` and `first_frame`; readers take 0.1 to 0.3, writers write 0.3.0; `generation-plan` stays 0.1.0 and gains the string form `@part:<request id>:<from>:<to>` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add a chain test of a talking piece with three inserts, from the package through the plan, the manifest and bind to the conform plan ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Improvements

- dramaturgy: Name a list item by its id (`script.beats[b3].summary`) in recorded review findings and decisions, so a beat or a shot added in front no longer breaks PKG-011 or drops a waiver ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: State one rule for `not_applicable` in every skill that briefs a judge ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Sung lip-sync was seen once this way on H3 Max; speech is UNTESTED ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- All four plugins carry 0.4.0, the bundle too ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.3.0] - 2026-10-31

### Features

- Add takes and windows across the suite: a generated shot asks the generator for a take and shows a window of it, a shot may show a window of another shot's take, and a take of a music video can be made against the song ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- dramaturgy: Plan and check takes and windows ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media: Cut the song slice a synced take sends (`@slice:`) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- davinci-resolve: Bind and place the windows (see the changelog of each plugin) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Contracts: Add `production-package` and `assembly-manifest` 0.2.0: `take_s`, `take_from`, `song_sync`, windows on generated shots, part seconds in `planned_s`, and the song's `bpm` and `beats_per_bar`; readers take 0.1 and 0.2, writers write 0.2.0; `generation-plan` stays 0.1.0 and gains the string form `@slice:<path>:<from>:<to>` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- All four plugins carry 0.3.0, the bundle too; davinci-resolve goes from 0.1.0 to 0.3.0, so the suite has one number ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Updating the bundle does not update its plugins: each installed plugin is updated on its own (seen 2026-10-31, when the bundle at 0.2.0 kept dramaturgy and fal-media at 0.1.0); the README says to update each plugin ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.2.0] - 2026-10-31

### Features

- Add README banners for the marketplace and each plugin, generated on fal.ai with nano-banana-pro on 2026-10-31, and Mermaid diagrams: the suite flow in place of the ASCII drawing, the dramaturgy skill chain, the fal-media spend guard and the davinci-resolve assembly path ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- fal-media, dramaturgy: Add H3 Max, fal's model built on MiniMax H3, beside Seedance 2.5, and the user's own user-scope `fal` server with a key header as a second sign-in route (0.2.0; see the changelog of each plugin) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- davinci-resolve: Stay at 0.1.0 ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Allow in the repository rule on fal keys in `CLAUDE.md` the user's own user-scope `fal` server to carry a key header that the user set up; the plugin still holds no key, and a key is never read, printed or written to the repository ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

## [0.1.0] - 2026-10-31

### Features

- Add the marketplace `mozg-video` with plugins `davinci-resolve`, `fal-media`, `dramaturgy` and the bundle `mozg-video-suite` (manifests only) ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add root tooling: ruff, mypy strict, pytest, pre-commit, Makefile ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add a commit-message hook: one line, at most 6 words, no AI attribution ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add suite layout rules (tested): marketplace and manifests agree, bundle dependencies resolve, no plugin imports another ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add contract schemas 0.1.0 for `generation-plan`, `generation-ledger` and `production-package`, with the contract rules in `contracts/README.md` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add `tools/sync_contracts.py`, which copies each schema to its consumers (`contracts/consumers.json`) and reports drift with `--check`; the copies are committed ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Make `make check` also run the contract drift check and `claude plugin validate --strict` on every plugin ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add chain tests in `tests/chain/`: the command lines of the three plugins, run as their READMEs show, on generated media and on both production-package examples (`dramakit package export`, `falkit plan check`, `dvr-manifest bind` and `check --strict`, `dvr-conform plan`); skipped on a machine that lacks a program they run or an ffmpeg encoder they need ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Add `tools/skill_text_rules.py`: three text rules for skills (a fenced `python3` call carries `-I` or `-P`, a fenced angle-bracket placeholder is listed with its meaning, no run count is quoted), switched on per plugin in `tools/skill_rules.json`; on for `dramaturgy` ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))

### Changes

- Edit `production-package` 0.1.0 in place: `scenes[].transition` is removed (the first shot of a scene carries the joint between two scenes) and `audio_cues[].file` is added for a cue from the user or the library ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
- Edit `production-package` 0.1.0 in place again: `characters[].looks`, `shots[].looks` and the optional `identity_anchors.build` are added, and `assets[].subject_id` may name a look; the `harbour-morning` examples follow the plate light of `dramaturgy`: the fisherman's plate brief names no light of its own, and the generation plan carries the new light sentences ([877990e](https://github.com/DoctorMozg/mozg-video-plugins/commit/877990ee5eedd6b89c68f948698185b54284d506))
