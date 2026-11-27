# Judgement checklist

<!-- toc:start -->

## Contents

- PKG-009: the idea fits the runtime
- Chain and count
- Too big
- Too thin
- Specificity
- Gaps
- Recording the result

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## PKG-009: the idea fits the runtime

Read the rule first: `dramakit rules show PKG-009`. It is a craft default, so a finding is a warning at most and the user may overrule it with a reason. This skill applies it to the idea and the runtime of the brief before any beat exists. The beat-level rules judge the same defects again later (they are named in the tables below), and a fault found here costs one sentence to fix.

## Chain and count

Write the idea as a chain with one clause per change: who does what, and what is different afterwards. Count the clauses.

```text
Idea: a paper boat crosses a puddle after the rain.
1. A girl sets a paper boat on the puddle.
2. Wind pushes the boat toward the drain.
3. A snail on the kerb blocks the way and the boat turns.
4. The sun comes out and the boat reaches the far edge.
```

Count: 4. Two readings follow, both arithmetic on rows:

1. **Beats the runtime holds.** `dramakit data show family beats_per_minute` gives a low and a high for the family. The runtime holds `low x runtime_s / 60` rounded down to `high x runtime_s / 60` rounded up. The chain count must lie inside. A runtime that holds the chain lies between `count x 60 / high` and `count x 60 / low` seconds. `drama-story` runs the same sum on the real beats (TIM-003).
1. **Beats the generator can show** (generated and mixed modes). `dramakit data show profile <profile>/beat_price_s` gives the seconds one causal beat costs at least inside a shot. `count x price` must not exceed `runtime_s`.

## Too big

> Source: earlier pipeline of the same author: screenwriter prompt, dramaturgy section (a Russian text, translated and back-translated twice), read on 2026-10-24. Edits: the numbers are replaced by rows of the data; the columns after the first two are the plugin's own.

| Misfit                     | What it looks like in the idea                                                       | Row to read                                                                       | Fix                                                                                                      | Judged again |
| -------------------------- | ------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- | ------------ |
| A subplot                  | Two wants or two obstacles in the chain.                                             | none                                                                              | One want, one obstacle.                                                                                  | SCR-016      |
| A ceremony of introduction | The idea opens by presenting someone: a name, a job, a history.                      | none                                                                              | The hero walks in already doing what gives the want away.                                                | SCR-028      |
| Too many speakers          | More speaking roles than the row allows for this runtime.                            | `speaker_limits`: the first row whose limit covers the runtime                    | One person plus a voice or an environment that answers.                                                  | DLG-002      |
| Backstory told in words    | A line must explain the past.                                                        | none                                                                              | The past shows as the state of an object or a body. A spoken explanation costs a whole beat.             | SCR-018      |
| Too many places            | More changes of place than the runtime pays for.                                     | `location_changes_per_minute`: allowed is the rate x `runtime_s` / 60, rounded up | Fewer places. Each change costs a beat.                                                                  | SCR-015      |
| A pure establishing shot   | A shot would only show where the story happens.                                      | none                                                                              | The place is the background of an action.                                                                | SCR-029      |
| A slow ramp-up             | The chain opens with set-up, so the first change would come after the hook deadline. | `hook_deadline`: seconds, a share of the runtime, or the earlier of the two       | Open the chain on the change. A turn that sits mid-film in a feature must come inside the deadline here. | SCR-011      |

SCR-016, SCR-018 and SCR-028 hold for the narrative, social and ad families only. In the explainer and music-video families the same faults are still a misfit, but no later rule names them.

Generated and mixed modes add one more reading: the characters in frame at once must not exceed `<profile>/characters_in_frame_max`. Likeness-risk content is shown to the user as the profile row states it, never reworded. So is an idea that holds what the content policy restricts (`<profile>/content_filter`), with the staging choices (`interview.md`, 'Special inputs').

## Too thin

A piece can fall short by holding too little. Each of these is a finding:

