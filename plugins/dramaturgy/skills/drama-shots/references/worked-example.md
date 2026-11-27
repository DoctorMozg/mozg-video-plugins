# Worked example

<!-- toc:start -->

## Contents

- The case
- The targets
- The first draft and what the check said
- What only reading finds
- The final plan
- The speech room
- The judge's table
- What the package stage sees
- The gate message and the run state

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. Every printed line below was produced on 2026-10-29 on a scratch package, and a later run reads the rows again.

## The case

`night-bakery`, 30 s, 9:16, narrative, tone 'dry, tender', generator profile `seedance-2.5@1`. The brief's constraints are 'One location, one night.' and 'No face closer than a medium shot.' The script map has three beats: a hook (0 to 10 s, carried by dialogue), a turn (10 to 20 s, by sound) and an ending (20 to 30 s, by picture). The baker is on screen; Nell is a voice on a phone and never seen; one prop, a long peel, goes from the wall to the oven and back. The script has two voice-over lines of Nell's and one answer from the baker.

At the start `dramakit check <package> --stage script --strict` printed `no findings` with exit 0, and `dramakit check <package> --stage shots` on the same package exited 2: `scenes is missing: the stage shots (skill drama-shots) writes it`.

## The targets

Read before the first shot, as the run states them in its first message. The case names `seedance-2.5@1`; the rows are read from the profile that the brief names, and another profile gives other figures (`dramakit data show profile <profile>`):

| Target                      | Read                              | Row                                                               |
| --------------------------- | --------------------------------- | ----------------------------------------------------------------- |
| clip window                 | 4 to 30 whole seconds             | `dramakit data show profile seedance-2.5/clip_window`             |
| price of one causal beat    | 4 s (calibrated)                  | `dramakit data show profile seedance-2.5/beat_price_s`            |
| internal cuts               | from 13 s                         | `dramakit data show profile seedance-2.5/internal_cut_min_s`      |
| scene limit                 | 60 s                              | `dramakit data show profile seedance-2.5/scene_limit_s`           |
| characters in one frame     | 3                                 | `dramakit data show profile seedance-2.5/characters_in_frame_max` |
| shortest voice file         | 1.8 s                             | `dramakit data show profile seedance-2.5/audio_min_s`             |
| same-size run, close-up run | 3 and 2                           | `dramakit data show family same_size_run`, `close_up_run`         |
| speech rate                 | 2.584 words/s (1.81 to 4.17)      | `dramakit rates show tempo.eleven_v3`                             |
| hold band                   | none: the brief names no register | `dramakit data show family registers`                             |

The standing restriction is read from the brief too: no face closer than a medium shot, so the two close-ups of the plan are on a timer and on hands.

## The first draft and what the check said

The draft was one scene of six shots at 5 s, five of them medium. `dramakit check <package> --stage shots --strict` printed the findings below, one of them an error, and exit 1, and `dramakit ledger <package>` marked each of its flips `without a reason`:

| Rule              | What it said                                                                                                    | The change                                                           |
| ----------------- | --------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| SHT-011           | All 6 shots are planned at the same length.                                                                     | 10 s for the hook, which carries a voice, and 4 s for the rest       |
| SHT-028           | The plan reads as a slideshow: 3 of 5 kinds of sameness cover more than half of its 6 shots                     | sizes, movements and lengths vary with the beats                     |
| SHT-015, SHT-016  | the camera note of `s02` says 'slow and dramatic': an intensifier, and a direction with no visible result named | the visible result: slow, until the bell and the dial fill the frame |
| SHT-020           | `s03` says 'does not move'                                                                                      | the action that happens: he turns and lifts the peel                 |
| SHT-002 (3 shots) | `s03`, `s05` and `s06` hold 2 causal beats in 5 s, and 5 s pays for 1                                           | one beat in each 4 s shot                                            |
| SHT-008           | 4 shots in a row keep the size 'medium'; the narrative family allows 3                                          | close-ups on the timer and the hands, a wide for the walk            |
| SHT-026 (several) | the baker faces right in `s04` and left in `s05`, and his place beside the peel flips at three cuts             | every shot after the first stages the baker and the peel as before   |
| SHT-025 (error)   | the 'condition' of 'peel' falls from level 1 in `s05` to level 0 in `s06`, and a tracked state never falls      | 0 dusty, 1 shaken off, 2 white with flour: a level only rises        |

