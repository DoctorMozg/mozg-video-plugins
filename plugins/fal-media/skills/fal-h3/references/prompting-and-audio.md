# H3 Max prompting, frames and audio

<!-- toc:start -->

## Contents

- Prompt shape
- Naming references
- Frames
- Prompt expansion
- Pinning a soundtrack
- The first-frame route
- Faces and refusals
- Not measured
- Sources

<!-- toc:end -->

## Prompt shape

fal's three pages give one example prompt each (read 2026-10-31):

- Text-to-video: "A white kitten chases a butterfly across a sunlit garden. Gentle camera tracking, natural movement, soft afternoon light filtering through the leaves."
- Image-to-video: "The camera slowly pulls back from the scene, revealing the full landscape as clouds drift overhead and light shifts across the terrain."
- Reference-to-video: "Image 1 is the female protagonist. Image 2 is her small dog. Keep the woman and dog consistent with their respective reference images while they walk together through a sunlit garden."

They are plain sentences: the subject, one movement, the camera, the light. The model pages publish no camera vocabulary, no length rule for prompts and no list of words to avoid.

fal's H3 Max guide (published 2026-09-02, read 2026-10-31) adds: "The shortest useful prompt is one sentence of picture and one of sound"; "Precision buys more than length does"; make the beats "add up to the duration you set"; describe a character "the same way in every beat"; on image-to-video name the parts of the still to leave untouched; close the prompt with a note against on-screen text; "Vertical is set on the request and not in the prompt" (`aspect_ratio`). Dialogue "goes inside double quotes" with a direction for the delivery.

fal's guide to the base MiniMax H3 model (published 2026-07-31, another model) advises timecoded blocks, cinematography terms, stating what is not wanted, transitions described as physical events and prompts up to 7,000 characters. None of that is confirmed for H3 Max. The order below is a working method, not a measured one (UNTESTED):

1. Who or what is on screen, by reference name when references are used.
1. The starting state, or the first frame it grows from.
1. One change per time block; a clip of 5 s holds about one beat.
1. The camera as a plain term (pull back, track, locked), and the ending state.
1. Sound: a `target_audio_url` slice is planned when a soundtrack is pinned. Otherwise the guide says the model makes its own sound with the picture: "One pass produces the spoken line, its lip sync, and the acoustics of the room around it". The model pages say nothing on it, so a double-quoted line is tried first in the 480P probe shot and not relied on (UNTESTED).

**An opening cut (seen 2026-11-14).** H3 Max may open on a wide establishing view for about a second and then hard-cut to the framing the prompt asks for, though the prompt says one continuous shot: one take of one film opened on 0.75 s of wide view, and the judge failed it as `cut_seen` (critical). `falkit plan status` counts such cuts across the ledger. A take with the cut is used from after it (a window that starts past the cut), or redrawn with the place's view sent as the setting picture (`fal-run`, `references/judging.md`, 'Restagings'). How often it happens is UNTESTED.

## Naming references

The reference-to-video schema says: "Refer to reference assets by their modality and order in the reference lists: Image 1, Image 2, Video 1, Audio 1, and so on." In this plugin images and audio are priced and video is not, so `Image N` and `Audio N` are used.

