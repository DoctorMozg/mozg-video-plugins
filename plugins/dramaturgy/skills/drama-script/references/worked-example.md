# Worked example: night-bakery

<!-- toc:start -->

## Contents

- The brief and the beats
- Targets
- First draft and the check
- The final script
- The script object
- Commands and outputs
- The judgement pass
- The gate

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

The example is the plugin's own: a 30 s vertical short with an invented baker and an invented caller, written in a scratch folder on 2026-10-25. The commands were run again on 2026-10-29 on a scratch package at the script stage, and the first draft, whose file was not kept, was rebuilt from the cuts listed below; the final script, its hash and its word count are those of the first run. Every command output below was printed by the command shown above it.

## The brief and the beats

Brief fields read: mode `generated`, family `narrative`, `runtime_s` 30, 9:16, tone "dry, tender", text mode `balanced`, template `one-act@1`, `seedance-2.5@1`, `eleven_v3@1`. The idea: a night baker answers his sister's voice message with their father's peel. The outcome: the quiet relief of a door opening again. Claim: "No real bakery or brand is named." Constraints: one location and one night, and no face closer than a medium shot. The bible declares the baker (protagonist, silhouette "flour-white apron against the dark") and Nell (a voice on the phone, never on screen).

| Beat | Seconds | Function | Carried by | State change                                                                         |
| ---- | ------- | -------- | ---------- | ------------------------------------------------------------------------------------ |
| b1   | 0-10    | hook     | dialogue   | a silent night bakery gets a voice that asks the question the baker cannot answer    |
| b2   | 10-20   | turn     | sound      | the oven timer rings and the baker, who has stood still, takes the peel off the wall |
| b3   | 20-30   | ending   | visual     | the peel goes back on its hook white with flour and the baker answers                |

The beats also hold the place they happen in (`location_id` `bakery`, declared by `drama-bible` under the same id), the plant of b1 (`plants`: "Dad's peel on the wall, grey with dust") and the payoff of b3 (`pays_off`: `["b1"]`). The script carries them out: the peel is described and named aloud in b1, and hangs back white with flour in b3.

## Targets

Written in chat before the first line. Each figure is read from the row named, and the arithmetic is for 30 s.

| Budget                       | Row read                                                                               | For this piece                                                                                   |
| ---------------------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| Spoken words, voice-over too | `speech_band`, narrative, balanced: 60 to 75 a minute                                  | 30 to 37.5 words                                                                                 |
| Speaking characters          | `speaker_limits`: up to 120 s, 2                                                       | 2: the baker and Nell                                                                            |
| Script words, all of them    | `script.produced_shorts` and `script.fixtures_300s`: widest band 161 to 262.1 a minute | 81 to 131 words (the figure TIM-009 prints for 30 s)                                             |
| One lip-sync clip            | `lipsync.words_per_15s`: 16 to 20, `clip_window` from 4 s                              | a 4 s clip carries 4 to 5 words                                                                  |
| A voiced line                | `tempo.eleven_v3`: 2.584 words a second                                                | 21 words take 8.13 s, 7 words take 2.71 s                                                        |
| Beats on dialogue alone      | `dialogue_only_share`, balanced: 0.67                                                  | at most 2 of 3 beats (SCR-027)                                                                   |
| Hook deadline                | `hook_deadline`, narrative: share 0.1                                                  | 3 s; b1 starts at 0 s (SCR-011, read by `drama-story`)                                           |
| Exposition stage             | `one-act@1`, `exposition`: catalyst, share 0 to 0.25                                   | by 7.5 s; no beat is a `catalyst`, so SCR-014 measures nothing and b1 is named as the exposition |

Channels chosen: Nell is voice-over (`NELL (V.O.)`), because she is never in frame and her first message is far longer than a clip carries. The one on-screen line is the baker's, three words, at the end. The timer carries b2 (SND-007). Spoken words planned: 21 + 7 + 3 = 31, which is 62 a minute, inside the band. The spread is lopsided on purpose: b1 holds 21 of the 31 words because the hook is the voice, and DLG-007 wants the hero, the want and the obstacle spoken by the middle. The band is the check; the spread is a guide.

## First draft and the check

The first draft kept every image and ran 162 words. The lint was clean, since it reads form and not length:

```text
$ dramakit fountain lint script_draft1.fountain --mode generated
no findings
[exit 0]
```

The check was not. With the draft as `script.fountain` and the fields filled, it printed (the line that counts the rules and the `skipped` lines, which are those of the final run below, are left out):

```text
$ dramakit check package.json --stage script --strict
script.words  warning  TIM-009  The script has 162 words in 30 s, 324 a minute; screenplays hold 161 to 262.1 a minute, which is 81 to 131 words at this runtime
    checked: the script body holds 162 words, the file 162 (script.words); brief.runtime_s 30 at 161 to 262.1 words a minute (script.produced_shorts and script.fixtures_300s) allows 81 to 131
    fix (creative): Cut 31 words to reach 131 or fewer, or lengthen the piece to 38 s or more.
1 finding: 0 errors, 1 warning, 0 info
[exit 1]
```

