# Speech and sound

<!-- toc:start -->

## Contents

- Budgets
- Counting spoken words
- Channels
- Lines that stand alone
- The empty-line test
- Active voice
- Subtext and voices
- Long speech and the lip-sync hand-off
- Sound as a dramatic tool
- Speakable lines
- Sources

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## Budgets

> Source: earlier pipeline of the same author: screenwriter prompt, speech and subtext section. Russian, whole section, translated and back-translated 2026-10-25 (meaning held). Edits: every figure is replaced by the data row named in the table; the examples are the plugin's own.

Every budget is read from a row, computed for this runtime and written in chat before the first line.

| Budget                              | Row to read                                                                                                     | Arithmetic                                                                                      |
| ----------------------------------- | --------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| Spoken words, voice-over included   | `dramakit data show family speech_band`: the cell of the family and `brief.text_mode`                           | band per minute x `runtime_s` / 60: a low and a high (DLG-001)                                  |
| Speaking characters                 | `dramakit data show family speaker_limits`: the first row whose `up_to_s` covers the runtime                    | a count (DLG-002)                                                                               |
| Script words, action lines included | `dramakit rates show script.produced_shorts` and `script.fixtures_300s`: the widest `band`; wordless, see below | band per minute x `runtime_s` / 60, rounded inward: a low and a high (TIM-009)                  |
| Words one lip-sync clip carries     | `dramakit rates show lipsync.words_per_15s`                                                                     | band x clip seconds / 15 (DLG-008)                                                              |
| Seconds a voiced line takes         | `dramakit rates show tempo.eleven_v3`                                                                           | words / words per second                                                                        |
| Beats that dialogue may carry alone | `dramakit data show family dialogue_only_share`: the cell of the text mode                                      | the share of beats whose `carried_by` is `dialogue` (SCR-027)                                   |
| Hook deadline                       | `dramakit data show family hook_deadline`: seconds, a share of the runtime, or the earlier of the two           | a question, an image or a conflict moves by then (SCR-011 reads the hook beat in `drama-story`) |
| Exposition stage                    | `dramakit data show template <structure_template>`: the `exposition:` line                                      | the beat whose `function` is that stage starts by the high share x `runtime_s` (SCR-014)        |

A wordless piece reads `dramakit rates show script.wordless_band` instead: a `value` and a `band`, already widened by the spread of the produced shorts, which TIM-009 takes through the same arithmetic as above. That band sits well under the spoken one, so count before drafting.

What the rows rest on, in the doctrine of the source:

- The spoken-word budget is the main budget and the only number checked on the spoken text. It counts the characters' lines and the voice-over together.
- It is spread over the beats in proportion to their seconds, and the first beat usually takes the least because the hook leans on the image. The spread is a guide, not a second threshold: when the two disagree, stretch the spread to fit the budget. A later beat may carry no line once the budget is used, and a shorter piece has fewer beats, not fewer words per beat.
- The top of the band is a ceiling. The picture of a generated piece carries part of the meaning, so speech at the pace of ordinary narration is an article read aloud and the picture stops working.
- The bottom of the band is a floor, not a style. The picture is generated and drifts between shots, and without words a viewer does not hold even what is built into it. One or two lines a minute is a silent piece with a caption.
- The one exception is a piece ordered wordless (`brief.wordless` is true). It lifts every statement here about spoken words, and action and objects carry the story.
- One person in frame is no reason to stay silent. The person talks into a phone or a radio, to an animal, to someone who is not there or aloud, or a voice-over leads, the hero's or a narrator's. A piece with no acting figure carries the whole budget in voice-over.
- Before saving, count the spoken words again. Under the floor, add a speech channel or a line, never description.

## Counting spoken words

The planning count is the words under cue lines, parentheticals left out. This one-liner prints it for a script in the working folder:

```bash
awk '/^$/{s=0;next} s&&!/^\(/{print} /^[A-Z][-A-Z0-9 .()\047]*$/&&!/^(INT|EXT|I\/E)[. ]/{s=1}' script.fountain | wc -w
```

