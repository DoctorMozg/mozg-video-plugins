# Cutting and takes

<!-- toc:start -->

## Contents

- A shot is a take and a window
- Choosing, shot by shot
- Cutting on the bar
- A take synced to the song
- A take that ends on a picture
- A take that opens where the last one ended
- A take driven by a reference performance
- Far, middle and close in every scene
- Point of view
- A shot that fills a gap
- What the assembly does, and what stays for the hand
- Self-check

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## A shot is a take and a window

A generated shot asks the generator for a take and shows a window of it. With none of the fields below, the take is the shot: `planned_s` whole seconds, shown from its first frame, as before contract 0.2.

| Field           | On                                | Says                                                                                                           |
| --------------- | --------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| `take_s`        | a shot that makes its own request | the whole seconds asked of the generator, when they are more than the shot shows; absent, `planned_s`          |
| `in_s`, `out_s` | any generated shot                | the window of the take on screen; `planned_s` is then `out_s - in_s`, any length, fractions included           |
| `take_from`     | a shot that makes no request      | the shot whose take this one shows a window of; the shot carries no camera, action, cast or staging of its own |
| `song_sync`     | a take of a music video           | the take is generated against the song, so every window of it keeps one place on the song                      |

```text
s11  generated  take_s 10  song_sync true   in_s 0      out_s 1.935  planned_s 1.935
s12  generated                                                       planned_s 2
s13  generated  take_from s11               in_s 3.871  out_s 5.806  planned_s 1.935
```

Three rules hold the form, all errors that nothing waives: SHT-051 (a window lies inside its take and lasts `planned_s`), SHT-052 (`take_from` names a shot that makes its own request, and a reuse carries no prompt fields) and SHT-053 (the windows of a synced take keep their place on the song). SHT-001 holds the seconds asked of the generator, `take_s` or else `planned_s`, to whole seconds inside `dramakit data show profile <profile>/clip_window`; a reuse asks nothing. SHT-008, SHT-009 and SHT-028 read the size, movement and action of a reuse from its take, and the checks of a request skip it.

The generation plan asks for the take, so the price is the take's seconds, not the seconds shown. A 10 s take shown for 4 s costs 10 s: `falkit estimate --plan` (fal-media) prices the choice before anything runs.

## Choosing, shot by shot

No rule chooses; the writer does, shot by shot, from what the cut needs and what a second of the generator costs.

| The cut needs                                                          | The shot                                                     | Why                                                                                                                                                                                                                                                                                                                                                           |
| ---------------------------------------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| one beat, at a length the clip window allows                           | a plain shot                                                 | more seconds buy nothing                                                                                                                                                                                                                                                                                                                                      |
| a cut on a bar, a length no whole second gives                         | a trim: `take_s` the next whole second, the window inside it | a plain generated shot can only last whole seconds                                                                                                                                                                                                                                                                                                            |
| the clip without its first moments                                     | a trim that starts after them                                | a generator can spend the first second settling: on the one H3 lip-sync probe the mouth stayed shut for 1.5 s while the head turned to the camera (one clip, UNTESTED as a rate); not for a take whose lips are pinned to a voice file (`target_audio_url`), where the line starts at 0 s and a later `in_s` cuts its first word (one production, 2026-11-28) |
| one performance or action seen several times, with other shots between | one long take, then windows of it (`take_from`)              | one request gives one face, one costume and one light in every window; a synced take keeps the lips on the song in each of them                                                                                                                                                                                                                               |
| a moment hit to the frame on a generator that overruns                 | a trim                                                       | the H3 output can run longer than asked (`dramakit data show profile h3-max/clip_window`, evidence)                                                                                                                                                                                                                                                           |
| a hold shorter than the clip window, as a fast register asks           | a trim, or a window of a longer take                         | the band of `brief.register` reads the seconds shown (TIM-018, `references/timing-and-beats.md`, 'Key shots and holds by register'), and the take keeps its own length                                                                                                                                                                                        |