Without `--strict` the same run exits 0 on this very warning, which is why `SKILL.md` names the flag: a warning must not pass as a success. The spoken words were already in the band, so the cut came out of the action lines and no dialogue was touched:

```text
Before: He opens the oven door and slides the peel in. The loaves come out gold and steaming onto the bench.
After:  He slides it into the oven. Gold loaves come out steaming.

Before: His hand stays flat on the bench. He does not look at the phone. He looks at the peel.
After:  He looks at the peel, not the phone.

Before: He crosses the room and lifts the peel off its hook.
After:  He lifts the peel off its hook.
```

The other three cuts drop words of place and finish that the picture did not need: "on the bench", "wooden", "old", "behind him", "to the handle". The result is 128 words.

## The final script

```text
INT. BAKERY - NIGHT

One lamp lights a cloud of flour. A baker in a flour-white apron stands over his phone, thumb above the screen. A long peel hangs on the wall behind him, grey with dust.

He presses play.

NELL (V.O.)
It's your sister. Is Dad's peel still on that wall? You want me back, and you can't ask. So I'm asking.

He looks at the peel, not the phone.

The oven timer rings.

NELL (V.O.)
I'm coming at six. Keep one warm.

He lifts the peel off its hook. Dust falls from it like ash.

He slides it into the oven. Gold loaves come out steaming.

He hangs the peel back on its hook, white with flour, and picks up the phone.

BAKER
Door's open, Nell.
```

What the text does, beat by beat. The peel is the motif: named aloud in the first beat ("Dad's peel"), carried to the oven in the middle, hung back white with flour at the end, where it means something else. The ring is the closing line, which answers the first message. The turn of b2 is a sound: the timer rings and the man who stood still moves. No feeling is named; the tells are the look at the peel and the dust that falls like ash. No camera word, no id and no timing stands in the text.

## The script object

Filled after the last edit, never before: the writer sets `format`, `file` and the anchors, and `dramakit script fill` writes `sha256` and `words`. The beat rows keep the fields that `drama-story` wrote (`start_s`, `plants`, `pays_off` and the rest, left out below); only `anchor` is new.

```json
{
  "format": "fountain",
  "file": "script.fountain",
  "sha256": "fab3c0b6e7eafd02173a480255caf247cae40eba5ed30e5cfe6bedd151ac6716",
  "words": 128,
  "beats": [
    { "id": "b1", "anchor": "One lamp lights a cloud of flour" },
    { "id": "b2", "anchor": "The oven timer rings" },
    { "id": "b3", "anchor": "He slides it into the oven" }
  ]
}
```

Each anchor is a run of words copied from the text where the beat begins. SCR-005 looks for the anchors in beat order, each one from the end of the one before, so words that occur once in the file are the safe choice. A scene heading serves as well.

## Commands and outputs

Run from the package folder. The lint checks the form, the awk line gives the planning count, `dramakit script fill` writes `script.sha256` and `script.words` and checks the anchors, the stage check holds the script to its rules, and the `grep` lists the cues for the comparison with the characters.

```text
$ dramakit fountain lint script.fountain --mode generated
no findings
[exit 0]

$ awk '/^$/{s=0;next} s&&!/^\(/{print} /^[A-Z][-A-Z0-9 .()\047]*$/&&!/^(INT|EXT|I\/E)[. ]/{s=1}' script.fountain | wc -w
31

$ dramakit script fill package.json
night-bakery: filled script.sha256 and script.words (sha256 fab3c0b6e7ea..., 128 words)
anchors: all 3 beats are found in script.fountain, in order
[exit 0]

$ dramakit check package.json --stage script --strict
no findings
skipped CHR-001 vocab.characters_exist: shots is not written yet: the stage shots (skill drama-shots) writes it
skipped CHR-003 vocab.names_identical: shots is not written yet: the stage shots (skill drama-shots) writes it
skipped DLG-008 speech.lipsync_words: narration is not written yet: the stage audio (skill drama-audio) writes it
skipped DLG-013 speech.wordless_piece: the brief does not order a wordless piece
skipped SCR-012 budget.catalyst_position: no beat has the function catalyst, the catalyst stage of one-act@1
skipped SCR-014 budget.exposition_deadline: no beat has the function catalyst, the exposition stage of one-act@1
skipped SCR-023 plan.motif_appearances: shots is not written yet: the stage shots (skill drama-shots) writes it
skipped SCR-034 vocab.beat_acts: no beat of the script map names an act
skipped SCR-035 package.supplied_script: the brief records no supplied script, so none is kept as it came
[exit 0]

$ grep -nE '^[A-Z][A-Z0-9 .()-]+$' script.fountain | grep -vE '^[0-9]+:(INT|EXT|I/E)[. ]'
7:NELL (V.O.)
14:NELL (V.O.)
23:BAKER
[exit 0]
```

