# Fountain craft

<!-- toc:start -->

## Contents

- What the file holds
- What never goes in
- Action lines: what a camera records
- Tells for inner states
- Placement instead of camera words
- Time of day
- Cues, extensions and names
- Figures and text in the frame
- What the script does not spend words on
- A turn in every beat, a motif, a ring
- Before saving
- Sources

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## What the file holds

Plain Fountain, written to `<film>/drama/script.fountain` beside `package.json`. Four elements carry everything the later stages read.

| Element           | Written as                                        | Note                                                                                                                                                               |
| ----------------- | ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Scene heading     | `INT. BAKERY - NIGHT`                             | One per change of place or of time of day. The place it names is the `location_id` of its beat (`bakery`), as `drama-bible` declares it. Also a valid beat anchor. |
| Action            | A paragraph in the present tense                  | What a camera records and a microphone hears.                                                                                                                      |
| Cue with dialogue | `NELL (V.O.)` on its own line, the words under it | Capitals. One cue per speaker turn.                                                                                                                                |
| Parenthetical     | `(to the phone)`                                  | Only to say who is addressed. Delivery words belong to `drama-audio`.                                                                                              |

A title page, sections, synopses and transitions are left out. The package holds the title and the beats, the shot list holds the cuts, and every word of the file counts in `script.words`. A line of on-screen text is an action line: `A card reads: Open until nine.`

## What never goes in

Scene numbers, notes, boneyards, bracketed ids and timings stay out of the text: `#1#`, `[[a note]]`, `/* cut this */`, `[b1]`, `(8 s)`. The package holds ids, beats and durations. SCR-002 is an error that nothing waives, for generated and mixed briefs. In an independent run of 10 screenwriting skills every one leaked such metadata into script text (`dramakit rules show SCR-002`, evidence 1).

The lint finds those markups, not every phrasing. "This beat takes about eight seconds" passes the lint and still breaks the rule. Seconds belong to the beats and to `drama-shots`.

In footage mode SCR-002 is off, and an action line may name an inventory clip where the script points at footage (`A001_C003 opens on the old wall.`). It names the clip, never an in or out point: ranges belong to the shot list (`references/modes-and-families.md`).

## Action lines: what a camera records

- Present tense, concrete nouns and verbs, one subject doing one visible thing per sentence.
- A sentence a camera cannot record is not an action: a thought, a feeling, a memory, a piece of knowledge, an intention. `dramakit fountain lint` warns on them (SCR-003).
- An outcome is not an action ("he escapes", "she wins"). Write what is done whose result is the outcome, something a person could mime at once.
- Sound is written as what is heard, in the same paragraph: "The oven timer rings."
- The mute test (a research digest, UNTESTED): with the sound off, could a viewer see each sentence happen?

```text
Before: He feels guilty. CLOSE ON the empty chair.
After:  He sets two cups on the table, looks at the empty chair, and takes one cup back.
```

The lint warns on verbs of the mind (thinks, realizes, remembers, decides, wants), on a linking verb with a feeling (looks sad, feels guilty), on feeling adverbs and on a feeling after a preposition (with guilt). It cannot catch every phrasing, so the test stays the mute test.

## Tells for inner states

An inner state appears as a visible tell, written plainly (SCR-003):

| Never written | A tell a camera records                                           |
| ------------- | ----------------------------------------------------------------- |
| guilt         | He looks at the dented bumper, not at the owner.                  |
| nerves        | Her thumb works the edge of the ticket until the paper frays.     |
| lying         | He answers before the question ends, and his eyes go to the door. |
| exhaustion    | She sits on the bottom stair with her coat still buttoned.        |
| tenderness    | He turns the cup so the handle points to her.                     |
| dread         | The kettle whistles and nobody moves to lift it.                  |

A turn is an action plus a line. It never hangs on a face: a micro-expression does not survive generation.

## Placement instead of camera words