## What only reading finds

The draft's fifth shot, 'He slides the peel into the oven and the gold loaves come out steaming', planned for 5 s, holds two actions with a baking time between them, and a generator cannot cut inside the shot. SHT-002 counted its two causal beats, but cutting the list to one beat is no fix: one 8 s shot with one causal beat for the slide and the steaming loaves, in the place of `s04` and `s05`, printed `no findings` with exit 0 (2026-10-29). Only a read for SHT-007 finds the defect. The plan splits it at a cut: the slide in `s04`, and the loaves steaming on the bench in the wide shot `s05`.

The same six shots in three scenes, one per script beat, in one room on one night, are a second case. At this stage that plan printed `no findings` with exit 0 (before SHT-072, which reads the lengths and not the scenes), and only `dramakit plan` hinted at it: `3 clips for 30 s` where the one-scene plan says `1 clip for 30 s`. SHT-013 is judged, and it names the fault. The plan below is one scene.

## The final plan

One scene, `sc1` 'The night bakery', `duration_s` 30, beats `b1`, `b2` and `b3`:

| Shot | Beat | Seconds | Camera                                                                         | What it shows                                                       | Sound                   |
| ---- | ---- | ------- | ------------------------------------------------------------------------------ | ------------------------------------------------------------------- | ----------------------- |
| s01  | b1   | 10      | wide, eye level, static                                                        | he presses play and his eyes settle on the peel                     | ambience (voice-over 1) |
| s02  | b2   | 4       | close-up, eye level, push in; slow, until the bell and the dial fill the frame | the timer reaches zero and rings                                    | ambience                |
| s03  | b2   | 4       | medium, eye level, static                                                      | he turns, lifts the peel off its hook, dust falls                   | ambience (voice-over 2) |
| s04  | b3   | 4       | close-up, eye level, static                                                    | floury hands slide the dough-laden peel into the oven               | ambience                |
| s05  | b3   | 4       | wide, eye level, static                                                        | gold loaves steam as he crosses to the wall and hangs the peel back | ambience                |
| s06  | b3   | 4       | medium, eye level, static                                                      | he picks up the phone and speaks into it                            | speech_lipsync          |

`s01` is `must` with fallback `black`, the rest `should` with `hold`. `s06` is the only lip-sync shot: it carries `speech_ref` `line_baker`, the id that `drama-audio` gives the baker's line, and the risk 'The lips are small at a medium shot, and the brief rules out a closer face.' The commands and what they printed, before SHT-072 existed:

```text
dramakit check <package> --stage shots --strict
no findings
skipped DLG-008 speech.lipsync_words: narration is not written yet: the stage audio (skill drama-audio) writes it
skipped SHT-019 vocab.in_frame_text: overlays is not written yet: the stage audio (skill drama-audio) writes it
skipped SHT-042 package.speech_lines: narration is not written yet: the stage audio (skill drama-audio) writes it
skipped TIM-006 budget.lipsync_cap: narration is not written yet: the stage audio (skill drama-audio) writes it
skipped TIM-016 budget.lipsync_floor: narration is not written yet: the stage audio (skill drama-audio) writes it
exit 0

dramakit ledger <package>
night-bakery: 6 shots in play order, 6 staged, 0 flips (0 without a reason)

dramakit plan <package>
sc1  The night bakery
  30 s, 3 beats: 1 clip: 30 s (3 beats)
1 clip for 30 s, against a runtime of 30 s; 0 notes
```

Since SHT-072 the same lengths print one warning. A scratch copy of the contract example cut to these six lengths, 10 s and five of 4 s, printed `shots[3].planned_s  warning  SHT-072  5 shots in a row last the same to one frame (4 s, 4 s, 4 s, 4 s, 4 s), so the cut ticks at one beat.` (2026-11-05). It is the fault the judge reads as TIM-010 below, and the shots cannot mend it: the hook keeps its 10 s for the voice, and the five beats after it fill the other 20 s at the 4 s floor. It stays open for the gate, where the user lengthens the runtime, shortens the first voice-over or keeps the run with a reason of their own (`references/checks.md`, 'Waivers'). The plan marks no key shot: in one scene only the longest shot can hold longest (SHT-073), and the brief names no register, so TIM-018 prints as skipped.

