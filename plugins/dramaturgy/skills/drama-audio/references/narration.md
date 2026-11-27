# Narration

<!-- toc:start -->

## Contents

- A line and its fields
- One segment per shot
- Voice-over or lip-sync
- Speakers and voices
- The two texts of a line
- Audio tags and pauses
- Lines a voice can say
- Lines for a lip-sync clip
- Silent shots and wordless pieces
- Sources

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## A line and its fields

`narration` holds one record per spoken line. This is a line of the worked example (`references/worked-example.md`):

```json
{
  "id": "line_nell_2",
  "shot_id": "s04",
  "scene_id": "sc2",
  "speaker_ref": "nell",
  "text": "I'm coming at six. Keep one warm for me.",
  "delivery_mode": "voice_over",
  "tts_text": "[warm] I'm coming at six. Keep one warm for me.",
  "est_duration_s": 3.5
}
```

| Field                 | Holds                                                                                                                                                                                                  | Read by                                                                                    |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------ |
| `id`                  | a stable id; a moved line keeps it, a new line gets a new one                                                                                                                                          | the speech request, the voice stem and the `@ref:` of a lip-sync reference                 |
| `shot_id`             | the one shot that carries the line                                                                                                                                                                     | SND-001 and the export; PKG-002, on the whole package                                      |
| `scene_id`            | the scene of that shot                                                                                                                                                                                 | PKG-002, on the whole package (the scene exists, not that it is the scene of the shot)     |
| `speaker_ref`         | a character of the cast, the narrator included; left out only in a footage package with no narrator (the line gets the default voice)                                                                  | CHR-001, SND-002, SND-013, the voice of the speech request                                 |
| `text`                | the words of the script line, nothing added                                                                                                                                                            | DLG-008, PKG-010, SND-014, the caption match; the speech request when `tts_text` is absent |
| `tts_text`            | the same words with 1 to 3 audio tags                                                                                                                                                                  | the speech request, SND-003, SND-004, TIM-007, TIM-008                                     |
| `delivery_mode`       | `voice_over` or `lip_sync`                                                                                                                                                                             | SND-002, the video request of a lip-sync shot, the `lip_sync` flag of the voice stem       |
| `measured_duration_s` | optional: seconds of the voiced file, written by `dramakit package measure-voice`; TIM-007 and TIM-006 use it in place of the estimate                                                                 | TIM-007, TIM-006                                                                           |
| `start_s`             | optional: seconds into the shot at which the line starts, from 0; absent, the line follows the one before it on its shot. The export writes it as `offset_s` of the stem and times the caption from it | export stems, captions                                                                     |
| `est_duration_s`      | seconds of sound, words over the rate of `references/timing.md`, to one decimal place                                                                                                                  | the stems, the lip-sync floor and cap, TIM-006, TIM-016, TIM-015 (it is held to the words) |

`check --stage audio` does not look for a dangling `shot_id` or `scene_id`. `dramakit check <package> --group package` on the whole package does (PKG-002), so it runs before the hand-over.

## One segment per shot

SND-001 is an error: a shot carries at most one voiced line. The export links a lip-sync line to its shot's video request through `shot_id`, and a second line has no place to go.

```text
narration[1].shot_id  error  SND-001  Shot s02 carries 2 voiced segments (line_nell_1, line_nell_2b)
    fix (creative): Keep one line on shot s02: merge the lines into one, or move the others to shots of their own.
```

An exchange of two speakers is two shots, one line each. When the shots are too few, the split is `drama-shots`' to make: hand back the shot id and the two lines. This skill edits no shot.

## Voice-over or lip-sync

| The line is spoken by                                          | In frame | `delivery_mode` | Shot `audio_content` |
| -------------------------------------------------------------- | -------- | --------------- | -------------------- |
| a visible character, the mouth moving                          | yes      | `lip_sync`      | `speech_lipsync`     |
| a narrator, a spoken thought of the hero                       | no       | `voice_over`    | `ambience` or `none` |
| a voice on a phone or a radio, a speaker out of frame (`O.S.`) | no       | `voice_over`    | `ambience` or `none` |

A character in frame who does not speak is no reason for a lip-sync line: the shot has a voice-over or no line at all.

A `lip_sync` line holds when all of these hold, and each is checked:

1. The speaker is placed in the shot: `speaker_ref` is in `shots[].characters` (SND-002, an error).
1. The shot is written `speech_lipsync` by `drama-shots` and the generator speaks (`dramakit data show profile seedance-2.5/speech_audio`, SHT-014).
1. The words fit the clip: `dramakit rates show lipsync.words_per_15s` scaled by `planned_s` over 15 (DLG-008).
1. The voice is long enough to be an audio reference: `dramakit data show profile seedance-2.5/audio_min_s`. TIM-016 flags a shorter lip-sync line, and the export refuses it (`references/timing.md`, 'Lip-sync floor, cap and budget').