> Source: earlier pipeline of the same author: screenwriter prompt, a line of the visual meaning section. Russian, translated and back-translated 2026-10-25 (meaning held). Edits: the examples are the plugin's own; "director" becomes the shots stage.

The writer names no size, angle or movement; `drama-shots` derives them from what is placed and how. So bodies, objects and light are placed deliberately, and the placement carries the meaning (SCR-004 warns on camera terms such as close-up, wide shot, tracking shot, slow motion, and on a camera that pans, tilts or zooms).

| Meaning              | Write                                                                                         | Never write                     |
| -------------------- | --------------------------------------------------------------------------------------------- | ------------------------------- |
| Isolation, scale     | One man on a frozen lake; the far shore is a grey line.                                       | "Wide shot of a man on a lake." |
| Closeness            | A name stitched inside the collar, too small to read from the door.                           | "Close-up on the collar."       |
| Power, vulnerability | The clerk stays seated behind the high counter; the farmer stands below it, cap in his hands. | "Low angle on the clerk."       |
| Mystery, anonymity   | A woman stands against the lit window in a long coat; her face is dark.                       | "Silhouette shot."              |

A figure against the light stays recognisable by its silhouette, the mark the text gave it. A detail that cannot be seen from afar tells the shots stage that the shot is close.

## Time of day

> Source: earlier pipeline of the same author: screenwriter prompt, a line of the visual meaning section. Russian, translated and back-translated 2026-10-25. Edits: one wording fix ("unmasking"); "first paragraph" becomes "first heading".

If the action is somewhere the time of day is visible, one time is chosen for its meaning: dawn is a beginning and hope, noon is clarity and unmasking, dusk is transition and uncertainty, night is mystery and threat. It is named in the first heading and held to the end. A change of time of day is a change of scene, allowed only together with a real turn of the story, never for pretty light. What the time means is never explained; it works as a background. `drama-story` judged the choice on the beats (SCR-024); the heading `INT. BAKERY - NIGHT` carries it in the script. In footage mode a heading names a time of day only when the footage shows it; otherwise it holds the place alone.

## Cues, extensions and names

- The cue is the declared character's name in capitals, as the character list spells it. `THE BAKER` matches "The baker"; `NELLIE` does not match "Nell" (CHR-003 error), and a cue that matches no entry is CHR-001, an error. Both are rules of `drama-bible` that read the script, and neither runs at the script stage, so the writer compares the cues with the character list by hand (`references/checks.md`, 'Silent passes').
- Extensions: `(V.O.)` for a voice that is not in the frame (a narrator, a phone), `(O.S.)` for a speaker in the place but out of frame, none for a speaker on screen (`references/speech-and-sound.md`, 'Channels').
- Speech gets its own cue. The lint flags a quoted line inside an action paragraph (DLG-012), and unquoted speech marked by `I` or `you`, a question mark or a leading dash. Speech with none of these reads to it as an action line, so the writer reads for it.
- Names come from `drama-bible`. A name that a language model reaches for first is flagged there (CHR-008; `dramakit data list names` lists the name lists); the script uses only declared names.
- A real person, a brand or a living artist is named only when the claims or constraints of the brief allow it. Likeness notes are shown to the user as the profile row states them (`dramakit data show profile seedance-2.5/likeness_filter`) and never reworded. What any other entry of `brief.constraints` rules out stands nowhere in the text (SCR-037).

## Figures and text in the frame

- Figures: one moment keeps no more characters in frame than `dramakit data show profile seedance-2.5/characters_in_frame_max` allows. A crowd is one noun, never a list of named people.
- Text: a sign or a card the generator must draw legibly stays within `dramakit data show profile seedance-2.5/in_frame_text_max_words`. Longer text is an overlay added in post, planned by `drama-audio`, or goes into speech.

## What the script does not spend words on

> Source: earlier pipeline of the same author: screenwriter prompt, dramaturgy section, the list of what does not fit a short piece. Russian, translated and back-translated 2026-10-25 (meaning held). Edits: figures removed (the rows hold them); the right-hand column is added by the plugin.

