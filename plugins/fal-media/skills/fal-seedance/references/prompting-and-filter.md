# Prompting Seedance 2.5 and the content filter

<!-- toc:start -->

## Contents

- The shape of a prompt
- Timing and beats
- Camera
- Speech
- Cuts inside one clip
- What to keep out of a prompt
- When one take misses
- The content filter
- Sources

<!-- toc:end -->

## The shape of a prompt

fal's prompting guide (published 2026-08-07, read 2026-10-25) writes a prompt like a short production note: what happens, when, what each reference controls, what stays unchanged, where the shot ends. Its template has nine parts, and "not every time": a two-second action needs no timeline.

| Part            | Holds                                                                         |
| --------------- | ----------------------------------------------------------------------------- |
| Format          | duration, ratio, single take or cuts, real-time or another speed              |
| Reference roles | per token: what it controls only, and what is not to be copied                |
| Starting state  | who and what stands where, what is held, where the camera is                  |
| Timeline        | consecutive stages, each begins from the result of the one before             |
| Camera          | path, place of the subject in the frame, when the move starts and stops       |
| Continuity      | identity, objects, direction, clothing, state that must not change            |
| Audio           | dialogue, room tone, contact sounds, music or silence                         |
| Ending state    | exact position of subjects and camera in the last frame                       |
| Constraints     | cuts, slow motion, repetition, extra objects, text, logos, unwanted transfers |

The prompt of `s02` in `references/references-and-continuation.md` is a short one built this way, with no people in it. Language: English by default. An earlier pipeline's 2.5 contract says no word count and no prompt language has an experimentally established optimum, so no length target is given here; the word-count figures of its Seedance 2.0 profile do not apply.

## Timing and beats