The `checks:` line and the skipped lines that report nothing to read (no song, no catalyst, no continuous shot, no face-reference move, no look) are left out here: they say that the plan gives those rules nothing to measure. The three lines shown wait for the narration and the overlays that `drama-audio` writes. The plan proposes one clip of 30 s and is a floor: the six shots are the writer's, set by the causal beats.

## The speech room

One row per spoken line of the script, from `dramakit view <package> shots`, with the rate read from `tempo.eleven_v3` (pooled 2.584 words/s, slowest measured line 1.81). Before `drama-audio` writes the narration, the two voice-over lines read `none yet` in the column of the shot, so the writer names the shot meant to carry each and works out its ratio; the lip-sync line is placed by its `speech_ref`:

| Line                                 | Words | Seconds, pooled / slow end | Shot, window | Ratio, pooled / slow end | Lip-sync room                                             |
| ------------------------------------ | ----- | -------------------------- | ------------ | ------------------------ | --------------------------------------------------------- |
| 'It's your sister. Is Dad's peel...' | 21    | 8.1 / 11.6                 | `s01`, 10 s  | 0.81 / 1.16              | voice-over                                                |
| 'I'm coming at six. Keep one warm.'  | 7     | 2.7 / 3.9                  | `s03`, 4 s   | 0.68 / 0.97              | voice-over                                                |
| 'Door's open, Nell. Come in.'        | 5     | 1.9 / 2.8                  | `s06`, 4 s   | 0.48 / 0.69              | 5 of 5 words, fits; 1.9 s against the 1.8 s minimum, fits |

The first line is a risk at the slow end (1.16 of its window), so `s01` keeps its 10 s and the line goes to `drama-audio` with that note. A shorter baker line, 'Door's open, Nell.', puts a different row in the table: `3 of 5 words, fits; 1.2 s against the 1.8 s minimum, UNDER`. TIM-016 flags it once the narration exists, which is the audio stage. On a whole copy of the package with that line, `dramakit check <package>` printed `narration[2].est_duration_s  error  TIM-016  The lip-sync line 'line_baker' runs about 1.2 s, under the 1.8 s that seedance-2.5 takes of a voice.` (exit 1), and `dramakit package export` refused the plan for the same line. The line is not this skill's to fix: it goes to `drama-script` to lengthen, or to `drama-audio` to deliver as voice-over, and it is an open item.

## The judge's table

Judged by the writer, not independent: no subagent was started for this example. The table was judged before SHT-034 to SHT-037, SHT-039 and SHT-050 existed, so it has no row for them; a run now judges every rule that `dramakit review plan` lists for the package. The quotes were found with `grep -nF` in `package.json` (and the script for TIM-011), for example `221:        "note": "slow, until the bell and the dial fill the frame"`.

| Rule    | Result               | Quoted text                                                                                  | Field and condition read                                                                                                                  |
| ------- | -------------------- | -------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| SHT-005 | holds                | slow, until the bell and the dial fill the frame                                             | `shots[1].camera.note`: the only move is the push on the timer, and the beat it serves is carried by sound                                |
| SHT-006 | holds                | the oven timer rings and the baker, who has stood still, takes the peel off the wall         | the sizes run wide, close-up, medium, close-up, wide, medium: a step at the turn and again at the ending                                  |
| SHT-007 | holds                | slide the dough-laden peel into the oven mouth                                               | `shots[3].action`: one action for 4 s, no time passing inside the shot                                                                    |
| SHT-012 | holds                | none                                                                                         | every shot lists a causal beat                                                                                                            |
| SHT-013 | holds                | The night bakery                                                                             | `scenes[0]`: three beats in one location on one night, no break of place or time                                                          |
| SHT-027 | holds                | Gold loaves steam on the bench as he crosses to the wall and hangs the peel back on its hook | `shots[2]` to `shots[4]`: the peel leaves the hook, goes into the oven and comes back, each move an act that is shown, from camera side a |
| TIM-010 | finding, info, close | he picks up the phone and answers                                                            | `shots[1].planned_s` to `shots[5].planned_s`: five shots at 4 s after the 10 s hook, so the ending has no longer shot to hold on          |
| TIM-011 | holds                | Is Dad's peel still on that wall?                                                            | `shots[0]` holds 10 s for one causal beat, and the 6 s beyond its price serve the 21-word voice-over                                      |
| TIM-012 | holds                | he turns, lifts the peel off its hook and dust falls from it                                 | each 4 s shot is one beat on its own set-up, and joining two needs an internal cut that the profile allows from 13 s                      |