- **A window shows the take's camera.** A take is one set-up, so a window shows the size, angle and movement of the take, and its size counts as the take's. A take that moves through sizes (a push in) says so in its `camera.note`, and the windows are picked by their seconds along it.
- **A long take is one generation, with one risk.** A refused or failed take loses every window of it at once. A take that carries a face, or the first synced take of a piece, goes alone as a probe before the windows are planned around it.
- **A key shot makes its own take.** SHT-073 reads the size of a window as the size of its take, so a key shot that shows a window of the take of the shot beside it has that shot's size and is flagged (run of 2026-11-05 on a scratch copy); a key shot that holds longest in its scene is also the one a trim shortens last.
- **A plain shot stays the default.** Takes and windows are worth their cost where the cut is fast or hits the music; a calm scene of long holds needs none.

## Cutting on the bar

> Source: practitioner advice read 2026-10-31, not measurements: an r/editors thread on planning a music video for the edit (lr.eu.psf.lt/r/editors/comments/1f3a2o7), Fstoppers on coverage (fstoppers.com/education/key-making-epic-video-edits-175981), Videomaker on cutting to music (videomaker.com/article/c4/15659-trimming-music-for-time), Muzines on music-video editing (muzines.co.uk/articles/doing-the-video/12894), Larry Jordan on montage (nofilmschool.com/2014/09/larry-jordan-teaches-us-how-create-video-montage-set-music). The bar counts below are the plugin's own reading of them, UNTESTED.

The tempo is `brief.song.bpm`, as the user gives it, and `brief.song.beats_per_bar`, 4 when absent. One bar lasts `beats_per_bar × 60 / bpm` seconds, and bars are counted from the start of the first section that is not silent. A silent section (`silent: true`: padding before or after the song, a pickup before the first downbeat, the ring-out after the last hit) holds no bars: PKG-019 leaves it off the grid, and its cuts follow the picture and the seconds. PKG-019 warns when a section starts off that grid: the tempo or a section time is wrong, and either is the user's to correct. Without a tempo the cuts land on section borders and seconds, as `references/timing-and-beats.md`, 'A music video', describes.

- **Lengths in bars.** A verse holds two to four bars a shot, a chorus one or two, and a pre-chorus shortens toward the chorus; the bridge changes size, angle and light at once; an interlude cuts as often as its event asks; the outro holds its last image. The stages are the ones of `references/timing-and-beats.md`, 'A music video'.
- **Vary the length.** A cut on every beat soon reads as a machine. Hold the key moments of a performance and save the fastest run for the parts of the song that build.
- **Cut where the music or the action hits.** A bar is the grid, an accent in the music or a peak of a movement is the moment, and a cut lands on both when it can.
- **The sums are exact.** The shots of a section add up to the section, and the cut points fall at the section start plus whole bars. At 124 bpm in 4/4 a bar is 1.935 s, so a chorus from 32 s cuts at 32, 33.935, 35.871 and 37.806.

A plain generated shot lasts whole seconds, so a bar of 1.935 s is a trim (`take_s` 2, window 0 to 1.935) or a window of a longer take.

## A take synced to the song

`song_sync` asks the generator to move the singer with the song. The request carries a slice of the song file as its audio, written `@slice:<song file>:<from>:<to>` and cut by fal-media just before the run. Only an endpoint with a target audio field takes the song (`dramakit data show profile <profile>/request`, `target_audio`). On `h3-max` the export sends it to text-to-video, the one such endpoint it writes; reference-to-video has none, and `seedance-2.5` none at all.

The slice starts at the anchor: the second of the song where the take's own shot starts, minus its `in_s`. Every window of the take keeps the anchor, so a window that shows the take from `in_s` sits at song second anchor + `in_s`, and nowhere else.

```text
anchor 32.0 (s11 starts at 32.0 with in_s 0), take 10 s, slice 32.0 to 42.0
s11  in_s 0      starts at 32.0      kept
s13  in_s 3.871  starts at 35.871    kept
s15  in_s 7.0    starts at 38.0      SHT-053: it must play at 39 s to keep the song in time; the lips run ahead of the voice
```

