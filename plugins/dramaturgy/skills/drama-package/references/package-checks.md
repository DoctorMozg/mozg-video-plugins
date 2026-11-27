# Package checks and the seal

<!-- toc:start -->

## Contents

- The stage and the part it writes
- The seal
- The six checks
- Reading the output
- Who repairs what
- One edit, three errors
- Footage and mixed modes
- What the checks do not see

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. Every printed line below was produced on 2026-10-29 by running the command on a scratch copy of the contract example `harbour-morning` (or of `kitchen-recap`) with one defect added; paths are shortened and hashes are cut to 12 characters. The summary line that counts the checks is left out of the samples: its numbers change whenever a check joins a group, so only what the output shows is quoted (no findings, a rule skipped, an exit status).

## The stage and the part it writes

`dramakit check --help` lists the seven stages in order: `brief`, `story`, `bible`, `script`, `shots`, `audio`, `package`. A stage owns parts of the package file, and `drama-package` owns `tail.provenance`, plus `series_delta` and `tail.canon`, which only an episode of a series writes and no stage insists on. `--stage package` insists on every other part of every stage, so a package without `tail.provenance` stops before any rule runs:

```text
dramakit: <package>: tail.provenance is missing: the stage package (skill drama-package) writes it with `dramakit package seal`
```

Exit 2 is "could not run", not a finding. An empty `provenance` (`{}`) stops the same way. The cure is the seal below, never an object typed into the file. `tail.findings` has one writer, the review commands of `drama-review`, and the seal leaves it as it is.

`--stage audio` is the check of the stage before this one. It needs no provenance, runs everything the earlier skills own and names PKG-001 to PKG-006 as left for later stages (`--json` lists them under `later`). It is the entry test of this skill. A part that an earlier skill has not written stops it the same way, with exit 2 and the name of the skill to go back to, and the seal stops there too:

```text
dramakit: <package>: audio_cues is missing: the stage audio (skill drama-audio) writes it
```

## The seal

`dramakit package seal <package>` writes `tail.provenance` from what is on disk, in the members the contract defines for it, and changes nothing else in the package; the layout of the file is kept.

| Member          | What the seal puts in it                                                                                                                                                                              |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `input_hashes`  | the sha256 of the script file under `script`, and of every local file the package names under its name as the package spells it: footage clips, transcript files, asset files, cue files and the song |
| `profile_revs`  | the profile the brief names for each role, as `name@revision`                                                                                                                                         |
| `tool_versions` | the version of `dramakit`                                                                                                                                                                             |
| `doctrine_hash` | the sha256 of the data the checks read                                                                                                                                                                |

```text
$ dramakit package seal <package>
harbour-morning: sealed tail.provenance (1 input hash, 5 profile revisions, doctrine <sha12>...)
$ dramakit package seal <package>
harbour-morning: the provenance already holds this seal (1 input hash, 5 profile revisions, doctrine <sha12>...)
```

Both runs exit 0, and the second writes nothing (`--json` reports `outcome` as `sealed` or `unchanged`). Two refusals, each with nothing written: exit 2 when an earlier stage is unwritten (`narration is missing: the stage audio (skill drama-audio) writes it`), and exit 1 when a file the package names cannot be hashed:

```text
harbour-morning: cannot seal, 1 file cannot be hashed:
  brief.song.file: song.wav was not found at 'HarbourMorning/drama/song.wav'
nothing is written
```

- It runs after the last edit of every part, and again after a repair that changes a file the package names or a profile the brief names. On an unchanged package it writes nothing.
- No value of `tail.provenance` is typed, copied from chat or taken from an older package.
- A seal does not repair a stale `script.sha256` or `script.words`. Those belong to the script section; a text that changed after its fill goes back to `drama-script`.
- The checks read the script hash twice, the profile revisions against the brief and, with `--files`, every other hash of `input_hashes` against its file. `doctrine_hash` and `tool_versions` are read by no check (searched in the source of `dramakit`, 2026-10-29): they record what made the seal and prove nothing, and when the plugin's data change, a seal made before the change differs from one made after it with no check saying so.