- **A postcard.** Write "At the start ...; at the end ..." in one sentence. If the two halves describe the same state, nothing changes and nothing is a piece.
- **Fewer changes than the runtime holds.** The chain count is below the low end of the range in the first reading.
- **One picture for the whole runtime.** A single held image carries the length ("a boat floats" for a minute).
- **Footage that runs out** (footage and mixed modes). The clip durations total less than `runtime_s`, or the idea needs a kind of shot no clip shows.

Fix: add a change that the viewer can see, shorten the runtime (the cheaper and usually the better fix), or choose another family. A shorter runtime is offered first.

## Specificity

After the Specificity Discipline section of the mozg `expert-copywriter` agent, in own words. It governs every free-text field: `audience`, `idea`, `outcome`, `tone`, `style_line`, `claims` and `constraints`.

1. **Earned specifics only.** Every number, name, date and quote comes from the user. A smaller invented number is still invented. Fewer true facts beat many guessed ones.
1. **Observable over hidden.** Describe what the viewer sees or hears. A claim about how something works inside is written only when the user described it.
1. **A named source or none.** "Experts say", "studies show" and "trusted by leading brands" are cut unless the user names who.
1. **Causal restraint.** Write "after X, Y happened" unless the user states a measurement that shows X caused Y.
1. **When it cannot be checked:** attribute it to the user, soften it, cut it, or write the gap marker. Never fill the hole with something plausible.

| Field       | Weak                               | Holds                                                                                       |
| ----------- | ---------------------------------- | ------------------------------------------------------------------------------------------- |
| audience    | "general audience"                 | The user's own words, such as "parents of children who watch before bed", or the gap marker |
| tone        | "engaging and modern"              | "tender, slow: long held shots, one soft voice"                                             |
| style_line  | "cinematic, high quality"          | "warm lamp light on wet stone, teal and amber, a paper-cut look"                            |
| claims      | "Loved by thousands of customers." | A claim the user stated, with the source they named, or no claim                            |
| claims      | "The oven learns your habits."     | "The oven shows the time left on its door." (observable, and said by the user)              |
| constraints | "Keep it kid friendly."            | "Nothing scary: no thunder, no dark corners." (one limit, and observable on the screen)     |

A style line names no living artist, studio or franchise. It describes medium, palette, light and texture.

## Gaps

A gap is for a fact only the user has: the audience, a claim and its source, a product name, a section list, a limit. The marker is `[BRIEF GAP: <field> - <what is missing>]`. It goes into `assumptions` and into `brief.md` (the `## Gaps` section) with the same text, so the user sees every open item at the hand-over and a later stage reads the field as unknown, never as a default.

A craft choice the user hands over ("you decide") is not a gap. It is decided and recorded as `<field>: <value> chosen by the assistant at the user's request`.

The idea cannot be a gap: no idea, no brief.

## Recording the result

Put the table in the reply, one row per reading, each quoting the field and the condition it checked. A row that holds has the same shape as a finding. The result is `holds`, `finding` or `not_applicable`.

| Item       | Reading                                                                    | Result |
| ---------- | -------------------------------------------------------------------------- | ------ |
| Beats held | chain of 4; `beats_per_minute` at `runtime_s` 45 holds `<low>` to `<high>` | holds  |
| Beat price | 4 x `<price>` s against `runtime_s` 45                                     | holds  |
| Speakers   | 0 speaking roles; `speaker_limits` allows `<n>` at this runtime            | holds  |
| Places     | 1 place; `location_changes_per_minute` allows `<n>`                        | holds  |
| Hook       | clause 1 is already a change; `hook_deadline` is `<value>`                 | holds  |

On a finding, show the user the row and two fixes (cut the named item, or move the runtime into the range the arithmetic gives), and wait for the choice. Never cut the idea unasked. If the user keeps the idea as it is, add `PKG-009: <item> kept at the user's request on <date>` to `assumptions` and say so at the hand-over.