| Does not fit a short piece                | What the script does                                                                                    |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| A subplot                                 | One want, one obstacle.                                                                                 |
| A ceremony of introduction                | The hero enters the frame already doing what gives the want away.                                       |
| More speakers than the limit              | One person plus a voice or an environment that answers (DLG-002).                                       |
| Backstory told in words                   | The past is the state of an object or a body. A spoken line of backstory costs a whole beat.            |
| A second change of place                  | Each change costs a beat.                                                                               |
| A shot that only shows where the story is | The place is the background of an action.                                                               |
| A slow ramp-up                            | The turn comes early; the deadline is in `dramakit data show family hook_deadline` and in the template. |

The test: if a beat can be cut and the story stays clear and whole, it was never a beat.

## A turn in every beat, a motif, a ring

> Source: earlier pipeline of the same author: screenwriter prompt, dramaturgy section, the lines on the turn inside a beat and on the ring. Russian, translated and back-translated 2026-10-25 (meaning held). Edits: figures removed (the turn inside a beat and the ring).
>
> Source: earlier pipeline of the same author: screenwriter prompt, the line on the motif. Russian, translated and back-translated 2026-10-25 (meaning held). Edits: figures removed (the motif).

- A beat is a small scene, not a frame. In each beat one thing changes: a position, a piece of knowledge, a decision or the balance of power. A beat that ends exactly as it began is a postcard.
- One motif, a recurring detail with a meaning beyond the plot, is named in the text (an object, and aloud when there is speech). It appears in the first beat, in a middle beat and in the last, where it means something else.
- The piece stands alone unless the user ordered an open ending: no cliffhanger, no hook for a sequel. The last paragraph makes the first read differently. It does not repeat the picture; it changes its meaning. This is a ring.
- `drama-story` judged these on the beats (SCR-022, SCR-023, SCR-033). The script carries them out. None of the judged rules of this skill reads the text for the motif or the turn in each beat, so the writer re-reads for them before the gate; `drama-review` reads the ending for the ring (SCR-022).

## Before saving

> Source: earlier pipeline of the same author: screenwriter prompt, two items of its self-check list. Russian, translated and back-translated 2026-10-25 (meaning held). Edits: the figures are replaced by the rows, the last three items are the plugin's own.

1. The spoken words are counted again with the one-liner or the check, never by eye (`references/speech-and-sound.md`, 'Counting spoken words'). Under the floor, a channel or a line is added, never description.
1. No line is empty, and by the middle of the runtime the spoken words alone say who the hero is, what the hero wants and what stands in the way.
1. No term of size, angle, movement or editing stands in the text, and the camera does nothing in it.
1. Every object the story rests on is named, and every cue is a declared character.
1. Every entry of `brief.constraints` is met: what it asks for stands in the scene of the beat that the constraint map of `story.md` names, and what it rules out stands in no heading, action line, cue or prop (SCR-037).
1. `dramakit fountain lint <film>/drama/script.fountain --mode <mode>` prints `no findings`. `dramakit fountain format <film>/drama/script.fountain` prints the plainest layout without notes and boneyards, which shows anything that should not be there.

In a wordless piece the first two items have no spoken words to count, and the fourth means that each such object stands in an action line.

## Sources

- Placement and time of day: the visual meaning section of the screenwriter prompt, provenance lines under those two headings.
- Does not fit, a turn in every beat, the ring: the dramaturgy section of the same prompt, provenance lines under those headings.
- Motif: the screenwriter prompt outside its sections. The self-check items: the same prompt, provenance line under Before saving.
- Tells for inner states, the before-and-after pair and the examples are the plugin's own. The mute test comes from desk research of 2026-10-18 on story craft, and the rule that action lines carry no inner states from desk research of the same day on camera language and prompt grammar (a synthesised list of things not to write in a script). Neither has a controlled test behind it, so both are UNTESTED.