- **A synced take carries no reference, or opens on a frame.** A plate of the location, of a character or of a prop, a continuation or a lip-sync voice sends a request to the reference endpoint, so SHT-053 stops a synced shot that has any (`sends the plate of harbour, and a request with references goes to an endpoint of h3-max that takes no song`, scratch music video, 2026-10-31). A synced shot with a `first_frame` goes to image-to-video with the frame and the slice, and the frame holds the plates (`references/inserts.md`, 'A face that speaks or sings'): the one sung probe was made this way. Without a frame, a location whose plate is drawn gives its plate to every shot in it, so the synced take plays in a location without one, and the singer is held by the anchor text alone, which no probe has measured (UNTESTED).
- **Silence gives nothing to follow.** A take whose slice lies wholly in silent sections asks the generator to move to silence. SHT-057 warns, and a reason keeps the take, such as a closed mouth before the song begins.
- **Skipping a settle keeps the sync.** A take whose first shot starts at 33.5 with `in_s` 1.5 has its anchor at 32.0: the slice begins 1.5 s before the shot, and the settling moments fall outside the window. An anchor before the start of the song, or a take that runs past its end, is an SHT-053 error.
- **One clip was judged.** Sung lip-sync was seen once, on one 768P clip judged by eye (the `fal-h3` skill of fal-media); the first synced take of a piece goes alone as a probe.
- **The slice is the user's audio.** A slice carries the singer's voice and goes up under the default consent of uploads (`fal-assets`), and no lyric is written anywhere (hard rules).
- **The song stays the sound.** The take's own soundtrack is the slice; the shot keeps `audio_content: none`, and the song plays from its stem.

## A take that ends on a picture

> Source: the H3 Max image-to-video takes of one film, judged by eye by its owner on 2026-11-01: 6 of 8 takes that opened on an approved first frame pulled out of their close-up within 1 to 3 s, and the 2 that held were a wide and a medium shot (n 8, no rate). That a last frame cures the pull-out is UNTESTED until a film runs it.

`last_frame` names the asset whose picture the take must end on; the request sends it as the end image (`end_image_url` on `h3-max@1` and `seedance-2.5@1`). It is optional and no check asks for one. Give one where a take must hold its framing, such as a close-up that opens on a first frame, or must land on a known picture. SHT-062 holds the form: the shot also has a first frame, its generator's request takes a last frame, and the picture is one of three, chosen shot by shot.

| Form        | The asset                                                                       | How it is drawn                                                                             |
| ----------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| `edit`      | kind `last frame`, `depends_on` the shot's own first frame first                | as an edit of that frame: its place, light, framing and people, with only the brief changed |
| `next shot` | the `first frame` of the next shot in play order, which joins this one by a cut | not drawn again: the next shot's own frame                                                  |
| `plates`    | kind `last frame`, `depends_on` the plates of the subjects in it                | like a first frame, from the plates                                                         |

- **A last frame closes one take.** No other shot names the same `last frame` asset, and the asset names no `subject_id`, like a first frame. An insert adds no time and has no next shot, so it ends on an `edit` or a `plates` frame.
- **The next shot must cut in.** A shot that continues from the clip before it (`continuous`) has no picture of its own to borrow. The shot that follows is the next one of the main line, so an insert between them does not stand in.
- **A synced or lip-sync shot ends with the lips at rest.** SHT-060 reads the brief of the last frame, whichever form it takes, for the phrases of an open mouth. Target audio together with an end image is UNTESTED: the first synced take with a last frame goes alone as a probe.
- **No form is measured better.** One H3 Max take of 5 s, in the next-shot form and without target audio, landed on its last-frame picture with no cut at a scene-change threshold of 0.25 (n 1, one film, 2026-11-01). On 140 judged H3 Max takes of 2 films (2026-11-19) the highest scene score of every one of the 30 passed takes was 0.083 or less and 19 of 110 redo takes scored over 0.25. The edit form, the drawn form, Seedance 2.5 and target audio together with an end image are UNTESTED, and so are which of the three holds a close-up best and whether an end image keeps the framing at all.

## A take that opens where the last one ended

`first_frame_source: take_end` opens a take on the frame where an earlier take ends, in place of a drawn `first frame`. The take is the shot that `continuity_from` names, else the generated shot before it on the main line of its scene; the frame is cut at the out point of that shot's window, so a reuse gives the frame of the take it plays. The request goes to image-to-video with `@frame:<request>:<seconds>` and waits for that take. Like any shot on a frame it sends no plate, and its prompt tells only the motion (`references/fields-and-export.md`, 'How a shot becomes a prompt'). A `first_frame` named beside it wins.