A lip-sync line is generated first and handed to the video request as an audio reference. That the voice then drives the mouth is not shown by any vendor page or run (`dramakit data show profile seedance-2.5/audio_reference_lipsync`, evidence 3): UNTESTED, and the reason the gate message lists every lip-sync shot. The stem of such a line carries `lip_sync: true` and rides with its picture: `dvr-conform plan` lays no track for it, while any other voice stem over that shot blocks the plan (`voice_over_lipsync`). So the line is never also laid as a second voice.

`shots[].speech_ref` names the lip-sync line of its shot. The export never reads it. SHT-032 holds its shape (a lip-sync shot names a line, no other shot does, no line is named twice), SHT-042 holds that the line it names sits in that shot with `delivery_mode` `lip_sync` (an error at `shots[].speech_ref`; it needs the lines, so a run at `--stage shots` on a package without narration skips it), and PKG-002 holds that the id exists in the whole package. `drama-shots` owns the field. A `speech_ref` written before the line existed fixes the id: the line takes it. A lip-sync shot whose `speech_ref` names another id is handed back to `drama-shots` with the id of the line written here.

## Speakers and voices

The voice of a line is the `voice.voice_id` of its speaker. Each speaker has one voice, written by `drama-bible` with `profile` equal to `brief.voice_profile`. A narrator is a speaker like any other: a cast entry with a voice and no anchors (`speaker_ref: narrator`), so that every line of the piece gets the same voice. Two faults of the voice are refused by the export:

```text
characters[0].voice.voice_id: The baker speaks a narration line and has no voice_id
characters[0].voice.profile: Daniel is a voice of eleven_v2@1, and the brief names eleven_v3@1
```

CHR-015 is an error on both, at the bible stage and at the audio stage, and the export refuses them too (scratch copy of the worked example, 2026-10-29). A speaker with no voice, no `voice_id` or a voice of another profile goes back to `drama-bible`, which writes the `voice` of the cast.

A voice-over line with no `speaker_ref` is the opposite trap: the export refuses nothing. It takes the default voice of the profile (`dramakit data show profile eleven_v3/default_voice`, `Rachel`), whoever should speak. On a copy of the harbour example whose narrator has the voice Callum, the speech request carried Callum with the speaker named and Rachel without it (run of 2026-10-30). SND-013 warns for it in a package with a cast, and a lip-sync line with no speaker is SND-002's. So in a package with a cast every voiced line names its speaker, and the default voice is kept on purpose only with a waiver that says so. Only a footage package that declares no narrator leaves `speaker_ref` out: SND-013 has no cast to read there and is skipped, and the gate message names the default voice so that the user can ask for another.

`voice_id` is a preset name written as plain text (`dramakit data show profile eleven_v3/voice_field` lists the preset names). A raw ElevenLabs voice id is passed as written and is UNTESTED. One character keeps one voice for the whole piece.

## The two texts of a line

`text` is the line as the script has it, and `tts_text` is what the voice is given. The export sends `tts_text`, or `text` when `tts_text` is absent.

Before: `text` is retyped from memory and drifts from the script ("I'm coming at six, keep one warm"). After: `text` is the script line word for word, and every `text` is found in `script.fountain`:

```bash
grep -nF -- "I'm coming at six. Keep one warm for me." <film>/drama/script.fountain
```

`dramakit view <package> audio` prints `yes` or `NOT IN SCRIPT` in its `In script` column for every line and also joins a line the Fountain file wraps over several rows. SND-014 reads the same comparison and warns at the `text` of a line that is not found. Case, spacing and apostrophes are free; a word changed, a stop dropped, a tag inside `text`, two script lines joined or one long line cut in two are not, and the marks of emphasis in the script are part of its line. On a copy of `harbour-morning` whose line lost its last words, `check --stage audio` printed (run of 2026-10-30):

```text
narration[0].text  warning  SND-014  The text of the narration line 'narration_s01' is not a line that the script speaks, so the voice would say words the script does not hold.
```

A line that is not found goes back to `drama-script` or is retyped from the script, and this skill never edits `script.fountain`. A waiver stands only with the reason the words differ.

`tts_text` holds the same words with tags and pause marks. Outside brackets everything is spoken, so the words outside the tags are the words of `text`; the only differences are numbers, units and dates written as they are said ("five fifty-eight" for `5:58`) and the pause marks below.

## Audio tags and pauses

> Source: the narration-writing prompt of the production pipeline this plugin grew from, the part on audio tags and pauses. English, quoted in part: the tag vocabulary, the pause forms and the sentences marked as quotes below. Edits: every limit is the plugin's own row, not the prompt's figure.

The voice is `eleven_v3`, which is tag-driven: a bracketed audio tag is performed, not read. Two checks bind the text.

- SND-003, an error: `eleven_v3` takes no SSML break tags (`ssml_breaks` is `no` in `dramakit data show profile eleven_v3`). `<break time="1s"/>` is replaced by an ellipsis or a pause tag, and the check offers that fix as mechanical.
- SND-004, a warning: 1 to 3 tags (`tags_per_segment`). A tag is a bracket pair that holds a letter or a digit, so `[]` counts none and `[short pause]` counts one. The range is the doctrine of that prompt, "more destabilizes the take", and not a vendor figure; the vendor pages give no number.