The finding is not repaired by the shots: the 30 s runtime has 10 s for the voice and 4 s for each of five beats, and a longer last shot needs a shorter voice-over or a longer runtime. It becomes an open item, beside the SHT-072 warning of the same lengths.

## What the package stage sees

On a whole copy (the narration with its three lines, one audio cue and empty overlays, and `dramakit script fill` run once so that the recorded words and hash match the script file), `dramakit check <package> --strict` printed `no findings` with exit 0 before SHT-072 existed, and both exports were written: `the generation plan of night-bakery, 11 requests (6 video, 2 image, 3 speech)` and `the assembly manifest of night-bakery, 6 shots, 3 stems, 0 cues`. The notice `left out audio_cues[0]: the video request of shot s02 makes the sound with the picture` followed each export: the timer cue rides on the picture of `s02`. The lip-sync shot `s06` came out as this prompt, with the sentence that asks for one shot and the audio line that carries the voice (run of 2026-10-30):

```text
... Long wooden peel: long ash-wood bread peel with a broad rounded blade and a smooth straight handle. The baker is in the center of the frame, facing the camera. Long wooden peel is on the right of the frame, facing the camera. Starting state: the peel hangs white with flour and the phone lies on the bench. He picks up the phone from the bench, raises it to his ear and speaks into it, his lips following the words. Camera: medium shot, eye level, static. One continuous shot, no cuts. Audio: @Audio1 carries the voice of the baker; preserve its spoken voice and timing, with precise lip articulation and continuous natural micro-expressions. Add no music. Ending state: the phone is at his ear and he has answered.
```

The prop sentence is the spec of the cast, with its position and its wear left to the shots (the worked example of `drama-bible` shows a spec losing both). The dust stands in the `start_state` of `s03` and the flour in the `start_state` of `s06`, with the levels in `tracked`. The export repeats the spec of a prop in every shot that lists it and never reads `tracked`, so a spec that names a state the shots change contradicts the shot. The first cast of this package did: its spec read 'long ash-wood bread peel, grey with dust, hung on a hook on the wall', and the prompt of `s06` printed that ahead of 'the peel hangs white with flour' (run of 2026-10-28). CHR-019 now warns about those words ('hung' as a position, 'dust' as wear that a beat changes), and the same spec with 'a bandaged handle' in place of them printed `no findings` (2026-10-29): the rule knows a list of words and no more. So the cast sentences are read against the shots by hand, and a record that fails is not edited here: it goes back to `drama-bible` as a `G4 open:` line.

## The gate message and the run state

The runtime is 30 s, so G4 is merged into G3+G4+G5 and the message asks nothing:

```text
G4 - shots for night-bakery (30 s, narrative, generated)

<shot list>
Plan: 1 clip for 30 s, against a runtime of 30 s; 0 notes; ledger: night-bakery: 6 shots in play order, 6 staged, 0 flips (0 without a reason).
Checks: 1 warning, SHT-072 at shots[3].planned_s, open; skipped: DLG-008, SHT-019, SHT-042, TIM-006 and TIM-016 wait for the narration and the overlays that drama-audio writes, and the others had nothing to read in this plan.
Speech room: <speech room>
Judged: 8 holds, 0 warning, 1 info, 0 not applicable; judged by the writer, not independent.
<judge table>
Lip-sync shots: s06 (speech_ref line_baker); that a voice file moves the lips is UNTESTED on the fal endpoint.
Likeness: none.
Open items: SHT-072 (warning), TIM-010 (info); see the run state.
Waivers and kept findings: none.
Assumptions: the 4 s price of a beat is calibrated, not a fact; the shot count band is theory (UNTESTED).
G4 merges into G3+G4+G5 at this runtime. Approval comes at the end of drama-package.
Next: drama-audio.
```

```text
## Decisions
G4: merged into G3+G4+G5 (runtime_s 30)
G4 open: SHT-072, shots[3].planned_s, five shots of 4 s after the hook; the same cause as TIM-010
G4 open: TIM-010, shots[1].planned_s to shots[5].planned_s, the ending has no longer shot until the voice-over or the runtime changes
Speech room: 3 lines, 0 below audio_min_s, 1 risky at the slow end of the rate band (line_nell_1, handed to drama-audio)
```