The proof of a seal is the package group of the check:

```text
$ dramakit check <package> --stage package --group package
no findings
```

The summary line follows, and then one `skipped` line for each rule with nothing to measure: on the contract example CHR-023, PKG-011, PKG-013 to PKG-015, PKG-017, PKG-018, SCR-035, SCR-036, SHT-038, SHT-040 and SHT-041 (no look, no reviewer finding, no song, no cue file, no supplied script, no payoff beat, no lip-sync shot, no shot that names a look; 2026-10-29). No findings and no `skipped PKG-005` line is a sealed package. A provenance made by hand with no profile revision still exits 0 and prints `skipped PKG-005 package.profile_revisions: the provenance records no profile revisions to compare with the brief`. That line means the package is not sealed in full: running the seal replaces the provenance, and the gate message quotes the line until it is gone.

## The six checks

Group `package` holds every check whose name begins `package.`, which is more than the six rules of this skill: CHR-012 to CHR-016, CHR-021 to CHR-023 and CHR-025 (`drama-bible`: ids, the asset graph, asset sources, voices, what each picture shows, the image profile, every record and look shown by a shot, a plate for each look of a character who has one, a size for each prop beside a character or another prop), SHT-029 to SHT-032, SHT-038, SHT-040 to SHT-042 and TIM-013 (`drama-shots`: ids and order, references, beat coverage, speech references, a picture beside a lip-sync voice, the looks a shot names, the looks kept across a continuation, the line a lip-sync shot names, the sum of the shots), PKG-011 (`drama-review`: a reviewer's finding quotes the field and the condition it checked), PKG-012 to PKG-015 (`drama-brief`: song sections, length, file and family), PKG-016, PKG-018, SCR-036 and SCR-038 (`drama-story`: the song sections asked for from the story on, the quotes of reviewer findings before the script exists, payoff beats, beat ids), PKG-017 (`drama-audio`: cue files) and SCR-035 (`drama-script`: a supplied script kept as it came). PKG-012 and PKG-016 apply to a music video only and print no `skipped` line for another family. A finding of one of those goes to its owner; `dramakit rules show <rule>` names it. All of PKG-001 to PKG-006 are structural invariants with override `never`: nothing waives them, and the only exit is a repaired package.

CHR-022, CHR-023, CHR-025, SHT-038 and SHT-041 are craft defaults: a warning at most, waived with a reason, and an open item of the gate while one stands (`references/gate-and-run.md`). CHR-022 asks that every location, every prop, every character with an identity anchor and every look of a character appears in a shot, a look by being named in the `looks` of one; a character that is only heard, such as a narrator, has no anchor and is not asked, though a look is asked whoever wears it. Its fix is to show the record in a shot or take it out of the bible. CHR-025 asks that a prop shown beside a character or another prop has a `size_cm` with its `size_axis`, and a character shown beside a sized prop a `height_cm`, so that the prompt can say how big the one is next to the other; its fix is a number in the bible. CHR-023 asks that a look of a character who has a plate gets a plate of its own, made from a plate of that character so that the face carries over; a supplied photo of the look needs no parent, and a character with no plate is not asked. SHT-041 asks that a shot which continues another keeps its looks, the anchor outfit counting as a look, because a continuous shot starts where the earlier one ends; the fix is the same look in both shots, or a cut. SHT-038 asks that a lip-sync shot sends a picture or a clip beside its voice: a plate that shows a subject of the shot or a look it names, or a generated clip to continue. It is a warning and not a stop, because the guide of the generator asks for a picture beside a voice and its later pages do not (`dramakit data show profile seedance-2.5/audio_needs_reference`), so the export sends the voice alone when nothing else goes. The fix is to list the speaker in the characters of the shot and give the speaker an asset, or to continue the shot from a generated one; with a reason it may be waived when the voice renders well alone.

SHT-040 is a structural invariant with override `never`, and its finding is an error: a shot names only looks of the characters it places, and at most one look for each. Nothing waives it and the check exits 1 while it stands. The printed fixes are to place the wearer in the shot or take the look out of it and, for a change of clothes, to cut to a second shot that names the other look; the shot goes back to `drama-shots`.

| Rule    | Check                       | Reads                                                                                                                                                                                       | Fails when                                                                                 |
| ------- | --------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| PKG-001 | `package.schema`            | the whole file against `<plugin>/data/contracts/production-package.schema.json`                                                                                                             | a member the contract does not define, a value out of range                                |
| PKG-002 | `package.references`        | the shot, scene or narration line that a narration line, a cue, an overlay or a `speech_ref` names, and the ids defined in the lists of clips, narration, cues and overlays                 | an id that no record of the package has; one id defined twice in a list                    |
| PKG-003 | `package.totals`            | `script.words` against the words of the script file                                                                                                                                         | the recorded count differs from the file                                                   |
| PKG-004 | `package.hash_chain`        | `script.sha256` and `tail.provenance.input_hashes.script` against the sha256 of the bytes of the script file; with `--files`, every other entry of `input_hashes` against the file it names | a recorded hash differs from its file                                                      |
| PKG-005 | `package.profile_revisions` | each key of `tail.provenance.profile_revs` against the profile the brief names                                                                                                              | a recorded revision differs from the brief; skipped when none is recorded                  |
| PKG-006 | `package.exports`           | builds both exports in memory, and for an ad each version at each aspect, and validates them against the contract of their consumer                                                         | either export cannot be made; each problem is reported at the package field that causes it |

The other references and ids of the package are held by the stage that writes them: CHR-012 to CHR-014, SHT-029 to SHT-031, SCR-036 and SCR-038. The sum of the planned lengths against the runtime is TIM-013, not PKG-003.

Printed lines, one per rule, each from a package with exactly that defect:

```text
shots[0].extra_note  error  PKG-001  Breaks the contract: member is not one the contract defines
narration[0].shot_id  error  PKG-002  Narration line 'narration_s01' is spoken over the shot 's99', which the package does not have.
script.words  error  PKG-003  The package records 81 words for the script, but harbour-morning.fountain has 82.
script.sha256  error  PKG-004  The script section records the hash 051e3593fe84..., but harbour-morning.fountain hashes to e2e9685f4c83...
tail.provenance.profile_revs.generator_profile  error  PKG-005  The provenance records the generator profile seedance-2.5@2, but the brief names seedance-2.5@1.
brief.music_profile  error  PKG-006  The generation plan cannot be made from the package: the brief names no music profile, so the plan cannot compose 1 music cue.
```

Notes that the printed lines do not carry:

- A package the reader cannot load at all never reaches PKG-001. A missing required member or a `planned_s` that is not a number exits 2 with the path and the reason, for example `dramakit: <package>: brief.family is missing` or `dramakit: <package>: shots[0].planned_s must be a number, got text`. Part seconds are read: a window of a take may last any length, and SHT-001 holds only the seconds asked of the generator to whole numbers. The fix is in the package, by the owner of that member.
- PKG-004 reads the script hash twice, in the script section and in the provenance. Under `--files` it reads every other entry of `input_hashes` as well (clips, transcripts, asset files, cue files, the song), the key being the file name as the package spells it; a key that names no file is left alone.
- PKG-005 compares the provenance with the brief, not with the profile files shipped in `<plugin>/data`. A brief that names a revision the plugin does not ship fails as PKG-006, once for each export (`the generator profile seedance-2.5 is at revision 1, not 2, so the plan cannot generate 4 shots` for the plan and `the generator profile seedance-2.5 is at revision 1, not 2, so the rate of 4 generated shots is not known` for the manifest), and PKG-005 fails as well, because the provenance still records the revision that was sealed (`The provenance records the generator profile seedance-2.5@1, but the brief names seedance-2.5@2.`).
- PKG-006 is silent when a footage package has nothing to generate: the plan would be empty and `package export` refuses it with exit 1 (`references/exports.md`, 'Refusals'). A quiet PKG-006 does not promise that both files can be written. A cue file or the song file that is not on disk stops the manifest export, and `dramakit package seal` as well.

## Reading the output

```text
shots  warning  SHT-011  All 4 shots are planned at the same length.
    checked: shots[].planned_s is 4, 4, 4, 4, so no length was chosen for its beat
    fix (creative): Give the shot with the most to show a longer window and the one with the least a shorter one.
    waived on 2026-10-24 by the agent: A 16 second piece at the 4 second floor holds four shots, and no beat needs more than one.
3 findings: 0 errors, 2 warnings, 1 info (1 waived)
checks: ...; --json lists them
skipped PKG-013 package.song_runtime: the brief records no song
```

A line holds the path, the severity, the rule and the message; the `checked:` line, the `fix` line (mechanical or creative) and the `waived on` line follow when they apply. The `checked:` line is the quote: the gate message and any note to an owner skill repeat the field and the condition from it, never a paraphrase. Exit 0: no error stands. Exit 1: an error stands (a warning too with `--strict`). Exit 2: the command could not run; the message names the file, the member and, for a missing part, the skill that writes it. A `skipped` line is not a pass: it names a check that had nothing to read, and the gate message lists every one.

One cause can print several lines. A brief that names a profile revision the plugin does not ship printed two PKG-006 lines (one for each export) and a PKG-005 line (2026-10-29). Fix the first cause, run the check again, and only then read the rest.

## Who repairs what

This skill repairs no part. A finding goes to the skill that writes the part at its `path`; the message names the rule, the path, the `checked:` line and the printed fix.

| Path begins with                                                       | Repaired by                                    |
| ---------------------------------------------------------------------- | ---------------------------------------------- |
| `brief`, `footage`                                                     | `drama-brief`                                  |
| `script.beats`                                                         | `drama-story`                                  |
| `characters`, `locations`, `props`, `assets`                           | `drama-bible`                                  |
| `script.sha256`, `script.words`, any other `script` key, a script line | `drama-script`                                 |
| `scenes`, `shots`                                                      | `drama-shots`                                  |
| `narration`, `audio_cues`, `overlays`                                  | `drama-audio`                                  |
| `tail.provenance`                                                      | this skill: seal again, then check again       |
| `tail.findings`, a PKG-011 or PKG-018 line                             | `drama-review`                                 |
| `$` (the whole document)                                               | the skill the message names, else ask the user |

A repair that touches a part whose gate an earlier skill held (the script at 60 s and above, for example) reopens that gate: the owner asks it again before this skill goes on. After every repair: seal, check, and the review round only if the repair touched what it had judged.

## One edit, three errors

The hash chain exists because of this. One word added to a script line after the fill, nothing else changed:

```text
script.words  error  PKG-003  The package records 81 words for the script, but harbour-morning.fountain has 82.
    fix (mechanical): Record 82 as the word count of the script.
script.sha256  error  PKG-004  The script section records the hash 051e3593fe84..., but harbour-morning.fountain hashes to e2e9685f4c83...
    fix (creative): Check that the beats and the shots still fit the script as it is now, then record e2e9685f4c83... as its hash.
tail.provenance.input_hashes.script  error  PKG-004  The provenance lists the hash 051e3593fe84... as its script input, but harbour-morning.fountain hashes to e2e9685f4c83...
    fix (creative): Check that the beats and the shots still fit the script as it is now, then record e2e9685f4c83... as its hash.
3 findings: 3 errors, 0 warnings, 0 info
```

The word-count fix is mechanical and the hash fix is creative, on purpose: a new hash states that the beats, shots, narration and cues were read against the new text. The route is `drama-script` (its `dramakit script fill <package>` refills `script.sha256` and `script.words` and prints whether the beats are still found in the text), then a read of what the edit touched, then the seal. The model never records the new hash to silence the line. The fill clears the first two lines and leaves the third until the seal:

```text
$ dramakit script fill <package>
harbour-morning: filled script.sha256 and script.words (sha256 e2e9685f4c83..., 82 words)
anchors: all 2 beats are found in harbour-morning.fountain, in order
$ dramakit check <package> --stage package --group package
tail.provenance.input_hashes.script  error  PKG-004  The provenance lists the hash 051e3593fe84... as its script input, but harbour-morning.fountain hashes to e2e9685f4c83...
$ dramakit package seal <package>
harbour-morning: sealed tail.provenance (1 input hash, 5 profile revisions, doctrine <sha12>...)
$ dramakit check <package> --stage package --group package
no findings
```

## Footage and mixed modes

A package that names files on disk (footage clips, transcripts, asset files, cue files, a song) is checked with `--files`. Without it the footer reads `skipped PKG-008 footage.inventory_probed: the clip files on disk were not looked at in this run` and `skipped CHR-014 package.asset_sources: the asset files on disk were not looked at in this run`. With the flag and the files missing, the lines read:

```text
assets[0].file  error  CHR-014  The file 'after-photo.jpg' of the asset 'after-photo' was not found at 'KitchenRecap/drama/after-photo.jpg'.
footage[0].file  error  PKG-008  The file 'A001_C003.mov' of the clip 'A001_C003' was not found at 'KitchenRecap/drama/A001_C003.mov'.
```

The contract example `kitchen-recap` ships with the script hash only in its provenance, so its package group prints `skipped PKG-005 ...` until it is sealed. The seal hashes the clips, the transcript and the asset file too. With any of them missing it lists each one with the member that names it, exits 1 and writes nothing:

```text
kitchen-recap: cannot seal, 4 files cannot be hashed:
  assets[0].file: after-photo.jpg was not found at 'KitchenRecap/drama/after-photo.jpg'
  footage[0].file: A001_C003.mov was not found at 'KitchenRecap/drama/A001_C003.mov'
  footage[0].transcript_ref: A001_C003.srt was not found at 'KitchenRecap/drama/A001_C003.srt'
  footage[1].file: A001_C007.mov was not found at 'KitchenRecap/drama/A001_C007.mov'
nothing is written
```

With the four files in place (placeholder files of a few bytes in the scratch copy) the seal wrote the script and the four file hashes, and the structure template and the voice profile as the profile revisions, with no generator or image profile. The package group then printed `no findings`, with and without `--files`.

- A footage package has no plates, no generator profile and no image profile: PKG-006 asks only what its two exports need (`references/exports.md`, 'Footage mode').
- `drama-bible` is skipped in a footage package unless a narrator with a chosen voice or a still of the user was declared (`<plugin>/skills/drama-bible/references/footage-and-mixed.md`), so `characters`, `locations`, `props` and `assets` may be absent, and an absent list is no defect. A finding on one that exists goes to `drama-bible`.

## What the checks do not see

- Prices. Nothing in `dramakit` prices a request; `falkit estimate --plan` does (`references/handoff.md`).
- The consumers' own rules. `falkit plan check` lists every problem of a plan with its place, and `dvr-manifest check` holds a manifest to its schema and to the rules a schema cannot state (`--files` adds the files it lists). Their `ok` is a second opinion that PKG-006 cannot give, and neither is a promise that the take will be good.
- What a hash proves. The seal and PKG-004 show that a file is the one that was sealed, not that it is good; and `doctrine_hash` and `tool_versions` are compared with nothing.
- Whether a repaired part still tells the story. The review round of `drama-review` reads that, and the user at the gate.