- **Use it where the next shot must start on the picture the last one reached**: the same set-up after a cut that hides a pause or a jump in time, or a shot that must pick up a state the earlier take showed (a coiled rope, a lit lamp) without drawing it again. It costs no frame picture, and the take starts from what was accepted rather than from what was planned.
- **Not where the camera changes.** The take opens with the camera of the earlier take's end, so a new size or angle has to come from a camera move inside the take, or from a drawn first frame. A cut to the same framing is a jump cut unless the action hides it.
- **Not for a continuous shot.** A take that opens on a picture continues no clip (SHT-056), and a continuous joint already carries the tail of the clip before it.
- **The first shot of a scene needs `continuity_from`.** With no generated shot before it in its scene, SHT-056 stops the package and the export names `first_frame_source`; a title, a still or footage gives no take to open on.
- **What fal-media does with it.** It cuts the frame once the earlier take has passed its own judge, refuses a near-black frame and offers the last bright one before it (H3 clips can end near black), and uploads it only after the user's yes, since an upload is public.

All of it is UNTESTED: no take has opened on the end of another yet. It is first tried on the second film, and whether a face held across two takes this way drifts less than one drawn twice is not known.

## A take driven by a reference performance

A motion-control take (a still driven by a reference video, `fal-media`, `fal-plan`, `references/motion-control.md`) is no continuation of a still in another pose. Measured once, with the orientation `video`: the take dropped the pose of the still, opened on the first pose of the reference, and the face and hair drifted from the still.

- **Plan a cut into it**, not a continuous joint from the shot before.
- **Or pick a reference whose first pose matches** the pose the still shows.
- UNTESTED: `elements`, and the orientation `image`; both may keep the pose or the face better.

## Far, middle and close in every scene

A scene of three shots or more shows its world from at least one far size (`extreme wide` or `wide`), one middle size (`medium`) and one close size (`medium close-up`, `close-up` or `extreme close-up`). Size is how far the viewer stands from what happens (`references/shot-reasoning.md`), adjacent sizes are poorly told apart and a cut that skips a step reads (`references/camera-language.md`, 'Size'), and a music video cuts from wide to close on the beat. This holds in every family; a scene of two shots keeps its contrast by the rule of neighbours.

Two scripted rules read it (`dramakit data show family coverage`). SHT-086 warns when a scene of three sized main-line shots has no far size or no close size, an insert over the scene counting as a close one; SHT-087 warns when two shots of a scene that are cut together keep their size, a step of the ladder from `extreme wide` to `extreme close-up` being the least a cut moves. The middle size is advice only: no check reads it. Both rules are craft defaults, so a narrative restriction wins over the mix, as in the truce of `references/shot-reasoning.md`, where no size closer than `wide` is taken on the enemy; waive the finding with that reason. A window of a take counts at its take's size, and a title or a shot with no size is not counted. Fix SHT-086 by changing the size of a shot you already have before adding a shot: the scene then keeps its length.

## Point of view

A `first-person` angle puts the viewer in a character's eyes. It earns its place where a beat turns on what someone sees: a discovery, an approach, a reveal, a look that changes the scene. Where "from inside the character" is needed it is more reliable than an `extreme close-up` (`references/camera-language.md`, 'Size'), and the intensity ladder of `references/shot-reasoning.md` sets how near the camera comes.

- **A point of view is read between two shots.** The looker looks, the next shot shows what is seen, and a third may show the reaction. Without the looker beside it, a first-person shot reads as a plain moving camera.
- **The frame shows the looker's body where it would be.** Hands on a wheel, a sleeve at the edge of the frame: they wear the look of the character (`looks`), and the action says whose eyes these are.
- **No source gives a rate.** In a music video the plugin suggests one first-person shot in each verse and each chorus where a look carries the story, as its own reasoning, UNTESTED; elsewhere it follows the beats. No check reads it.

## A shot that fills a gap