On the worked example it prints 31, and the `checked:` line of a DLG-001 finding gives the same count ("holds N spoken words"). The check is the arbiter: it counts a token only when it holds a letter or a digit. Pace = words x 60 / `runtime_s`, and `dramakit check` prints DLG-001 only when the pace leaves the band. `script.words` is another count: every blank-separated token of the whole file (title page, notes, boneyards, headings and a lone dash included), which is what `dramakit fountain lint --json` prints and what PKG-003 compares with the package. TIM-009 weighs a third count, the same tokens of the body alone, without the title page, notes and boneyards; its finding prints both (`the script body holds N words, the file M (script.words)`).

## Channels

Decide the channel of every line before writing it. The cue records the choice, and `drama-audio` fixes the delivery of each line starting from it.

| Channel          | In the script                                                                               | Costs and limits                                                                                           |
| ---------------- | ------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| On-screen line   | `CHARACTER`, no extension, the speaker is in the scene                                      | One lip-sync clip per line (SND-001, SND-002). The line stays within the words one clip carries (DLG-008). |
| Voice-over       | `CHARACTER (V.O.)`: a narrator, a spoken thought of the hero, a voice on a phone or a radio | No lip-sync. The seconds a line takes must fit the shot it lies on (TIM-007).                              |
| Off-screen voice | `CHARACTER (O.S.)`: a speaker in the place but out of frame                                 | Spoken over the picture; the speaker is not placed in the shot.                                            |
| None             | the beat has no cue                                                                         | Allowed in any beat once the budget is used; required everywhere when `brief.wordless` is true (DLG-013).  |

Speaking characters stay within the limit of the runtime (DLG-002). The best case is one person plus a voice or an environment that answers: the phone, the radio, an animal, a machine, the absent person.

## Lines that stand alone

Faces, clothes and small objects do not match from shot to shot, and that is how generation works. So the story rests on the words, and the picture adds to them.

- Every object the story rests on is named aloud: "Gran's ladle", never "this thing".
- Who is who to whom is said, not shown. One word, "sister" or "mum", in a line is a relation, not backstory.
- The emotional turn is an action plus a line. A micro-expression does not survive generation, so the turn never hangs on the face.
- A character is recognised by silhouette, one strong object or the colour of the clothes, not by the face. Each character gets one such mark in the text, and the text keeps it (`drama-bible` declares it as `silhouette_hook`).
- By the middle of the runtime the spoken words alone say who the hero is, what the hero wants and what stands in the way. The need is not spoken. If the middle passes with these unknown, the second half does not work (DLG-007).

```text
Weak:   The courier holds up the parcel. "Is this the thing?"
Strong: The courier holds up the parcel. "Is this Gran's ladle?"
```

In a `speech_first` piece the dialogue alone tells the story (DLG-011): read the dialogue lines in order with every action line covered, and the story must still arrive.

## The empty-line test

Remove the line. If nothing changes, the line was empty (DLG-005). The knife falls on greetings, "what is happening?", "I do not understand", "we need to talk", on a repeat of what the frame already shows, and on abstract phrases that work only with the picture. A flat phrase gets its noun back:

> Source: serial micro-drama prompt library of the same author: dialogue rules. English, quoted in part: the three pairs below and the two pairs under Active voice. Its "4-6 words per scene" is tuned to static images and is not used.

| Empty (needs the picture) | Filled (stands alone)        |
| ------------------------- | ---------------------------- |
| "Size twelve."            | "Wrong size. Not his boots." |
| "The mark."               | "Her scratch on the frame."  |
| "Not again."              | "Not the wolves. Not again." |

The deterministic part is DLG-004, which flags a dialogue block made only of stock lines, and DLG-003, which flags a phrase repeated word for word. A repetition that changes the meaning is allowed; the check only asks for the decision.

## Active voice

The hero makes things happen and does not undergo them. Turns come from the hero's choices (SCR-025 is judged on the beats by `drama-story`; the lines and action lines carry it out):

| Passive                    | Active                                    |
| -------------------------- | ----------------------------------------- |
| "Door swings open"         | "She forces the door"                     |
| "He appears"               | "He steps from shadow"                    |
| The parcel is handed over. | The courier puts the parcel on the table. |

The first two rows are quoted from the template above. The third is the plugin's own.