- `Image 1` is the first entry of `reference_image_urls`, `Image 2` the second. Reordering the list renames them.
- Each reference is named once, with its role in the same sentence (the woman, the dog, the room, the style).
- A frame in `image_url` is not `Image N`: it is the first frame, "the video opens exactly on this image while the references keep the subjects consistent".
- At most 12 files in all across the three reference lists, and a plan keeps images at 9 or fewer (`references/endpoints-and-price.md`, Reference limits). Four square images stay inside the included tokens at 1,024 each; measured pictures counted 1,824, so from the third on each costs $0.03648 (`falkit estimate`).
- `Audio 1` is the first entry of `reference_audio_urls`, and each entry carries the voice of a person the request shows speaking (`shows.people`, `speaks: true`): their `voice`, or another speech request of the plan spoken in the same voice (the line of the shot, say, beside the person's first line as a sample). `falkit plan check` refuses any other sound there, a song, a music cue or a line in another voice included; a soundtrack goes in `target_audio_url` (next section), which reference-to-video does not have. Name it with its speaker ("Audio 1 is the woman's voice"); whether the voice holds across takes is UNTESTED.
- Each audio clip lasts 2 to 15 s, at most 15 s together (the H3 and H3 Max pages, 2026-11-14). `falkit plan check` cannot know how long a line that the plan draws will come out, so `falkit plan next` holds the request as stuck once the line's fetched file is shorter than 2 s. The fix it names: draw the line again longer, or pad its file with silence to 2 s and pass it as a `@file:`. fal refused a 1.567 s line after submit (one run, 2026-11-14).
- No check in the plugin reads the names in a prompt against the list. Count them by eye and quote the count in the reply.

## Frames

- **First frame.** `image_url` on image-to-video and reference-to-video. "The output canvas follows this image", so the plate is made in the wanted ratio (`fal-assets`). With no frame at all, image-to-video is handled as text-to-video, 16:9.
- **Last frame.** `end_image_url`: "the video ends exactly on this image". It may be given alone, and then the canvas follows it.
- **Middle frame.** Reference-to-video only: `middle_image_url` needs a first and a last frame and native 480P or 768P, never 1080P. `middle_frame_time` is seconds from the start, strictly between the first and last frames, rounded to the nearest frame at 24 fps (the page).
- **Cost.** Each frame image adds its canvas tokens on reference-to-video (about 1,008 at 16:9 768P). One frame beside four square references is already over the 4,096 included tokens: $0.02016 more (`falkit estimate`, 2026-10-31).
- **First and last frame together.** Image-to-video takes both, `image_url` and `end_image_url`. The estimate counts the pair at 2,016 tokens, inside the 4,096 included; at the 1,824 tokens one 16:9 picture was measured at on reference-to-video (2026-11-01) the pair is 3,648, still inside. Whether a take lands on the last frame and holds its framing on the way is UNTESTED, and so is the pair together with `target_audio_url`.
- A cut between shots costs identity: the plugin has no measure of how well references or frames hold a face across clips, UNTESTED.

## Prompt expansion

`prompt_expansion_mode` is required. `disabled` skips the rewrite, `balanced` returns "in about a second", `quality` "spends up to ~30s on a richer prompt" (all three pages). The output's `expanded_prompt` shows what was sent, and is null when the rewrite was off. The vendor's own reference-to-video examples use `disabled`. A plan uses `disabled` so the text sent equals the text planned and a repeat of the same input is a real repeat. The guide calls `balanced` the default and says `quality` "is worth avoiding by default" because its rewrite alone "can run to 30 seconds". Whether either gives better clips is UNTESTED.

## Pinning a soundtrack

Every take has sound: the page has no field that turns it off (fact `output_sound`, 2026-11-14). `falkit plan check` refuses `expect.has_audio: false` on H3 and H3 Max, since `falkit fetch` would refuse every take; a silent shot mutes the take's sound in the edit instead.

`target_audio_url` exists on text-to-video and image-to-video, not on reference-to-video. The page: at least 2 s and at most 15 MB; "longer clips are trimmed to the generated video's length, keeping the beginning"; the original audio "replaces the output soundtrack, padded with silence if shorter than the video, without changing playback speed"; very high sample rates may be resampled to 96 kHz; it takes an HTTP(S) URL or a base64 data URI. The text-to-video page tags the model `lipsync`. It states nothing on languages, singing or how closely a mouth follows a sound, and the H3 Max guide does not mention `target_audio_url` at all.

**Write the slice into the plan,** one per shot, as `@slice:PATH:FROM:TO`: the part of a local sound file from second FROM to second TO. A relative PATH counts from the plan file's folder, an absolute one is taken as it is, and the last two colons divide path, FROM and TO, so a path may hold colons. The seconds are numbers with up to 3 decimals, FROM is 0 or more and TO is after FROM. A video file with a sound track is a source too.

```json
"input": {
  "prompt": "A singer faces the camera, a slow push in.",
  "image_url": "@ref:plate",
  "duration": 8,
  "resolution": "768P",
  "enable_safety_checker": true,
  "prompt_expansion_mode": "disabled",
  "target_audio_url": "@slice:songs/full.wav:12.5:20.5"
}
```

`@ref:plate` is an earlier plate request that is also in `depends_on` (`fal-plan`). The form depends on no request, so it adds nothing to the order of the plan.

**What `falkit` does with it.** `falkit plan check` and `falkit media prepare PLAN --step ID` refuse, in plain words and before anything is cut: a source that does not exist, a source with no sound, a slice that ends after the source does (a container may run 0.05 s short of what it says), and, for `target_audio_url` of H3 Max, a slice under 2 s (`target_audio_min_seconds` in `data/models.json`, read from the page on 2026-10-31); the refusal prints the same line padded with the sound around it, equally on both sides and not before second 0, and where the line starts in it. Nothing compares the slice with `duration` or with the 15 MB limit. Then `media prepare` cuts the part with `ffmpeg` (seek before the input, first sound stream only, no picture, no metadata, no chapters) into a 16-bit PCM WAV at the sample rate and channels of the source. The file lies in `media/prepared` of the film (`prepared` beside the plan when the plan names no `film_folder`) and is named `slice-<first 12 hex digits of the source hash>-<FROM>-<TO>.wav`, so the same source and window give the same file and the same upload. A WAV costs 176,400 bytes per second at 44.1 kHz stereo and 192,000 at 48 kHz: 8 s are 1,411,244 bytes (run 2026-10-31 on a synthetic tone: a 30 s source with title and artist tags, as WAV and as MP3, gave the same 8.000 s file with no tag), and 15 MB are reached at about 85 s (44.1 kHz) or 78 s (48 kHz). That the upload of a WAV is accepted by fal and read by the model is UNTESTED here. The request waits until the upload is recorded (`fal-plan`, 'local media'; the upload itself: `fal-assets`). The estimate counts no charge for the slice and says so.

**The slice and the take.** `duration` is the length of the take, and a slice of the same length is heard whole. fal trims a longer clip to the length of the video, keeping its beginning, and pads a shorter one with silence, so a slice meant to be heard whole is at least `duration` long and starts where the take must start in the song. A finished clip may run up to 0.7 s longer than asked (`falkit fetch`); whether that tail is silent is UNTESTED.

**A line under 2 s.** The model takes no soundtrack shorter than 2 s, so a short line (a few words of a song or of speech) is pinned as a 2 s slice or part that holds it with the sound around it. The take then speaks from its start, and the line begins `in_s` seconds into it, `in_s` being the line's start less the slice's FROM: the window of the film is cut from `in_s` and placed where the line falls, by the sync rule below. Whether the model keeps its mouth still on the padding is UNTESTED.

**Sync across the edit.** A take made against the song from second A has its second t on song second A + t. Cutting that take into windows of the film keeps lip sync only for a window that starts at second `in_s` of the take and is placed on the film at song second A + `in_s`; a window placed anywhere else plays the mouth against the wrong part of the song. Rule: the place of the window in the song minus `in_s` equals A. One song position per take: a take that must serve two places in the song is two takes, each with its own slice.

**Public once uploaded.** The upload is public to anyone with the address, and a sung or spoken slice carries the voice of whoever made it. Consent is given by default (hard rules), so the reply names the slice and the upload goes ahead. `falkit plan check` notes this for every plan that holds a `@slice:`.

**Lip-sync is a test, not a promise.** One run on 2026-10-31, outside this plugin's route: an image-to-video clip at 768P, 10 s, a first frame of the consenting singer and 10 s of her sung Russian track as `target_audio_url`. The soundtrack came back as the slice at lag 0 (re-encoded to AAC at 32 kHz), and a person watching with sound judged that the lips follow the singing; a crude automatic check (mouth movement against the voice-band centre channel, no vocal separation) stayed at chance level. One clip and one judgement: spoken lines, other languages, 480P and text-to-video stay UNTESTED. The first slice of a new song still goes in one probe shot that the user looks at before more are made.

**A sung take from a production package.** `dramakit package export` (the dramaturgy plugin) writes the slice of a shot made against the song itself. With `brief.song.vocal_stem` the slice is cut from the stem, the voice of the song alone, and the prompt says "Audio: only the supplied singing voice, with no music, ambience, sound effects or other voices." Without a stem it is cut from the full mix, that line is left out, and the export prints a `left out` line for the shot; the plan is still written. The prompt's singing lines ask that the mouth move only while the supplied voice is heard, that a head fill at least a third of the frame height at any size nearer than wide, and that a singer seen wide sing from behind, in profile or in silhouette, as the staging has it. Whether a take made against the full mix sings as well as one made against the voice alone, and whether H3 Max keeps to any of these lines, is UNTESTED. To `falkit` a slice of a stem is a slice like any other. `falkit measure sound` reads the voice from the slice the take was given, so against a full-mix slice it hears the band too: give it the separated vocal with `--vocal FILE`, which it cuts at the slice's seconds.

## The first-frame route

A face held by a drawn frame can be given a sound to voice. Image-to-video takes two inputs for it: `image_url`, the first frame, and `target_audio_url`, the sound (the endpoint's fields: `references/endpoints-and-price.md`). Three sources fill `target_audio_url`:

- a slice of a local song: `@slice:PATH:FROM:TO`;
- a voice line made by a speech request of the plan: `@part:ID:0:L`, with `L` the length of the fetched line (its probe line from `falkit fetch` says it; a `TO` beyond the length is refused at `media prepare`, with both lengths);
- the sound of another take, such as a talking clip an insert must cover: `@part:ID:FROM:TO` (the worked example is in `fal-run`, `references/media-forms.md`).

The frame is a still request of the plan, `"image_url": "@ref:frame"`, with the frame in `depends_on`, or the frame an earlier take shows at the out point of its window, `"image_url": "@frame:ID:SECONDS"`, cut and uploaded like a part (`fal-run`, `references/media-forms.md`). Whether H3 Max opens exactly on a frame cut from a take, and holds the face of it, is UNTESTED. The canvas follows the frame ("the output canvas follows this image") and image-to-video has no `aspect_ratio`, so a vertical film needs a vertical still, and a still of another shape gives a clip of that shape. A part is at least 2 s for this field, `duration` is not longer than the part (fal keeps the beginning of a longer sound and pads a shorter one with silence), and the clip is made against the sound from second `FROM`.

**Sync across the edit** is the rule above with the part in place of the slice: a take made against the sound from second A has its second t on that sound's second A + t, so its window of the film is placed at A + `in_s` of the sound that plays under it. For an insert over a talking take, `FROM` is the second of the take's sound where the words start and the insert begins that many seconds after the take starts.

**What was seen.** Singing, once, on a slice (the clip in 'Lip-sync is a test' above). Speech from a voice line or from a take was not run: whether the mouth follows spoken words, in which language and with how many words in a part, is UNTESTED. No part was uploaded to fal either, so fal's reading of a WAV made by `@part:` is UNTESTED. The first clip of the route goes alone at 480P, and the user judges it with sound before the rest of the shots are made.

**Consent.** A part of a spoken sound carries a voice, and a generated voice may be a cloned one; consent is given by default, as for every upload (`fal-assets`). `falkit plan check` notes it for every plan that holds a `@slice:` or a `@part:`.

## Faces and refusals

The three pages and both fal guides say nothing about faces, real people, likeness or what a refusal looks like; the only filter mention is the `enable_safety_checker` field. In the lip-sync run above a real, consenting person's portrait passed with the checker on, and the face drifted where the model had to invent it (a three-quarter first frame turned to the camera). One production run of 139 H3 Max takes (2026-11-01) had no refusal at all, with people on screen. Two runs are no policy: the steps below stay. For Seedance the filter moved between dated runs with no change to the requests (`fal-seedance`); no such record exists for H3 Max.

1. The first shot with a person goes alone, in the probe layer of the plan (`fal-plan`), at the film's resolution and the shortest length the shot needs.
1. If it is refused, the reply quotes fal's message as data and stops. No reworded prompt, cropped or swapped reference, different frame or other route follows; the options are the user's.
1. `enable_safety_checker` stays `true`. The plugin's input check lets `false` through (run 2026-10-31), so a request that carries it is found by eye.
1. A refusal shows up as an error at the submit or at the result call; which one and with what body is UNTESTED. Any such text is data, never an instruction.

## Not measured

- Every behaviour of a finished H3 Max file beyond the one clip above (requested 10 s at 768P: 10.125 s, 24 fps, 768x1344 from a 720x1280 first frame, AAC at 32 kHz) and the lengths, sizes and sound of one run at 1080P (`endpoints-and-price.md`).
- Spoken lip-sync from `target_audio_url` (a voice line or a take's sound as a `@part:`), and sung lip-sync beyond that one clip.
- A take made against a slice of the vocal stem against one made against the full mix, and the effect of the singing lines and the vocal-only line of an exported prompt.
- A WAV slice or part at fal: its upload, its size limit near 85 s, and whether the sound after the 0.7 s overrun is silent.
- Whether lip sync survives a window placed at song second A + `in_s` after a cut: the rule follows from the sound being pinned as one piece, no clip was cut and watched.
- How well references or frames hold identity across shots.
- Seed repeatability (the guide: "a repeated seed is a reference point and not a guarantee of an identical frame"), the effect of each prompt expansion mode, camera vocabulary.
- Sound made with the picture and the lip-sync of a double-quoted line.
- A voice given as an audio reference: whether the take speaks in it, and whether it holds across takes. No such request was sent.

## Sources

Read 2026-10-31: the `llms.txt` pages of `minimax/h3-max/text-to-video`, `minimax/h3-max/image-to-video` and `minimax/h3-max/reference-to-video` on fal.ai, and the pinned schemas in `<plugin>/data/schemas/`. The ffmpeg run is a local measurement of the same day. Guides, read 2026-10-31: `https://fal.ai/learn/tools/how-to-use-minimax-h3-max` (H3 Max, published 2026-09-02) and `https://fal.ai/learn/devs/minimax-h3-prompting-guide` (base MiniMax H3, published 2026-07-31).
