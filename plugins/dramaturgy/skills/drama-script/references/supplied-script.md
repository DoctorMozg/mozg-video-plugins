# Supplied script

<!-- toc:start -->

## Contents

- What the mode is
- Steps
- Findings and who fixes them
- An example

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## What the mode is

`brief.source_script` is `{file, sha256}`: the user brought a script, `drama-brief` kept a copy beside the package and recorded the hash of its bytes. Generated, mixed and footage briefs can all carry one. The words are the user's. This skill writes, rewords, cuts and adds nothing: it sets the words in Fountain form, finds the anchors of the beats in them and keeps the file equal to them. SCR-035 holds the file to the words, an error that nothing waives (`dramakit rules show SCR-035`).

The script is the user's own material, and keeping it word for word is not the copying that the hard rules forbid. A script that the user says is another author's work is not set: the hard rule on copied text applies, and the user is asked for their own.

Skipped: the draft, the choice of channels and any cutting to the speech band. The targets table is still shown, but it measures the user's words and decides nothing.

## Steps

1. Read the file that `brief.source_script.file` names, relative to the folder of the package, and `story.md`, which gives the first words of the passage of each beat.
1. Write `script.fountain` with every word of that file, in its order. Only the form changes: blank lines between elements, a scene heading, a cue in capitals above its lines, a parenthetical. A title page, scene numbers, notes, boneyards, sections and synopses carry no word of the script, so they are left out and stay in the user's file (SCR-002 refuses scene numbers, notes and boneyards in generated and mixed briefs). A scene opener (`INT.`, `EXT.`) set before a plain heading of the user's and a cue extension (`(V.O.)`, `(O.S.)`) on a cue line are form and not words; an opener that the user wrote is a word and stays as written. Nothing else is added.
1. Run `dramakit fountain lint <film>/drama/script.fountain --mode <mode>` once. A finding of SCR-001 or SCR-002 is a fault of the form and is fixed. A finding on the user's words, such as SCR-004 on a camera word, is named and not fixed.
1. Fill the `script` object as in step 5 of `SKILL.md`, with `dramakit script fill <package>` after the anchors are set. Each anchor is copied from `script.fountain` and not from `story.md`, because the setting in Fountain form can change the markup around the words. `script.sha256` is the hash of `script.fountain`; it equals `brief.source_script.sha256` only when the file went in byte for byte, and SCR-035 compares words, not bytes.
1. Run `dramakit check <package> --stage script --strict`. The reviewer rules are judged as usual, with `Frozen lines: all, the script is the user's own` in the brief to the judge (`references/judgement.md`). A constraint that the user's words miss or break (SCR-037) stays an open item, since nothing is added or cut.
1. Name every finding on the words in the gate message as an open item.

A 5 min piece is set whole as well: the checks run once on the whole file, and the gate of each act shows the passage of that act, the findings inside it and the open items (`references/modes-and-families.md`, 'Gate by runtime').

A new version of the script from the user goes to `drama-brief`, which records the new file and hash. `drama-story` cuts the beats again where the words moved, and this skill sets the new words and the anchors.

## Findings and who fixes them

The first line of each SCR-035 finding, run from the folder of the package on a copy of `harbour-morning` with a script of the user:

```text
brief.source_script.file  error  SCR-035  The supplied script 'missing_script.fountain' cannot be read: supplied script file not found: missing_script.fountain
brief.source_script.sha256  error  SCR-035  The brief records the hash 000000000000... for the supplied script, but 'source_script.fountain' hashes to 66c618584a25...
harbour-morning.fountain:12  error  SCR-035  The script departs from the supplied script at word 57: it has 'red' where the supplied script has 'blue'.
harbour-morning.fountain:12  error  SCR-035  The script ends after word 64, and the supplied script goes on with 'The boat drifts'.
harbour-morning.fountain:16  error  SCR-035  The script goes on with 'The pier is' after the supplied script ends at word 78.
```

- The file is missing, its path is not below the folder of the package (an absolute path or one with `..`), or the file is not UTF-8 text (a PDF prints `is not UTF-8 text`). The user's file goes to that path as text, which for a PDF or a word-processor file needs a text export first, or `drama-brief` corrects the path.
- The hash is stale. The file changed after the brief recorded it. The user confirms the new words, `drama-brief` records the new hash, and the beats are checked against the new words.
- A word differs, the script stops early, or it goes on. The `checked:` line names the place in both files. The user's words are put back, or the extra words are taken out. A changed word inside an anchor fails SCR-005 as well. Its fix says to copy the words into the anchor, which with a supplied script would only hide the change, so the word goes back and both findings clear.