```text
narration[1].tts_text  warning  SND-004  The voiced segment line_nell_2 carries 4 audio tags; eleven_v3 asks for 1 to 3
narration[1].tts_text  warning  SND-004  The voiced segment line_nell_2 carries 0 audio tags; eleven_v3 asks for 1 to 3
narration[1].tts_text  error    SND-003  The voice text of line_nell_2 holds 1 SSML break tag, the first <break time="1s"/>
```

What the prompt asks, in the order it matters:

1. Emotion lives in the wording first, because "tags direct the performance, they do not replace it": a flat sentence with `[sad]` in front stays flat.
1. A tag goes at the start of the line, and another one mid-line only when the delivery shifts. Match the tag to the voice (`characters[].voice.description`) and to the sentence: "a tag contradicting the wording ('[excited]' on a mournful line) degrades the take".
1. Never a stage direction as plain text: "everything outside brackets is spoken aloud".
1. Vocabulary to pick from. Delivery: `[whispers]`, `[sighs]`, `[exhales]`, `[excited]`, `[curious]`, `[sarcastic]`, `[mischievously]`, `[crying]`, `[laughs]`, `[chuckles]`. Emotional direction: `[happy]`, `[sad]`, `[angry]`, `[thoughtful]`, `[surprised]`, `[muttering]`. Pacing: `[short pause]`, `[long pause]`. Other states work when they are short, lowercase English words in brackets (`[warm]`, `[tired]`, `[quietly]`). Whether a tag outside this list is performed or spoken aloud is heard at the audition or at the first generation.
1. Pauses without SSML. A dash is a short neutral pause, an ellipsis a pause with weight and hesitation, `[short pause]` and `[long pause]` explicit beats, and one word in capitals is a strong emphasis, "sparingly".

The tone tag comes from two places: the beat the shot serves (`script.beats[].state_change`) and `brief.tone`. SND-009 is judged on exactly that pair (`references/judgement.md`).

## Lines a voice can say

SND-005 is judged by reading, with a person listening when the audition is run. The checklist is derived from a research digest and UNTESTED on this voice:

- One speaker per shot and one thought per sentence, about fifteen words a sentence at most.
- Numbers, money, units and dates are written as spoken ("twelve euros", not "EUR 12"); abbreviations are spelled out ("Doctor", not "Dr."); a phone number, a postal code or an e-mail address is not spoken text, because default text normalisation misreads them.
- A name the voice garbles is respelled in `tts_text` ("Nell" stays, "Siobhan" becomes "Shivawn"); `text` keeps the script's spelling.
- A line is a complete flowing sentence where the shot has the seconds: "segments shorter than ~250 characters generate less consistently" in the prompt, which adds that the mark yields to the shot and "a shorter segment beats filler". A lip-sync line or a 4 s shot is far under 250 characters, and the line is not padded for it.
- The line is read aloud at the planned pace before the gate. A person does this when the sound plan is long (`references/judgement.md`, 'The human listen').

## Lines for a lip-sync clip

The prompt asks for lines that map cleanly onto the mouth, and the SND-005 evidence repeats it: short phrases, one thought per breath, micro-pauses by punctuation, no tongue-twisters and no dense consonant clusters. Tone tags are preferred to sound-event tags (`[laughs]`, `[sighs]`, `[long pause]`), because "non-speech vocalizations add audio the character's lips cannot articulate".

The window is narrow at the shortest clip. For a 4 s shot the budget of DLG-008 and the floor of the audio reference leave one word count between them (`references/timing.md`, 'Lip-sync floor, cap and budget'). A line outside it goes back to `drama-script` with the limit, or to `drama-shots` with the seconds, and is not stretched with filler.

## Silent shots and wordless pieces

A shot with neither a spoken line in the script nor a voice-over the brief asks for has no segment: "an invented line for a silent shot is a defect, not a fallback". The same goes for a piece with `brief.wordless` true: `narration` stays `[]`, the key is still written, because `check --stage audio` stops with exit 2 on a missing key. A narration line with words in a wordless piece is a DLG-013 finding, and `dramakit view <package> audio` opens with `Wordless: yes` and no voiced line. The reverse is SND-012: a piece that is not wordless, whose script holds spoken words, with `narration` at `[]` voices nothing, and the rule warns once at `narration`. It reads whether any line exists, not whether each spoken line has one, so the map of step 3 stays the proof that every voiced script line landed on a shot. The sound of such a piece is cues (`references/cues.md`) and, at most, a title card (`references/overlays.md`).

## Sources

- Fields and checks: `dramakit rules show SND-001`, `SND-002`, `SND-003`, `SND-004`, `SND-005`, `SND-009`, `SND-012`, `SND-013`, `SND-014`; the contract `narration_line`; the exporter, probed on a copy of a contract example (`references/worked-example.md`).
- Tags, pauses, the silent-shot sentence and the lip-sync advice: the narration prompt named in the provenance line.
- The speakable-line list: a research digest on story craft of 2026-10-18, its part on speakable lines, a derived list; the 250-character note is the prompt's own rule and is not in ElevenLabs' current pages.
- The lip-sync premise: `dramakit data show profile seedance-2.5/audio_reference_lipsync`.
