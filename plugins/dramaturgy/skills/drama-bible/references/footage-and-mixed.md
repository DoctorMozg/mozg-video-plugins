# Footage and mixed modes

<!-- toc:start -->

## Contents

- Which modes run this skill
- Footage: nothing to invent
- Footage: the two things that can still be declared
- The cue trap
- Mixed mode
- The gate in these modes

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## Which modes run this skill

`brief.mode` decides. The parts of this skill (`characters`, `locations`, `props`, `assets`) are needed in `generated` and `mixed` packages and not in `footage` ones, so a footage package may have none of them at all.

| `brief.mode` | This skill                                                           |
| ------------ | -------------------------------------------------------------------- |
| `generated`  | Runs in full.                                                        |
| `mixed`      | Runs for the generated parts and for any asset the user supplies.    |
| `footage`    | Skipped when nothing is invented; runs only for the two cases below. |

## Footage: nothing to invent

The footage shows the people, and the script cues them by the role the footage shows. A package without declared characters has free cues: the contract example `kitchen-recap` cues `NARRATOR (V.O.)`, declares no character, and `dramakit check <package> --group vocab` printed `no findings` (2026-10-29). `--stage bible` on it printed `no findings` and exit 0, both with its one asset and with all four lists removed; the skipped lines say that there was nothing to read (`references/checks-by-hand.md`, 'Reading `no findings`').

The skip is one line in chat, `drama-bible: skipped, footage mode, nothing is invented`, and nothing else: no run folder, no change to the package. The gate stays with `drama-story`, which asks G2 for the story and the beats in this case.

## Footage: the two things that can still be declared

1. **A narrator with a chosen voice.** Narration lines with no speaker use the default voice of the voice profile (`dramakit data show profile eleven_v3/default_voice`). A user who wants a particular voice gets one character, `narrator`, with `role` 'voice-over, never on screen' and a `voice` with the profile of the brief, a `voice_id` and a description. It has no anchors, no hook and no plate (`references/cast-and-names.md`, 'Voice').
1. **A still picture or a graphic the user supplies.** `drama-brief` names it in `constraints` ('Use only the two clips and the after photo'), and a later stage places it. It is declared here as an asset, as in the contract example:

```json
{"id": "after-photo", "kind": "photo", "source": "user", "file": "after-photo.jpg",
 "brief": "The finished kitchen in daylight, supplied by the user."}
```

The asset has no `subject_id` when it shows no character, place or prop of the package. The file is named relative to the package: beside it in the contract example, `../Refs/after-photo.jpg` for a picture kept in `Refs/` of the film. `--files` makes the check look for it: on the contract example without the picture `dramakit check <package> --stage bible --strict --files` printed `The file 'after-photo.jpg' of the asset 'after-photo' was not found at 'KitchenRecap/drama/after-photo.jpg'.` (CHR-014) and exit 1. The same form also looks for the clip files of the inventory and prints a PKG-008 error for each one that is missing; with the picture and the clip files in place it printed `no findings` and exit 0 (2026-10-29, re-run 2026-10-29). Nothing is generated, so no plate, no `image_profile` and no `style_line` are involved.

Both cases are additions to a story that `drama-story` has already shown at G2. This skill therefore shows the records in chat and asks G2 again for them, with the sentence 'the beats are as approved on <date>'. The state line is `G2: approved <date> (records added to the story approved on <date>)`.

## The cue trap

The first declared character makes every cue count. On a copy of `kitchen-recap` whose script also cues `FOREMAN`, with only `narrator` declared, `dramakit check <package> --group vocab` printed `error CHR-001 The script gives lines to 'FOREMAN', who is not in the character list` and exit 1; with `foreman` declared as well, and with no character declared at all, `no findings` and exit 0 (2026-10-29). CHR-001 is skipped at the bible stage and runs once shots exist, so the trap shows in that group run and not in `--stage bible`. CHR-001 is structural and never overridable. So a footage package declares either no one or every speaker the script cues.

A speaker taken from the footage is declared with `id`, `name` and `role` only. No anchors, no hook, no voice and no asset: the picture and the sound come from the clip. If the footage does not say who speaks, the user is asked and a name is never guessed.

## Mixed mode

Clips plus generated inserts, titles or bridges. The bible covers the invented characters, the places of the generated shots and the props among them, exactly as in generated mode, and the rules of `references/cast-and-names.md` and `references/assets-and-plates.md` hold. `brief.image_profile` and `brief.style_line` are set by `drama-brief` for such a piece; if either is missing while a `generate` asset exists, the run goes back to `drama-brief`.

Three things differ.

- The cue trap above applies: invent one character and the speakers of the footage are declared as well, by role, with no anchors and no asset.
- A generated character who resembles a person in the clips is a likeness case, not a design choice (`references/likeness-and-cast-design.md`). Nothing is built to look like anyone.
- The style line has to sit with clips the generated shots will be cut beside. That is a judged matter under CHR-010 (`references/judgement.md`), and the clips themselves are the reference: the judge is told which kind of clips the piece holds.

## The gate in these modes

`dramakit gates <package>` reads the package and names the skill that asks G2, so the line is the answer (2026-10-29):

| Case                                      | The line that holds G2                                                 | Who asks                                                                                                 |
| ----------------------------------------- | ---------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| `mixed`                                   | `G1+G2  asked by drama-bible; drama-brief and drama-story ask nothing` | This skill, as in generated mode (`references/gate-and-files.md`): G2, merged with G1 up to 60 s.        |
| `footage`, nothing declared               | `G1+G2  asked by drama-story; drama-brief asks nothing`                | `drama-story`; the command adds `not run in this project: drama-bible`, and this skill is skipped.       |
| `footage`, a narrator or a still declared | `G1+G2  asked by drama-bible; drama-brief and drama-story ask nothing` | This skill, G2 for the records only, since the story was approved before. The line is read, not assumed. |