Every `skipped` line is a check that did not run, so none of them is a pass of its rule. The other `skipped` lines of the run belong to the rules of the brief (a song, a recorded finding) and are left out, as is the line that counts the rules. SCR-013 and SCR-036 did run, on the peel planted in b1 and paid off in b3, and found nothing. The cues were compared with the characters by hand, as `references/checks.md`, 'Silent passes' says: `NELL` and `BAKER` are the `nell` and `baker` of `characters`. The registry grows, so the `skipped` lines are read again in every run. The stage check stops at the script; the shots, the narration and the package come later.

## The judgement pass

One judgement run by a fresh subagent, briefed as in `references/judgement.md`; `dramakit review plan` names one pass over all eight rules at 30 s. The run of 2026-10-25 had the path of the script and, pasted into its brief, the brief fields, the beats and for each rule its statement with the holds and finding cells; `dramakit review view` and `dramakit review rules` now write that input into files. The run took 4 minutes, so the three runs that the fix rounds allow take about twelve. An earlier run, with the first wording of the brief (the judge read the fields from the package), gave the same eight results. The table below has the results and the quoted lines as returned (the run wrote pass for holds and n/a for not_applicable, which the brief now names); the last column is cut to its first clauses.

| Rule    | Result         | Quoted line                                                                  | Field and condition read                                                                                        |
| ------- | -------------- | ---------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| DLG-005 | holds          | "I'm coming at six. Keep one warm." / "Door's open, Nell."                   | all 3 spoken blocks tested by removal: the weakest loses the arrival and the request, the last the shift        |
| DLG-006 | holds close    | "It's your sister. Is Dad's peel still on that wall?" / "Door's open, Nell." | action lines covered: the peel is named aloud, the relation is said, the turn is action plus line               |
| DLG-007 | holds          | "You want me back, and you can't ask."                                       | `runtime_s` 30, half is 15 s; first beat at or after it is b3; before the cut: the hero, the want, the obstacle |
| DLG-009 | holds close    | "You want me back, and you can't ask. So I'm asking." / "Door's open, Nell." | cues covered: no line could swap speakers; the baker has one line of three words                                |
| DLG-010 | holds          | "Door's open, Nell."                                                         | calm words after the peel is hung back; the open door stands for welcome                                        |
| DLG-011 | not_applicable | none                                                                         | `brief.text_mode` is `balanced`, not `speech_first`                                                             |
| PKG-010 | holds          | "I'm coming at six."                                                         | `brief.claims` holds one claim; no brand or real bakery; the one figure is a fact of the story world            |
| SCR-031 | holds          | "Door's open, Nell." / "Keep one warm."                                      | `brief.tone` is "dry, tender": dry understatement and a tender ask, no line of the opposite tone                |

The writer then proved the quotes: every one was found with `grep -nF`, exit 0, on lines 8, 15 and 24 of the file. A quote that grep does not find voids its row. The two `close` marks are the two soft spots of the earlier run as well, and the writer kept both on purpose. "Keep one warm" names no loaf, and the heading and the gold loaves supply it. The baker has one line, so the voices contrast on one line only; the budget leaves him no more. Neither is a finding. Result: 7 holds, 1 not_applicable, no fix round needed.

## The gate

`dramakit gates` prints `G3+G4+G5  asked by drama-package; drama-script, drama-shots and drama-audio ask nothing` for this package: the runtime is 30 s, so G3 merges into G3+G4+G5, which `drama-package` holds. The message shows the whole script and the judged table, and asks nothing:

```text
G3 - script for night-bakery (30 s, narrative, generated)

<script.fountain in full>

Checks: no findings; skipped: CHR-001, CHR-003 and SCR-023 (shots), DLG-008 (narration), DLG-013 (not a wordless piece), SCR-012 and SCR-014 (no catalyst beat), SCR-034 (no act), SCR-035 (no supplied script).
Words: spoken 31 = 62 a minute (band 60 to 75); script 128 (allowed 81 to 131); speakers 2 of 2.
Supplied script: none.
Judged: 7 holds, 0 warning, 0 info, 1 not applicable.
<judge table>
Open items: none.
Waivers and kept findings: none.
Assumptions: SCR-014 had no `catalyst` beat to measure and DLG-008 no narration to weigh; b1 is named as the exposition by reading, and the cues were compared with the characters by hand.
G3 merges into G3+G4+G5 at this runtime. Approval comes at the end of drama-package.
Next: drama-shots, then drama-audio. A later change to the text stales scenes, shots, narration and cues.
```

The run state then holds `G3: merged into G3+G4+G5 (runtime_s 30)` under `## Decisions`. Above 30 s the same message ends with the question `Approve the script as shown?` and the two options Approve and Reject.

Hand-over notes. Nell's first line takes 8.13 s of sound, so it is voice-over and the shots stage plans it a long shot (TIM-007 reads the ratio). The baker's closing line is one lip-sync clip. Cues, tags and the timer sound are `drama-audio`'s.