Words are compared in order. Capital letters, punctuation, the title page, notes, boneyards, sections and synopses do not count: `mist lies on FLAT water - fishing boats ...` for `Mist lies on flat water. Fishing boats ...` raises no finding. A scene opener added to a plain heading line and a cue extension on a cue line are form on either side, while an opener that the user wrote is a word: `INT` in the file of the user against `EXT` in the set file is found at word 1, and so is an opener dropped from a heading. The word number of SCR-035 counts letters and digits only, so it differs from `script.words`.

A finding on the user's words is not fixed by cutting or rewording, because that departs from them. The user decides: to keep it with a reason, which is a waiver through `dramakit review decide` for a rule whose override allows one (`references/judgement.md`, 'Waivers and open items'), to send a new script file to `drama-brief`, or, when the length is the finding (TIM-009), to change the runtime there. `--strict` exits 0 once each such warning is waived.

## An example

The contract example `harbour-morning` with a script of the user. The file has a title page, a section, a synopsis, scene numbers, a note and a boneyard:

```text
$ head -12 HarbourMorning/drama/source_script.fountain
Title: Harbour Morning
Author: A. User

# Act one

= Mist and a fisherman.

EXT. HARBOUR PIER - DAWN #1#

Mist lies on flat water. [[check the light]] Fishing boats rock at their moorings and nothing else moves.

/* a boneyard the user left in */
```

The beats begin at 'Mist lies on flat water' (`b1`) and 'He steps into a small blue boat' (`b2`). The file set in Fountain form keeps every word and leaves the markup out:

```text
$ head -6 HarbourMorning/drama/harbour-morning.fountain
EXT. HARBOUR PIER - DAWN

Mist lies on flat water. Fishing boats rock at their moorings and nothing else moves.

NARRATOR (V.O.)
The harbour wakes before the town does.
```

The lint prints `no findings`. The check, run from the folder of the package; the `checks:` line and the `skipped` lines that follow the summary are left out here:

```text
$ dramakit check package.json --stage script --strict
script.words  warning  TIM-009  The script has 81 words in 16 s, 304 a minute; screenplays hold 161 to 262.1 a minute, which is 43 to 69 words at this runtime
    checked: the script body holds 81 words, the file 81 (script.words); brief.runtime_s 16 at 161 to 262.1 words a minute (script.produced_shorts and script.fixtures_300s) allows 43 to 69
    fix (creative): Cut 12 words to reach 69 or fewer, or lengthen the piece to 19 s or more.
script.beats  info  SND-007  No beat is carried by sound, and the text mode is visual_first.
    checked: script.beats[].carried_by is visual, visual, and none is sound while brief.text_mode is visual_first
    fix (creative): Let sound carry one beat: an event the ear and the eye catch together, a silent event answered by a sound off screen, or a sound that decides what follows.
2 findings: 0 errors, 1 warning, 1 info
[exit 1]
```

SCR-035 is silent. TIM-009 is a finding on the length of the user's words, and cutting, the first half of its fix, is not open: the user keeps the length with a reason (a waiver through `dramakit review decide`), sends a shorter script, or lengthens the piece to 19 s in `drama-brief`, which sends the beats back to `drama-story`. SND-007 asks for a beat carried by sound, which with a supplied script is a change of the beats, or the user waives it.

Then `blue` becomes `red` in line 12 of the file set in Fountain form. Two errors appear, and only the second one names the cause:

```text
script.beats[1].anchor  error  SCR-005  The anchor of beat b2, 'He steps into a small blue boat', is not in the script
    checked: script.beats[1].anchor is 'He steps into a small blue boat', which is not found in harbour-morning.fountain
    fix (creative): Copy the words where b2 begins from the script into its anchor.
harbour-morning.fountain:12  error  SCR-035  The script departs from the supplied script at word 57: it has 'red' where the supplied script has 'blue'.
    checked: harbour-morning.fountain:12 reads 'into a small red boat and' where source_script.fountain:21 reads 'into a small blue boat and'
    fix (creative): Restore the words of the supplied script at this place; if the user changed their script, record the new file and its hash in brief.source_script first.
```

The fix of SCR-005 would clear its own finding and leave the changed word in place, so the second finding is read first. The word of the user wins over the setting: `blue` goes back, and the check is run again.
