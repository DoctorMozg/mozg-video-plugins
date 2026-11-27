# Transition grammar

When to cut hard, when to design a transition, where it lands against the music and how long it runs. It serves any footage and genre; nothing here assumes a subject. The catalogue is `ffkit effects list`, the proposals are `ffkit transitions suggest`.

Marking: MEASURED means checked by this plugin on synthetic clips. PRACTICE means common editing advice, not measured by anyone here. Every frame count below is PRACTICE and UNTESTED, given at 30 fps.

## Frequency (PRACTICE)

- A hard cut is the default. Nothing is added to a cut unless the table below names a reason.
- At most one designed transition per section border, in practice 3 to 5 in 30 to 60 s. `suggest` allows one per `--seconds-per-transition` (default 10).
- Each loud effect (flash, whip, zoom punch, glitch, shake, chromatic split) at most 2 to 3 times in a reel; `suggest` stops at 3. Stacking two on one cut is avoided.
- One study of 35,000 template videos found about one transition in four seconds, but only among videos filtered to have several kinds, so it is no target. No study links transition rate to retention; blog figures that say so are UNVERIFIED.

## Decision table (synthesis of PRACTICE, not measured)

| Situation                                        | Default                                                            | Escalate to                                                         | Avoid                        |
| ------------------------------------------------ | ------------------------------------------------------------------ | ------------------------------------------------------------------- | ---------------------------- |
| Jump cut inside one continuous take (same place) | Hard cut, alternate the punch-in scale                             | J cut (voice leads the picture)                                     | Dissolve                     |
| Same subject, new place                          | Hard cut on the action; match cut if one fits                      | Whip (in the source, or `whip-left` / `whip-right`)                 | A slide or zoom on every cut |
| Time jump                                        | Hard cut plus a caption                                            | `dip-black` or `dissolve` on calm music; match cut on the same pose | A flash on a calm bed        |
| Energy build                                     | Cuts that shorten to the beat, then half-beat                      | `speed-ramp` into the drop                                          | A transition on every cut    |
| Drop after a build                               | Hard cut on the drop plus one `flash` or `zoom-punch`              | `shake` for 4 to 8 frames                                           | Stacked effects              |
| Reveal                                           | Hold, hard cut on the downbeat                                     | `zoom-punch` (pull in) or whip                                      | Slow dissolve                |
| Big brightness or colour change                  | `flash`                                                            | `dip-white` or `dip-black`                                          | Dissolve                     |
| Similar shots                                    | Hard cut or a short `dissolve`                                     | none                                                                | Whip, glitch                 |
| A parody of 1990s local TV                       | `card-flip`, `spin-away`, `ripple` or `venetian-blind` on the joke | a different one on each joint                                       | Any of them in a real ad     |

## Beat placement

The visual peak of the effect (the cut frame, the flash maximum, the whip's greatest blur, the zoom's greatest scale) lands on the beat frame or up to 2 frames before it, never after.

- Why (PRACTICE, a transfer by inference): ITU-R BT.1359-1 found a sound that leads its picture is detected at about 45 ms but one that lags at about 125 ms, so a picture event slightly before the sound passes as together and one after it reads as late. The study was on speech, not beats.
- In code (MEASURED on synthetic clips): each transition in `data/effects.json` has `peak_at`, where its peak falls as a share of its length (0.5 when absent). The planner centres the joint so that the peak falls on the cut frame, within half a frame; `beatfit` puts cuts on beats, so the peak is on the beat. A joint shortened by short handles keeps the same rule.
- Why some are written out: ffmpeg's own `fadeblack`, `fadewhite` and `zoomin` do not peak mid-way (measured at 30 fps on ffmpeg 6.1: `fadeblack` reaches black 3 to 5 frames before the cut and leaves it over most of the joint; `zoomin` renders one near-flat frame at its top). `fadeblack`, `fadewhite`, `dip-black`, `dip-white`, `flash` and `zoom-punch` are therefore `custom` xfade expressions that peak on the cut: the dips are symmetric (as many frames out as in), `zoom-punch` scales both pictures to its `zoom` param (1.3) and keeps the picture's detail at the top. The expressions assume 8-bit yuv420p, limited range, which the render always feeds them. MEASURED: peak within half a frame of the cut at 24 and 30 fps on a grey pair. The expressions read xfade's progress, which runs 1 to 0 over the joint; a red-to-blue pair (ffmpeg 6.1.1, 2026-11-19) shows the last picture dipping into the cut and the next one rising out of it. How a dip looks to the eye is UNTESTED. `card-flip`, `spin-away`, `ripple` and `venetian-blind` are written out the same way and peak at the middle: the flip is edge-on and black on the cut, and so are the blind's slats (`strips` [8], 0.4 s); `verify` counts both as planned black.
- Direction (MEASURED on a red and blue pair): the catalogue names say where the edge or the picture goes, not where the new one comes from. `wipeleft`, `slideleft`, `smoothleft` and `whip-left` move the picture or the edge to the left, so the next picture enters from the right; the `right` ones enter from the left; `up` ones enter from the bottom and `down` ones from the top. `whip-left` is the same motion as a camera pan to the right. `ffkit transitions suggest` proposes `whip-left` when the content moves left.
- Putting the peak up to 2 frames before the beat is a manual choice: move the cut 1 to 2 frames earlier in the reel edit.

## Durations at 30 fps (PRACTICE, UNTESTED)