A cut take can keep less picture than its shot plans, or than the voice line over it runs (the Fill needs section of `dramakit view <package> audio` lists the seconds). A shot fills that gap, never a hold, a slow-down or a push-in of the last frame. Plan a generated shot right after the shot it follows and write `fills`: `after` (that shot), `kind` and `seconds` (the gap; `planned_s` is at least as long). `continue` opens on the last kept frame of `after` (`continuity_from` names it, `first_frame_source` is `take_end`); `cutback` opens on a picture of an earlier shot (`first_frame`, or `take_end` with `continuity_from` naming that shot). Several fills may follow one shot. The export writes `fills` on the request, so `falkit` prices and runs it as any take; an insert, a reuse or a footage shot cannot be a fill.

## What the assembly does, and what stays for the hand

The export lists every shot in timeline order. A shot that sets no window is still asked for a head and a tail around the seconds it plays (`handle_s` of the generator profile, 1 s each on the shipped ones, UNTESTED), so the take is longer than `planned_s` and the manifest gives the part to use as its window; the trim chooses the cut points inside the handles, and a shot never needs a hold or a zoom to reach its length. The assembly manifest gives a window as `in_s` and `out_s` of the take, and a reuse names its take with `take_from`; `dvr-manifest bind` gives a reuse the file of its take, and `dvr-conform` places the frames of each window. The whole take goes into the media pool, so a cut can still be moved by hand in Resolve: a window slides inside its take, and a shot lengthens into the seconds the take holds beyond it.

The continuity ledger (SHT-024 to SHT-026) does not read the two joints of a reuse: it judges what a shot declares, and a reuse declares no staging. The plan export joins a reuse through its window instead: each cut of the reuse is a `joins` entry on the request of the take it plays, at the in or out point of its window (`drama-package`, `references/exports.md`, 'The joints between takes'), so the cut-pair judge of `fal-media` compares the frames on both sides once both takes have passed their own judge. Its side of the joint names no `axis`, since the reuse has no staging, and the screen direction there is judged from the frames alone. That judge has not yet run on a reuse (UNTESTED). A continuous shot cannot follow a reuse: the plan export refuses it (`has no generated clip before this shot to take the end of`), so the joint after a reuse is a cut.

A hand slip of a synced window by some seconds also moves it by those seconds on the timeline, or the lips leave the voice. A change worth keeping goes back into the package (`in_s`, `out_s`, `planned_s`) and the export runs again, so the package stays the record of the cut.

The ledger proposes such changes before the cut. `dramakit takes fit <package> --ledger <file>` (`<file>` is the export of `falkit ledger export`) reads the stretches of each kept take that may be cut (`usable`, from the judge's scan or the user's choice) and places each window inside them, keeping its `planned_s` and staying within the seconds asked of the take. A window synced to the song, to the sound under it or to a lip-sync line never moves, and neither does one an insert hangs on; an insert is proposed at the nearest impact onset in the window of its anchor. A window with no room says so (`no_room`: a longer take would be a new request). `dramakit takes observe` holds the frame at each out point against the shot, and its proposal for the next shot is a new `start_state` or a carried sentence, or a retake of this one. Every proposal waits for the user's yes and is then an edit of this skill's fields and a new export (`drama-package`, `references/gate-and-run.md`, 'When the takes come back'). Neither has run on a film yet (UNTESTED).

## Self-check

- Is every `take_s` whole and inside the clip window, and every window inside its take, `planned_s` equal to `out_s - in_s`?
- Does every `take_from` name a shot that makes its own request, and does the reuse carry no camera, action, cast or staging of its own?
- Does every window of a synced take start at the anchor plus its `in_s`, the anchor at or after 0 and the take ending inside the song?
- With a tempo, are the section starts on the bar grid (PKG-019 quiet), and do the cuts of a fast section fall on whole bars?
- Does each scene of three shots or more show a far, a middle and a close size, or is the reason named?
- Does each key shot have a size neither neighbour has and the longest hold of its scene, and with a register, does every window last inside its band?
- In a music video, does each verse and chorus have a first-person shot where a look carries the story, or is the reason named?
- Was the cost of each long take read in `falkit estimate --plan` against the windows it serves?
- Does each close-up on a first frame that must hold its framing have a last frame, or is it left to run on its own, and does no synced shot end with the mouth open?
- Does each shot on `take_end` keep the camera of the take it opens on, and does the first shot of a scene that uses it name its take in `continuity_from`?