## Subtext and voices

Subtext (DLG-010): calm words over a tense action, or an object standing in for the feeling. The words say one thing and the hands another.

```text
The clerk asks about the weather and counts the cash a second time.
She hands back the umbrella, dry.
```

Voices (DLG-009): speakers differ in diction, rhythm and what they notice, not only in name. The test is to cover the cues: each line still belongs to one speaker.

```text
COURIER
Four stops left. Back by six.

OLD MAN
My wife kept the string in this drawer, the brown string, not the white.
```

The courier speaks in short counts and times. The old man circles an object. A piece with a single speaking voice passes DLG-009 trivially and says so.

## Long speech and the lip-sync hand-off

A speech longer than one lip-sync clip carries is written as voice-over, cut, or split across two lines. Two lines are two shots (SND-001). Do the arithmetic while writing:

1. Lines per beat: one clip per on-screen line, and a clip is no shorter than the window minimum, `dramakit data show profile seedance-2.5/clip_window`. A short beat holds few on-screen lines.
1. Words per line: `dramakit rates show lipsync.words_per_15s` scaled by the clip seconds. A voice-over line has no lip-sync limit but takes time, words / `tempo.eleven_v3` seconds, and the shot under it must be long enough.
1. Hand-off: the exact seconds, the shot of each line and the split into clips belong to `drama-shots`; delivery, audio tags and the narration records to `drama-audio`. The script only keeps each on-screen line short and marks a long speech as voice-over.

A later stage that needs different words returns to this skill with the line and the limit. It never edits `script.fountain`.

In the worked example Nell's message is 21 words. On screen it would need a lip-sync clip longer than its own beat, so it is voice-over; `references/worked-example.md` prints the seconds it takes.

## Sound as a dramatic tool

SND-007 asks for at least one beat carried by sound unless the text mode is `speech_first`. Sound is written in the action line as what is heard: "The oven timer rings." Music is not written in the script; `drama-audio` plans the cues and judges them (SND-008).

| Strategy                                                            | In a script                                                                |
| ------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| An event that strikes the eye and the ear together                  | A tray of glasses hits the tiles in a silent kitchen.                      |
| An event with no sound of its own, given a fitting off-screen sound | Snow settles on the sill while a train horn stretches the silence outside. |
| Sound that decides what happens next, a sound event                 | The oven timer rings, and the man who has stood still moves.               |

In the third kind the sound is the cause, so the `carried_by` of the beat is `sound`. A script whose every turning point rests on dialogue alone has a sound problem as well as a speech one (SCR-027, SND-007).

## Speakable lines

Derived from a research digest and UNTESTED on AI video: one speaker per shot, one thought per sentence, sentences of fifteen words or fewer, numbers, money, units and dates written as they are spoken ("twelve euros", not "EUR 12"), abbreviations spelled out ("Doctor", not "Dr."), and no phone numbers, postal codes or e-mail addresses in spoken text. The script writes plain words. Pauses and delivery tags are added by `drama-audio`, and the text carries no SSML break tags (SND-003).

## Sources

- Budgets, Lines that stand alone and the doctrine behind Active voice: the prompt section of the provenance line under Budgets.
- Pairs of The empty-line test and Active voice: the dialogue rules of the provenance line under The empty-line test.
- Sound strategies: Raskin, "Five Parameters for Story Design in the Short Fiction Film", P.O.V. No. 5, Aarhus University, March 1998 (the image and sound parameter), paraphrased from the research digest named in the provenance line below. The page of the paper returned HTTP 404 on 2026-10-25, so the three strategies are the digest's paraphrase and are UNTESTED against the paper. No measured effect of any sound strategy is known.
- Speakable lines: desk research of 2026-10-18 on story craft, a derived list.
- The sources disagree on the text mode. Raskin asks for the verbal layer at a minimum, the dialogue rules of the micro-drama prompt library for text that carries the story alone. The plugin leaves the choice to `brief.text_mode` and the script never settles it.

> Source: research digest on screenwriting of an earlier pipeline of the same author (a Russian text), the passage on the image and sound parameter, paraphrased into English 2026-10-25. Edits: the three sound strategies are the plugin's own paraphrase of the digest.
