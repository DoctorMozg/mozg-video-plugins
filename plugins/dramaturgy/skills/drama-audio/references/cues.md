# Cues

<!-- toc:start -->

## Contents

- A cue and its fields
- What the export makes of a cue
- Cues the export drops
- Beds
- Sync sound of an event
- Sound across a cut
- The series library
- Writing the intent
- Silence
- Sound as drama
- Music
- Footage and supplied sound
- Ducking
- Sources

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## A cue and its fields

`audio_cues` holds every sound that is not a voiced line: a sound event, a bed of place sound, music, a planned quiet. The shots name their own sound in `audio_content`, which `drama-shots` writes, except `sync_sfx` and `event_s` (below).

```json
{
  "id": "cue_timer",
  "kind": "sfx",
  "shot_id": "s03",
  "intent": "a kitchen timer rings twice, loud in the quiet room",
  "intensity": 3,
  "duck_priority": 2,
  "source": "generate"
}
```

| Field           | Holds                                                                                                                                           |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`            | a stable id                                                                                                                                     |
| `kind`          | `sfx` (an event), `ambience` (a bed of place sound), `music`, `silence` (a quiet)                                                               |
| `shot_id`       | the shot the cue sits on; or                                                                                                                    |
| `range_s`       | `start_s` and `end_s` in seconds of the whole piece; one of the two is required, except on a bed                                                |
| `bed`           | the location whose ambience bed the cue is, in place of `shot_id` and `range_s` (below)                                                         |
| `intent`        | what is heard, one sentence (below)                                                                                                             |
| `intensity`     | a whole number from 0 to 3                                                                                                                      |
| `duck_priority` | a whole number from 0, the higher on top: a bed 1, a hit 2 (below)                                                                              |
| `source`        | `generate`, `user` or `library`; always written (below)                                                                                         |
| `file`          | the local file of a `user` or `library` cue, relative to the folder of the package file (`../Refs/clink.wav` for a file in `Refs/` of the film) |

`source` is optional in the contract, and the export reads a missing one by kind: a `music` cue without it is dropped, and SND-010 says so; an `sfx` or `ambience` cue without it is read as `generate`. Writing it on every cue keeps the plan from resting on that reading.

A cue that names a shot and a range keeps the range inside the window of the shot (TIM-014): `range_s` counts seconds of the whole piece, and a range outside the window makes the export drop the link to the shot and place the cue by the range alone.

A cue from the user or the library names the sound in `file`, and the exporter writes that file, its sha256 and `status: ok` on the stem. SND-011 warns when such a cue names no file, since its stem would plan a sound that nobody supplies; the one exception is the `user` music cue that plays the recorded song of a music video (below). PKG-017 is an error and is never waived: `file` on a cue whose source is `generate`, and, under `check --files`, a file that is not there. `package seal` hashes the cue files with the rest and refuses a package whose cue file is missing, and an export with a missing file stops with one problem for each, exit 1.

## What the export makes of a cue

Read from a dry export of a copy of a contract example (`references/worked-example.md`). The generation plan is what fal is asked for; the manifest is what Resolve is given.

| Cue                                                                         | In the generation plan                                                                                                           | In the manifest                                                               |
| --------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| `music`, `generate`                                                         | one request to `elevenlabs/music/v2.5`; length from `range_s`, or `planned_s` of the shot; `force_instrumental` true; priority 2 | a planned music stem with `duration_s`, `duck_priority`, `note`               |
| `music`, `user` or `library`                                                | none: the notice says the sound comes from the user or the library, so no request is made                                        | a stem with `file`, `sha256` and status ok; without a file, a planned one     |
| `sfx` or `ambience`, `generate`, on a shot written `ambience` or `sync_sfx` | none of its own: the intent becomes the Audio sentence of that shot's video request                                              | none                                                                          |
| `ambience` with `bed`, `generate`                                           | one `sound` request (below), after the music                                                                                     | an `ambience` stem with `bed_for`, and `lead_s` and `tail_s` where they apply |
| `ambience` with `bed`, `user` or `library`                                  | none                                                                                                                             | a stem with the `file` as for music, with `bed_for`, `lead_s` and `tail_s`    |
| `sfx` or `ambience`, `user` or `library`                                    | none                                                                                                                             | a stem as for music; without a file, a planned one noted with its source      |
| `silence`                                                                   | none: a silence cue asks the mix for quiet, and there is nothing to make                                                         | none                                                                          |

A generated cue on an `ambience` shot reaches the video model like this, and the default is the natural ambience of the setting when no cue sits on the shot:

```text
Audio: a kitchen timer rings twice, loud in the quiet room, no music.
```

Music needs `brief.music_profile`: without it the export stops with a problem at `brief.music_profile` that says the plan cannot compose the music cue. `check --stage audio` is silent on it, and `check <package> --group package` on the whole package reports it as PKG-006 at `brief.music_profile`. The profile is a brief field, so a missing one goes back to `drama-brief`. A music cue runs from the lowest to the highest length that `dramakit data show profile eleven_music_v2.5/length_s` prints; a shorter cue stops the export the same way and is PKG-006 at `audio_cues[n]`:

```text
audio_cues[1]: the cue runs 2 s, and eleven_music_v2.5 composes 3 to 600 s
```

A stinger under the lowest length is an `sfx` from the library or the first seconds of a longer bed.

## Cues the export drops

SND-010 names a cue that the export would leave without a sound, before the export runs. The rule is a warning with `with_reason` as its override: the sound may be wanted and supplied some other way. Five cases:

1. A `music` cue with no `source`: no request composes it, and the stem it plans has no file.
1. A generated `sfx` or `ambience` on a shot written `audio_content: none`. The video request of that shot has no Audio sentence, and `generate_audio: false` where the generator has that switch. A generator without it (`h3-max@1`) still returns the take with sound of its own (70 of 70 takes of one audited run, 2026-11-02), and the cue is left out all the same.
1. A generated cue on a `speech_lipsync` shot, or on a footage shot. The Audio sentence of a lip-sync shot holds the voice and no other sound ("@Audio1 carries the voice of ...; Add no music."), and a footage shot has no video request at all.
1. A generated `sfx` or `ambience` with only a `range_s`: no shot carries it, and the plan makes none on its own.
1. A generated `sfx` or `ambience` on a shot written `ambience` whose `intent` is blank: the cue is carried and says nothing, so the video keeps the natural ambience of the setting.

The dry export prints a `left out` line for each cue it does not turn into a request of its own, and the line names the cause: no source, a shot without sound, a shot that no video carries, a sound that comes from the user or the library. The line of a cue that rides a shot written `ambience` says that the video makes the sound, and it says so for a blank intent too, so it is no proof that the sound is made. The remedy is one of four: write the sound as `library` or `user` with a `file` (someone supplies it, and a stem exists); ask `drama-shots` to write the shot `ambience`; move the cue to a shot that is; or delete the cue (a blank intent is written out). The proof is the sentence of every shot in the plan:

```bash
grep -o 'Audio: [^"]*' .mz/task/<task>/plan_r1.json
```

The intent of every generated `sfx` or `ambience` cue appears in one line of that output, and a shot written `none` has no line. A generated music cue is a request of its own and is read in the plan under `elevenlabs/music/v2.5`.

## Beds

A place heard under every scene set there is one `ambience` cue with `bed` set to the location id, and no `shot_id` or `range_s`:

```json
{"id": "bed_harbour", "kind": "ambience", "bed": "harbour", "intent": "gulls and lapping water", "duck_priority": 1, "source": "generate"}
```

The export lays it under every scene of that location (`bed_for` on its stem, by scene id), once for each run of the location's shots on the cut, and a later run goes on in the file where the run before stopped (the `bed_for` description in the assembly-manifest contract). A bed rides no shot, and SND-010 lets it through. SND-015 is an error until the bed names a location the package declares, is the only bed of that location and names its `source`. A bed with a `shot_id` or a `range_s` stops the manifest, and the plan too when the bed is generated ("a bed plays under every scene of its location, so it takes no shot_id or range_s"), and so does one whose location holds no scene ("no scene is at quay, so the bed has nowhere to play").

The user chooses the source of each bed:

| `source`            | The bed                                                                                                                                                                                                                          |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `user` or `library` | the file named in `file`, on a stem with `status: ok`; no request                                                                                                                                                                |
| `generate`          | one paid `sound` request of its own to the endpoint of the bundled sound profile (`dramakit data show profile stable_audio_2.5`); its price is printed with the rest of the plan at the estimate (`fal-plan`), never quoted here |

A generated bed asks for the seconds it plays: the screen time of its location's shots on the cut, plus the lead and the tail of each run at a change of location (below), rounded up to a whole second. A bed longer than one call makes (`dramakit data show profile stable_audio_2.5/length_s`) stops the plan with a problem at `audio_cues[n].source` that names the other route: supply it as a file, with source `user` or `library`. The prompt is the place, its hour, the intent and a closing that keeps voices and music out (`stable_audio_2.5/bed_prompt`); whether the model keeps them out is UNTESTED:

```text
Fishing harbour, dawn. Gulls and lapping water. No voices, no music.
```

That prompt, with `seconds_total` 16, came from a dry export of a copy of the contract example `harbour-morning` with the bed above (2026-11-05), and `falkit plan check` passed the request. Room tone cut from the takes is not offered: a bed is a file or a generated sound.

## Sync sound of an event

A take that should carry the sound of an event on screen, in sync with it (a door slams, a rope slaps the planks), is a shot written `audio_content: sync_sfx` with `event_s`, the second into the take where the event sounds. This skill writes those two fields on a shot that `drama-shots` wrote `ambience`, and nothing else of the shot; a shot written `none` or `speech_lipsync` goes back to `drama-shots`. The cue of the event sits on that shot with `source: generate`, and its intent becomes the Audio sentence of the take; without a cue the sentence asks for "the sound of the event on screen":

```text
Audio: the mooring rope slaps onto the wet planks, in sync with the picture at 2.5 s, no music.
```

Whether a generator lands the sound on that second is UNTESTED. The conform keeps the sound of a `sync_sfx` take, as of an `ambience` one. SND-016 is an error for an `event_s` outside the part of the take the shot shows, and for one on a shot not written `sync_sfx`:

```text
shots[1].event_s  error  SND-016  Shot s02 sets its event at 9 s of the take, outside the 0 to 4 s it shows, so the cut leaves the event out.
shots[2].event_s  error  SND-016  Shot s03 sets event_s but is written none, so no sound of an event is asked for at that second.
```

Once the takes are made and judged, `dramakit takes fit <package> --ledger <file>` holds each `event_s` against the nearest impact onset that the scan found in the part of the kept take the shot shows. An onset further away than the tolerance `dramakit takes fit --help` prints (UNTESTED; on the one kept pair that could be read, 2026-11-19, onset and `event_s` agreed to 0.000 s, so the tolerance was never exercised) is proposed as the new `event_s`; a take the scan did not look at reads `not_measured`, and a window with no onset `no_onset`:

```text
s03: event_s 1.02 to 1.42: the impact onset at 1.42 s of generated/s03.mp4 is 0.4 s late
```

The proposal goes to the takes gate with the others (`drama-package`, `references/gate-and-run.md`, 'When the takes come back'). An accepted one is an edit of `event_s` here and a new export.

## Sound across a cut

Sound runs past a cut on two kinds of stem only, by the seconds of the family (`dramakit data show family sound`, taste values, UNTESTED on a cut):

- A bed starts `bed_lead_s` before each run of its location's shots that the cut enters from another location, and ends `bed_tail_s` after each run it leaves for another: `lead_s` and `tail_s` on its stem, a J cut and an L cut. The start and the end of the piece are no change of location.
- A voice-over line that starts with its shot, where the shot opens a new scene and the shot before the cut holds no voice, starts `voice_over_lead_s` ahead of the cut (`lead_s` on its voice stem). The checks and `view audio` still hold the line to its own shot.

The limit: the sound of a take and a lip-sync voice keep to their cut. A lead on a lip-sync stem would put the words ahead of the lips, so no J or L cut is planned for speech said on camera, and a split edit of a take's own sound is a hand edit in Resolve. A music video keeps every stem on its cut, since its family's seconds are 0.

## The series library

On an episode of a series the bible's library may hold music, sounds, footage and graphics made once. Plan with them first, and make a new sound only for what the library lacks.

- A tune that returns is the library theme. A music cue names it with `library_id` and plays its file; it is never made again from a request. SND-018 names the first music cue made from a request while the library holds a theme and no cue plays it. Keep that cue only when the episode needs music the theme does not give, and say so when waiving it.
- A sting and a sound effect or ambience the library holds are named the same way. `dramakit series cast <package>` then fills the cue: source `library` and the file of the item. A kind that does not fit (an ambience named by an `sfx` cue) is SND-017's finding.
- The file has a length, and a cue plays it once. A `range_s`, or the shot a cue sits on, longer than the file leaves the end silent, and SND-017 reports it with both lengths. Shorten the cue, or make a longer file and record it in the library.
- A logo and a title template of the library are named by an overlay (`logo` with `position`, `size` and `fade`; `template` with the slots after the first). SND-017 holds the ids and the slots to the library; the first slot of a template takes the text of the overlay.

## Writing the intent

- An `sfx` or `ambience` intent is pasted into a video prompt, and a generated bed's into its sound prompt. It says what is heard, in plain words, and nothing about the mix: "the oven hums low under the room", not "oven hum, -12 dB". A bed's intent names the sound of the place, never a voice or music.
- A `music` intent completes the sentence "Instrumental music: ...". It names the role and the sound (instruments, pace, space), for example "a slow warm piano bed that stays under every voice". Without an `intent` the request is the mood of the brief and the intensity alone ("Mood: dry, tender. Intensity: 1 on a scale from 0 to 3."), a weak prompt that still exports.
- No intent names an artist, a band or a song, and no cue asks for words: `force_instrumental` is set on every music request, because words sung under a voice-over fight the narration (`dramakit data show profile eleven_music_v2.5/instrumental_switch`).
- `intensity` reaches only the music prompt; for other kinds it is carried for the mix. 0 is barely there and 3 is the loudest thing in the shot. What the music model does with the number is UNTESTED.
- Music is not deterministic: two or three takes are made and chosen by ear (`fal-assets`). Billing is per started minute, so one continuous bed costs less than five short ones; the price is shown by `fal-assets` before any call.

## Silence

A `silence` cue is a deliberate quiet. The manifest does not carry it, so Resolve never sees it, and the quiet has to exist in the other cues: a bed's `range_s` ends before it, a shot written `none` by `drama-shots` holds it, a line ends and nothing follows. The cue stays in the package as the record that the quiet is meant, which is what the judge reads (SND-008).

Pauses are budgeted from a research digest, derived and UNTESTED: a reply within 0 to 300 ms, a break inside a sentence of about 0.4 s, and at most one silence of 1 to 2 s in a shot. A second long silence in the same shot is a pacing finding for the gate message.

## Sound as drama

SND-008 asks that sound does dramatic work. Three strategies, paraphrased from a digest of Raskin (1998, "Five Parameters for Story Design in the Short Fiction Film", `P.O.V.` No. 5; the page was not reachable on 2026-10-25, so the strategies are UNTESTED against the paper):

| Strategy                                                            | A cue that does it                                                        |
| ------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| an event that strikes the eye and the ear together                  | the tray hits the tiles, in a silent kitchen                              |
| an event with no sound of its own, given a fitting sound off screen | snow settles on the sill while a train horn stretches the silence outside |
| a sound that decides what happens next                              | the oven timer rings, and the man who stood still moves                   |

For every beat with `carried_by` `sound`, name the cue that carries it: beat, seconds, cue id, strategy. A beat carried by sound with no cue in its seconds is a finding before the judge starts (SND-007 asks `drama-script` for at least one such beat unless `text_mode` is `speech_first`). A cue that nothing in the story needs is a bed, which is allowed, and is not counted as drama.

## Music

- One bed across the piece is the default for a piece up to a minute; a change of bed needs a story reason (a turn, the payoff) and a length of 3 s or more. A bed starts where the story starts to need it, not at 0 by habit.
- A bed sits under voice: the voice leads, so the intent says "stays under every voice" when a voice-over runs in its range.
- `duck_priority` is written on every music, `sfx` and `ambience` cue: a bed without one never dips, not even under a voice (below).
- A music video uses the user's track and none is generated (below).

## Footage and supplied sound

In footage mode there is no generated shot to carry an `sfx` or `ambience`, so a generated cue of those kinds is dropped as in the third case above. Sounds come from the user's clips, from `library` or from `user`, each such cue names its `file`, and its intent says what the file holds. Music is `user` or `library` unless the user asked for a generated bed and `brief.music_profile` is set.

A music video (`brief.family` `music-video`): the track is the user's own, never generated here, and no lyric is written, transcribed or paraphrased. The song and its sections are in `brief.song` (`file`, `length_s`, and `sections` of `name` and `start_s`), read from there and not retyped; a music video without it fails PKG-012 and goes back to `drama-brief`. The exporter writes the song as one music stem by itself. The cue plan is one `music` cue with `source: user` and a `range_s` from 0 to `runtime_s`, which carries the intent and the `duck_priority` of that stem and names no `file` (SND-011 exempts it); a file named on it would add a second stem beside the song. Any other cue with its own `file`, such as a sting, gets a stem of its own. Sound follows the sections: the shots stay silent (`audio_content` `none`, which `drama-shots` writes, so the clips add no sound under the song), and the cut points sit on the section boundaries, on bar lines where the tempo is known. Bars are `seconds x BPM / 240` (derived, UNTESTED); the BPM comes from the user or from `ffkit beats` of the ffmpeg-render plugin, which is not run here. No narration is written unless the user asked for spoken words.

Where the cuts land in a music video: on every section boundary of `brief.song.sections`, a stretch with no singing included. `drama-story` gives such a stretch (a solo, a break, a drop) the stage `interlude` and a beat with an event of its own, so its start and its end are cut points like the start of a verse, and the one `music` cue already covers it. The stage may stand between any two sections (`dramakit data show template song-map@1`), so the order of the sections is read from `brief.song.sections` and not from the list of stages. How fast the cuts run inside a section, led by the energy of the song, is the pacing of `drama-shots` and is not set here.

## Ducking

`duck_priority` is a whole number from 0, and the higher number is on top: a stem dips under every overlapping stem with a higher number and under an insert whose `insert_sound` is `own` or `duck`, and a cue without one never dips and lowers nothing (the description of the field in the production-package and assembly-manifest contracts). Write a bed 1 and a hit 2, so the bed dips under the hit; the contract examples do the same.

The voice needs no number from here. The export writes every voice stem one above the highest `duck_priority` of the package's cues, 1 when no cue has one, and a cue that makes no stem (a silence, a sound the video carries) counts too: with a bed 1 and a hit 2 each voice is 3, so music, beds and hits dip under a voice-over, and the voice dips only under an `own` or `duck` insert.

The sound a take carries on A1 is never lowered and lowers nothing: it is no stem. So speech said on camera does not duck the music, and only voice stems do. A lip-sync line is a voice stem the conform places as the sound of its clip; it carries the number too, and the number does nothing there: such a stem has no span of its own on the timeline, so it neither dips nor lowers a bed. Music under speech on camera stays low by its intent ("stays under every voice") and by the gain set in `resolve-audio`.

`dvr-prepare` (davinci-resolve) bakes a copy of each stem that dips, 8 dB down in its windows, and the conform plays the copy where its dips match the plan. The order is the contract's; the values on a film, under a voice and under an insert, are UNTESTED.

## Sources

- The export behaviour: dry `dramakit package export` runs of copies of a contract example and of the night-bakery worked example, with one cue changed in each run, read on 2026-10-29 (`references/worked-example.md`); the rules `dramakit rules show SND-010`, `SND-011`, `TIM-014` and `PKG-017` carry the same runs as evidence.
- Ducking: the `duck_priority` descriptions in the production-package and assembly-manifest schemas; the number of a voice stem is written by `dramakit package export`; the baked copy is the 0.10.0 entry of the davinci-resolve CHANGELOG.
- Music facts: `dramakit data show profile eleven_music_v2.5/length_s`, `instrumental_switch`; `fal-assets`, `references/speech-and-music.md` (billing, takes, the user's track).
- Beds, sync sound and leads: dry exports and audio-stage checks of copies of `harbour-morning`, one with a generated bed, one with `s02` written `sync_sfx` and one with its voice-over on the shot that opens the second scene, run on 2026-11-05; `dramakit data show profile stable_audio_2.5` and `family sound`; the `bed_for`, `lead_s` and `tail_s` descriptions in the assembly-manifest schema; the `takes fit` line is the one its tests pin on a copy of the contract example with `s03` written `sync_sfx`.
- Pause budget and bar arithmetic: a research digest on story craft of 2026-10-18, derived.
- Sound strategies: Raskin (1998), as `drama-script`, `references/speech-and-sound.md`, 'Sound as a dramatic tool', states them.