- A time block reads `0-3 seconds: ...`; blocks run one after another without overlap. "A timestamp gives an event its share of the running time rather than marking a frame-accurate cut" (fal's landing page, 2026-10-25). Timestamps help when several events share one shot and their order matters; a simple action stays simple.
- BytePlus advice, quoted on fal's landing page: write a multi-beat shot as consecutive stages, one primary change each, and name what is on screen when each stage ends. The last stage settles what already moves; nothing new starts there.
- **A beat costs at least 4 s.** An earlier pipeline's long-shot rule for Seedance 2.5: no less than 4 s per causal beat, so 10 s carries at most two beats, 20 s five, 30 s seven. In its runs the model often spent a whole 4 s on an action assigned 1 to 2 s, and emphatic timestamps did not fix it. fal agrees that the 30 s setting adds time, not events: with one small movement the extra seconds turn into waiting or repetition.
- The shortest request is `"4"`, so a static shot of 3 s is a 4 s request.
- Causes come before reactions: contact, then movement, then sound, then reaction. A hidden subject needs the duration it stays hidden and the details that must return unchanged (fal's guide). Fluid, cloth and smoke need the direction of force and the state left behind.

## Camera

An earlier pipeline's grammar for 2.5: size, then angle, then movement. Vendor terms: extreme wide shot, wide shot, medium shot, medium close-up, close-up; low angle, overhead shot, first-person perspective; push in, pull out, pan, track, follow, orbit, dive, pull back, tilt up, handheld shake; one-shot, dolly zoom, aerial perspective, FPV, bullet time, speed ramp. Any other term is written as the term plus what is visible. In image-to-video the first image fixes the opening size and angle, so they are not declared again. fal adds that a camera position is described inside the frame and each move tied to an event the model can see; "dynamic" says nothing.

Measured, image-to-video, 480p, 5 s, sound off, on a static people-free street plate (earlier pipeline camera probes, 2026-08-20). One clip per move unless stated. Behaviour with moving subjects is UNTESTED.

| Wording in the prompt                                                  | Measured over the clip                                                    |
| ---------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| `locked camera`, `no camera movement`, or a locked-off tripod sentence | held in 4 of 4 clips for each wording; largest drift 1.3 px, 2.7% zoom    |
| no camera line at all                                                  | drifted in 2 of 4 clips (an 8% push; a 49 px slide)                       |
| `push in` alone                                                        | zoom +24%                                                                 |
| `push in` plus a sentence on what the move passes                      | zoom +81% (+56% in the 1080p clip)                                        |
| `aggressive rapid push in`, `violently`                                | zoom +164%, up to 37 degrees of rotation, the street smeared and invented |
| `pull out` plus a sentence                                             | zoom -30%                                                                 |
| `track right` plus a sentence                                          | 293 px sideways but also 29 degrees of rotation                           |
| `pan right` plus a sentence                                            | 58 px, 7% of the frame width                                              |
| `tilt up` plus a sentence                                              | 118 px, 24% of the frame height                                           |

An earlier pipeline's reading: a move whose end state is named travels far, a bare direction under-travels, an intensifier breaks the shot, and 1080p obeys the same words as 480p. A camera that must stay still is written as a positive phrase (`locked camera`); the negative form held as well, and silence did not.

## Speech

- Dialogue goes in straight double quotes. That is the trigger for lip-synced speech (fal's guide). Give each line a start and an end time, put the speaker's silence around it ("she stops speaking, then turns the lid"), and with more than one face say who speaks and who keeps the mouth closed ("Her mouth moves only during her own lines").
- What a line costs in seconds is unsettled. The dramaturgy plugin carries 16 to 20 English words per 15 s as a lip-sync budget (`data/rates/en.json`, row `lipsync.words_per_15s`, kind theory: a rule of thumb, not a measurement), scaled by clip length, which is about 4 to 5 words in 4 s and 8 to 10 in 8 s. Desk research of 2026-08-25 traces the figure to one Seedance 2.0 community pack (confidence low to medium) and gives Russian 10 to 15 words per 15 s, with Russian lip-sync the weakest of its list. Spoken English from an ElevenLabs voice runs near 2.6 words per second (row `tempo.eleven_v3`, 14 lines, range 1.8 to 4.2; not Seedance), so the budget is about half a natural pace. Time the take with `ffprobe`. If the reaction to a line is a beat of its own, line and reaction need at least 8 s.
- Languages fal names: Chinese, English, Spanish, Indonesian, Malay, Thai, Arabic, Portuguese, Vietnamese, Japanese, Korean. Russian is not on the list: UNTESTED, and the user is told before a Russian line is planned.
- A voice that must stay the same across clips is a recorded line in `audio_urls`, named `@Audio1` (`references/references-and-continuation.md`).
- The shot then carries its speech inside the clip. A `voice` stem laid over it in Resolve would double the voice, so a shot has one or the other. A shot meant for a stem is written with no quoted line and no `@Audio1`.
- No speech: no quotes, and say what the sound is. fal's landing page says 2.5 keeps stray subtitles and unwanted music out; BytePlus advice, second-hand through an earlier pipeline's report, documents negatives for exactly these ("no subtitles", "no BGM").

## Cuts inside one clip

An earlier pipeline allows an internal cut only in a 13 to 30 s shot, at a planned boundary between beats, never inside a beat, with the size and angle declared again after the cut. A cut costs identity: only `@ImageN` references persist across it. Measured on 2026-08-30 (480p, 30 s, prop plates, scene detector at 0.28, one clip each): three 10 s shots gave both requested cuts; six 5 s shots gave all five in a run that reused three plates and three of five in a run with six distinct plates. Cuts asked for are not cuts guaranteed.

## What to keep out of a prompt

- Intensifiers on camera moves, and vague roles such as "use `@Video1` as a reference": name the motion and list what stays behind (fal's guide).
- Words that restate what a reference already supplies. A precise reference displaces description; the prompt names the token as the source (an earlier pipeline, quoting the vendor).
- A retelling of the previous clip inside a continuation prompt: say what has finished, what stays fixed and the first new action.
- A promise of frame accuracy from a timestamp.
- Unwanted things named by negation, apart from the camera and the documented sound negatives above. State the wanted state instead.
- The name or likeness of a real person (hard rule), and any alias, misspelling or other wording invented to get past the filter. An earlier pipeline's contract: no verified banned-word list exists for 2.5, so follow the provider's policy without such text.

## When one take misses

Change one thing and run again (fal's workflows guide). Say what the change was in the reply. Do not resend an unchanged body: the guard denies an identical call in flight, and a finished identical call is a paid duplicate. A seed does not repeat a take (`references/endpoints-and-parameters.md`).

## The content filter

Seedance 2.5 on fal can refuse a request because its references "may contain likenesses of real people or other private information". The behaviour has changed with time, so each line below is a dated fact and not a rule.

| Date          | Source                                     | What happened                                                                                                                                                                                                                                                                                                                                                 |
| ------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| by 2026-08-26 | an earlier pipeline's two 300 s runs       | photoreal plates: faces refused, 2 of 66 clips delivered. Probes the same day: stylised plates did not open the filter, which sits on the human figure; adult faces were refused too                                                                                                                                                                          |
| 2026-08-30    | earlier pipeline refusal-rate probe        | six people-free machinery plates refused in every set that held one particular plate; 10 of 10 refusals arrived at the result call, none at submit                                                                                                                                                                                                            |
| 2026-08-30    | earlier pipeline re-read of stored results | 4 of 8 jobs whose status read `Completed` answered `get_job_result` with HTTP 422                                                                                                                                                                                                                                                                             |
| 2026-10-04    | earlier pipeline, 13 requests, 480p, 4 s   | 43 plates, among them all 28 current human-figure plates, 8 earlier human plates and the six machinery plates: 13 of 13 delivered, 9 requests to the default endpoint and 4 to `us/`. Two bodies refused on 08-30 delivered when replayed field for field. Default endpoint: 0 refusals in 87 plate-sends, so under about 3.4% per plate (95%, rule of three) |

- A refusal reads `content_policy_violation` on `body.image_urls`. In an earlier pipeline's runs it arrived at `get_job_result` as HTTP 422 after the status had read `Completed`; fal's queue page also lets a failed request end as `COMPLETED` with `error_type` in the body. `falkit` files either shape as `refused`, and `falkit fetch` of such a call exits 3. A request that holds one refused plate is refused whole: the refusal points at the whole image list.
- Today's behaviour is unknown. The first shot with a figure goes in the probe layer of the plan, so a refusal shows before the rest is paid for, and a shot with a figure is a leaf that no other request refers to (`fal-plan`).
- **Report a refusal as it stands**: request id, endpoint, the message as data, which references the request held, and the state in `falkit ledger show`. Whether fal bills a refused request is UNTESTED; a refusal at the result call keeps its reservation until the user settles it (`references/endpoints-and-parameters.md`, 'Price').
- The options belong to the user: drop the shot, replace it with a shot without a figure, use footage, or run an identical body again later as a new paid take (the filter has changed before). Rewording the prompt, cropping or editing a plate, swapping a reference to find what passes, or sending the same body to another instance are all ways around the verdict, and none is done. The `us/` instance an earlier pipeline tried is not in the plugin's data and the guard denies it.

## Sources

fal's prompting guide (2026-08-07), workflows guide (2026-08-12), prompt examples (2026-08-12), Seedance 2.5 versus 2.0 (2026-08-18) and the landing page fal.ai/seedance-2.5 ("Last updated: October 20, 2026"), all read on 2026-10-25. An earlier pipeline as of 2026-10-06: its Seedance 2.5 profile (camera grammar, long shots, source and timing), its camera and multishot probes, its report of 2026-10-04 and desk research of 2026-08-25 on Seedance 2.5 reference assets. That pipeline's runs (2026-08-26). Dramaturgy `data/rates/en.json`. Guard behaviour from scratch runs of `hooks/guard.py` on 2026-10-25.
