# The viewer round

A viewer round asks whether the finished film carries its meanings. Blind viewers read the transcript of the master's mix (and, in one arm, its contact sheets), answer questions about the film, and the answers are held against a key built from the package. It judges the narration and the edit, never the package text.

## When to run it

- After a master exists: the bound cut rendered by `ffkit render` (ffmpeg-render) or by Resolve, with sound. Before a master the round has nothing to hear.
- Not for a written stage: the review passes judge those (`references/evaluators.md`).
- A round costs 13 viewer dispatches and 2 keeper dispatches at the default `--runs 5` (each narration run is an open dispatch and a probe dispatch, then one open and one probe for the full arm and one probe for the control). Say so before it starts; it makes no paid call of its own, and the viewers and the keeper run on the session's model.

## The commands

`<round>` is a new folder, `.mz/task/<task>/viewer/`. `<file>` is the master, the finished film.

```bash
ffkit viewing <file> --out <round>/viewing
dramakit viewer key <package> --out <round>/key.json
dramakit viewer ask <package> <round>
dramakit viewer key <package> --out <round>/key.json --why <round>/why.answer.json
dramakit viewer view <round>/key.json <round>/viewing/viewing.json <round>
dramakit viewer grade-sheet <round>/key.json <round> <round>/grading.md
dramakit viewer gate <round>/key.json <round> <round>/grades.json
```

Between them, the agents:

1. After `viewer ask`: one `dramaturgy:viewer-keeper` in ask mode on `<round>/why_sheet.md`. Its answer is saved unchanged to `<round>/why.answer.json`, then the key is written again with `--why`. A refusal names the leaking question or the unknown `beat_id`; the keeper is dispatched once more, never edited by hand.
1. After `viewer view`: the printed `next:` lines give the order, one per arm, and the file each answer saves to. Each dispatch is one `dramaturgy:drama-viewer`, started fresh. Each narration run k is an open dispatch to `open.run<k>.answer.json`, then a probe dispatch to `probes.run<k>.answer.json`; the full arm has one such pair (run 1), the control arm probes only. Open run k comes before probe run k, and every dispatch is a fresh viewer. Runs do not depend on each other, so they may start together; a viewer never sees another answer.
1. After `grade-sheet`: one `dramaturgy:viewer-keeper` in grade mode on `<round>/grading.md`, saved to `<round>/grades.json`.

A viewer answer is saved as the agent wrote it; when it sits in a fence or prose, only the object from the first `{` to the last `}` is kept (the gate reads plain JSON). A reply that does not parse or does not match its arm and part is dispatched once more with the same prompt; nothing is repaired by hand.

## The prompts

Each is these lines and nothing more, with absolute paths. A viewer prompt has no word about the film, the package or the key:

```text
Arm folder: <round>/narration
Part: probes
Arm: narration, run 2
```

```text
Mode: ask
Sheet: <round>/why_sheet.md
```

```text
Mode: grade
Sheet: <round>/grading.md
Key: <round>/key.json
```

The viewer's folder holds the transcript, the questions and, in the full arm, the sheets. The key, the package and the other arms stay out, and no prompt names them.

## Reading the report

`viewer gate` writes `viewer.report.md` and `viewer.report.json` into the round and exits 1 while a meaning is not carried or the narration does not state the brief's outcome. Each meaning has one verdict:

| Verdict                | Reads as                                                                   |
| ---------------------- | -------------------------------------------------------------------------- |
| carried                | the narration arm answered it from the transcript, with a quote that held  |
| picture_only_by_design | missed by the narration, but its beat is marked `carried_by: visual`       |
| missed_by_narration    | the full arm got it from the picture; the narration or the edit loses it   |
| missed_everywhere      | neither arm got it; the script or the edit leaves it out                   |
| UNCERTAIN              | the narration runs split, so no majority; the flip rate says how far apart |

Other fields:

- **guessable**: the control arm, which has no film, answered it right. The meaning stays in the report, and credit comes only through supported evidence.
- **memory**: a right answer whose quote was not found near its time, or whose quote alone does not support it. It earns no credit; a famous story answers from memory this way.
- **flip rate**: the share of runs that disagree with the majority.
- **nearest narration line**: the transcript line that shares the most words with the key answer. Read it beside each miss. A line that holds the meaning but is garbled in the transcript is a whisper error; a nearest line with no shared meaning is a lost line.
- **open recall**: which meanings each open answer states. It supports the probes and carries no verdict. A run covers what any of its open answers cover; an arm covers a meaning when most of its open runs cover it (an even split covers nothing), the same majority as the outcome line.
- **outcome**: the brief's outcome is no probe, because a purpose question asks for more than a transcript says. The key holds it apart, and the keeper marks each answer to the open question O2 (the point of the film) with `states_outcome`: true when the answer gives the outcome's main feeling, thought or action (what the viewer should feel, think or do) in any words, on the same evidence rule, even with detail clauses missing; false when it names another point or none. The report gives one line per arm: stated when most open runs of the arm state it, not stated when most do not, UNCERTAIN on a split. A narration arm that does not state it, or splits, is a finding and fails the gate like a missed meaning; the full arm's line is information. A brief with no outcome gives the line 'the brief names no outcome' and no finding. The narration arm has as many open runs as probe runs, so one strict grade does not decide the arm. Grading the outcome this way, and the main-point rule with several open runs, are UNTESTED live.

`viewer gate` also writes `viewer.findings.json`. `dramakit review page <package> --check <round>/viewer.findings.json` puts the summary and each unmet meaning among the needs of the film's review page.

## Limits

- Sound reaches the viewers as words only. Tone of voice, music mood and effects are not judged; that a viewer round misses them is UNTESTED.
- Whisper errors on the mix count against the narration, as a mumbled line is lost to a person too, but a model mistake reads the same way. The nearest line tells them apart; a person listens at that time for a close case.
- The key holds what the package says the film means. A meaning the package never wrote is not asked.

## Current evidence

One live run, 2026-11-21, on a synthetic board of one package example (harbour-morning, six narration lines, five meanings, 4 films: the clean one and 3 plants that each remove one line from the transcript), 3 narration runs, model `claude-opus-5-5` for the viewers and the keeper, n = 3 planted misses and 17 untouched meanings. The count is small and the board is not a real film; both rates are UNTESTED beyond it.

- Hit rate: 3 of 3 planted misses came out as missed (Wilson 95 %: 0.44 to 1.00).
- False alarms: 4 of 17 untouched meanings came out missed (Wilson 95 %: 0.10 to 0.47). All four are the outcome probe "What is this film for?", which the viewers answered `cannot_tell` on the clean film too, although a line states the mood; the other 13 meanings had none (0 of 13, Wilson 95 %: 0.00 to 0.23). A purpose question asks for more than a transcript says, so the outcome is no longer a probe; the open recall grades it (see Reading the report).
- 32 dispatches, about $1.37, 3.6 minutes with four running together; no reply needed a second dispatch.
- Source: `tests/live_claude/test_live_viewer.py` on `tests/calibration/viewer_plants.json`. The same board answered by a scripted viewer is in `make check`.