A beat is 18 frames at 100 bpm, 15 at 120, about 13 at 140.

| Effect                          | Frames                                                 |
| ------------------------------- | ------------------------------------------------------ |
| Whip                            | 8 to 12, centred on the greatest blur, within one beat |
| Flash                           | rise 1 to 3 to the peak on the beat, decay 3 to 8      |
| Zoom punch                      | 4 to 8 to a scale of 1.1 to 1.3, peak on the beat      |
| Glitch or colour split          | 2 to 6                                                 |
| Dip to black or white, dissolve | 6 to 15, calm music only                               |
| Speed ramp                      | half a beat to one beat, ending on the downbeat        |

## Sound with a transition (PRACTICE)

A whoosh starts before the cut and peaks on the first incoming frame. A hit lands on the downbeat. No lead time was measured; `whip-*` starts its whoosh 0.08 s before the transition begins.

## Cutting inside one continuous take (PRACTICE, UNTESTED)

For a take where one subject speaks to the camera or acts without a break, cut on word or sentence boundaries. Alternate scale 1.0 and about 1.1 to 1.2 on every second or third cut, scaled about the subject's centre with the eyes at the same height. Remove pauses longer than about 250 to 400 ms, keeping 2 to 4 frames of room tone and a 1 to 2 frame audio crossfade (the render already fades each hard cut 10 ms). When the subject shifts more than about 5 to 8 percent of the frame width at the same scale, cover the cut with a punch-in or a cutaway. These apply only to such takes; other footage follows the table.

## J and L cuts

A J cut starts the next shot's sound before its picture; an L cut lets a shot's sound run on under the next picture. In a reel edit they are `audio_lead_s` and `audio_tail_s` on the shot (`references/reel-edit.md`).

- Length (PRACTICE): 3 to 12 frames. A quick line takes 6 to 12; a lead of 4 to 8 frames from speech to speech and a tail of 6 to 15 frames from speech to cutaway are common. Over 2 s is disorienting.
- The format refuses more than 2 s and warns over 0.5 s.
- Only the shot's own sound moves. Beds never do, and the neighbour's own sound is silenced under the borrowed stretch (10 ms fades).
- MEASURED on synthetic clips: the borrowed voice arrives at the stated time and the neighbour's sound steps aside.

## Finding the candidates with `ffkit transitions suggest`

`ffkit transitions suggest EDIT [--beats SONG.json] [--out FILE.json]` reads about 8 frames each side of every cut of a reel edit or a bound manifest and proposes one of: hard cut, match-cut candidate, `flash`, `dip-black`, `zoom-punch`, `whip-left`, `whip-right`. It never edits the reel; a person decides and writes the `effect` field. A transition the edit already states is kept and listed.

| Signal                                                          | Measure                                                                        | Proposal                                                                              |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------- |
| Both sides pan fast and the same way, frames at the cut blurred | Phase-correlation shift per frame, Laplacian variance near the cut over far    | `whip-left` when the content moves left, else `whip-right`                            |
| Mean CIELAB lightness changes much                              | L of the last frame out against the first in                                   | `flash` when brighter, `dip-black` when darker; the other is listed as an alternative |
| Mean colour jumps while lightness barely does                   | CIE76 dE between the mean CIELAB of the last frame out and the first in        | `flash` when brighter, else `dip-black` (the scopes `colour_jump` limit, dE 6)        |
| Incoming subject much larger                                    | Square root of the saliency-mask area, times the edit's zoom                   | `zoom-punch`                                                                          |
| Same place, same motion direction                               | Saliency centre distance, optical-flow angle and magnitude ratio over the mask | match-cut candidate (a hard cut, to judge by eye)                                     |
| None of the above                                               |                                                                                | hard cut                                                                              |

The order is whip, brightness, colour jump, zoom, match. The frequency caps then demote the weakest proposals to hard cuts and say so. `--beats` adds how many frames each cut sits from the nearest beat (each cut is mapped to the bed section under it, `in_s` plus the offset into the section, and then to the song's beat grid; a cut with no bed under it has no offset; for a manifest the song runs are those of the file the analysis names, and an edit with no song run reads the beats as reel time).

Every threshold is a heuristic, none measured on real footage, and each is in the output's `settings` with the note saying so. `--lightness-jump`, `--colour-jump` (the dE limit was measured on two reels only and is UNTESTED on other footage), `--zoom-ratio`, `--whip-flow` and `--seconds-per-transition` change them. The saliency measure is noisy on busy pictures and the direction convention of the whip is UNTESTED: read the proposals as a list to check, not a result. The grades, effects and reframe files of a render are not read, so a manifest is measured as shot. A match-cut search of the kind used in published work scores low even with learned features (average precision about 0.2 to 0.4 on motion and frame matches), so a plain optical-flow match here is weaker still.

## Sources

AutoTransition, ECCV 2022 (arXiv 2207.13479): learned rules gentle between similar shots, a flash on large brightness change, a zoom wide to tight. ITU-R BT.1359-1 and NTIA 11-474: detectability of sound and picture offsets. Smith and Henderson 2008, J. Eye Movement Research 2(2): about a quarter of same-scene cuts go unnoticed. Match cutting at scale (arXiv 2210.05766). Visual rhythm and beat, Davis and Agrawala 2018. Murch, In the Blink of an Eye (2001), for J and L cuts. The frame counts come from editing guides and are PRACTICE.
