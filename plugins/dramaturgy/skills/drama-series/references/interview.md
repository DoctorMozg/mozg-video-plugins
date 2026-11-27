# Interview

<!-- toc:start -->

## Contents

- Take stock
- What the draft holds
- The window
- Run state

<!-- toc:end -->

`dramakit X`, `<plugin>`, `<series>`, `<draft>`, `<words>` and `<day>` mean what they mean in `SKILL.md`.

## Take stock

Read the request and every file it names once, then sort the fields of the bible before the first question. The owner is asked only what the request and the files leave open, and a field nobody can settle becomes a gap in the draft, never a plausible filler.

| Pile                     | Fields                                                                                                    | Move                                            |
| ------------------------ | --------------------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| Settled by the request   | title, kind, platform, aspect ratio, the runtime of an episode, the footage or the song                   | Write it down. Ask nothing.                     |
| Proposable from the data | family, structure template, resolution, palette, style family                                             | Propose; the owner corrects it in the draft.    |
| Only the owner can say   | premise, the end the series heads for, world rules, who the cast is, the loudness every master is made to | Ask. If the owner cannot say yet, leave it out. |

Say the sorting in one message before asking, and ask in at most two turns before the first draft.

## What the draft holds

For `init`, `<draft>` is the whole bible but its log, with paths relative to `<series>/series`. The fields that every series needs, and where each comes from:

- `series_id`: the slug of the title, lower case. `title`, `kind` (`fiction`, `footage` or `music`), `language` (`en`; version 1 writes English only), `premise` in the owner's words.
- `format`: the runtime band of an episode in seconds, `family`, `structure_template` (a name that `dramakit data list template` prints), `platform`, `aspect_ratio`, `resolution` and, when the owner names one, `loudness_target`. Each episode brief copies these word for word.
- `format` also holds the answers every episode would otherwise be asked again: `wordless` with `text_mode` (speech), `youngest_viewer_age` and `inserts`. Ask each once at `init`, with the usual recommended option; `series open` copies what is stored into the brief of each episode, and `drama-brief` asks only what is absent. The danger answer of an episode has no field and is still asked each time (the series-bible contract has no field for it, checked 2026-11-19).
- `style`: `style_line`, `palette` and `style_family`, copied into every episode brief and every plate prompt, so they are the owner's choice and are written once.
- `rules`: the rules of the world, one sentence each, with an id. A rule the owner states is written as stated. A rule that cannot be kept in a known case gets an `exception`, written once with the owner's words: for a rule that each new prop needs a real reference image, `no real image exists for a printed prop or document; it is drawn from words`. The canon sheet quotes the exception under its rule, so `drama-review` does not raise that case again.
- `cast`, `places`, `props`: the records of `drama-bible`, in the shape of the package, each with a first state. Ask the owner for roles and for what must stay identical, then design them with `drama-bible`'s method for a single film (`<plugin>/skills/drama-bible/references/cast-and-names.md`); names come from the world of the series, not from a default list.
- `episodes`, `window`, `loops`, `secrets`, `payoffs`, `irony_gaps`, `events`: empty at the start unless the owner has them. Loops, secrets and payoffs the owner states for the first episodes are written with the episode they open in.

A footage series records its sources and a counter (`references/lorekeeping.md`, 'Kinds'). A real person in the cast or the footage is written with the person's `consent` (the owner's words, the date and what they cover) and `sources` (each file with its sha256); without consent no plate, upload or take of that person is made.

## The window

```bash
dramakit series init <series> --from <draft> --words "<words>"
dramakit series window --from <draft> --series <series> --words "<words>"
```

The window is three to five slots, one for each next episode, and it is planned again after every closed episode. A slot holds:

- `episode`: the number in release order.
- `purpose`: one sentence, what the episode is for in the series.
- `focus`: the character the episode follows.
- `loops`, `secrets`, `payoffs`: the ids of the parts of the bible that the episode moves, opens or pays off.
- `tension`: 1 to 5, how hard the episode presses.

`<draft>` for `window` is a JSON object that holds `window` (the slots) and, to move the window of an open loop, `loops` (`{id, window {first, last}}`); nothing else of the bible is in it. Ask the owner for the purpose of each slot and for the loops they want kept open; propose the rest and mark it as proposed. A slot never plans an episode that is released or closed, and every id must name something the bible holds. After the write, `dramakit series window` lists each loop that is open past its window: ask the owner for each one whether it closes in a coming slot or its window moves, and put the answer into the next draft (`loops` with a new `window`).

## Run state

The state lives in `.mz/task/<task>/state.md`; on a same-day collision add `_v2` to `<task_slug>`.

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

<!-- run-state:end -->

Here `what_remains` starts as `[interview, draft, init, window]`. In place of the `Package:` line write `Series: <series>`, and `Project:` holds the series id. At the hand-over add:

```text
## Decisions
Init: last-ferry started 2026-11-05, words "Start it as drafted."
Window: episodes 3 to 5 planned 2026-11-05, words "Three more, ending on the last crossing."
```

A line for each write, with the date and the owner's words as they gave them. `Phase` says the step to resume from, and every step is safe to repeat: `init` refuses a series that has a bible, and a command that already ran is found in `dramakit series show`.

Hand over with the series folder, the handbook path and the next skill, `drama-brief` for the first episode that is opened.
