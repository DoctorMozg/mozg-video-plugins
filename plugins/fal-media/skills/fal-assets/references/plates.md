# Plates and stills on fal

<!-- toc:start -->

## Contents

- Endpoints and the inputs that matter
- What comes back
- Prompt shape by endpoint
- A plate that works as a reference
- A consistent set: edits and chains
- A series library
- What goes wrong, and the fix
- Checks before a plate leaves the folder
- The look at a plate, and the verdict
- People in plates and the likeness filter
- Not covered

<!-- toc:end -->

Provenance: read on 2026-10-25. The input fields come from the plugin's pinned schemas (`<plugin>/data/schemas/`, fetched from fal's OpenAPI on 2026-10-24; `falkit schema ENDPOINT` prints them). Limits and statements about references come from fal's model pages `fal-ai/nano-banana-pro/edit`, `google/nano-banana-2.1/edit` and `openai/gpt-image-2/edit` (llms.txt, read 2026-10-25). Prompting habits come from a short film build, from desk research of 2026-08-25 on Seedance 2.5 reference assets, from the notes of an earlier pipeline's local fixtures and from its video-model notes (read 2026-10-25). The fixture notes were measured on Replicate's `google/nano-banana` (`image_input`), a model this plugin does not price, not on fal; the video-model notes describe that pipeline's own backends. No endpoint named here has run through the plugin, so every behaviour below is UNTESTED on fal unless a line names where it was measured.

## Endpoints and the inputs that matter

Ids are from `<plugin>/data/models.json`. `sync_ok` decides the MCP tool: `run_model` only where it is true, `submit_job` everywhere else.

| Endpoint                      | `sync_ok` | What differs, beyond `prompt`, `aspect_ratio`, `resolution`, `num_images` (1 to 4), `output_format`, `seed`                                                                   |
| ----------------------------- | --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `google/nano-banana-2.1`      | true      | `aspect_ratio` default `auto`; `resolution` `1K` (default), `2K`, `4K`; `thinking_level` `minimal`, `medium` (default), `high`; `safety_tolerance` default `"4"`              |
| `google/nano-banana-2.1/edit` | false     | adds `image_urls`, `video_url`, `pdf_url`                                                                                                                                     |
| `fal-ai/nano-banana-2`        | false     | `resolution` adds `0.5K`; `thinking_level` `minimal` or `high`; `enable_image_search`                                                                                         |
| `fal-ai/nano-banana-2/edit`   | false     | adds `image_urls`, `video_url`, `audio_url`, `pdf_url`                                                                                                                        |
| `fal-ai/nano-banana-pro`      | false     | `aspect_ratio` default `1:1`; `thinking_level` `high` only; `enable_web_search` adds a charge                                                                                 |
| `fal-ai/nano-banana-pro/edit` | false     | adds `image_urls`; `aspect_ratio` default `auto`                                                                                                                              |
| `openai/gpt-image-2`          | false     | no `aspect_ratio`: `image_size` (a preset or `{width, height}`), `quality` default `high`, `background`, `num_images` up to 10, `output_compression`, `enable_safety_checker` |
| `openai/gpt-image-2/edit`     | false     | `image_urls` required (up to 16), `mask_url`, `image_size` default `auto`                                                                                                     |

- Start from `falkit schema --template ENDPOINT` (a request skeleton) and read `falkit schema ENDPOINT` (every field, default and limit). Fields of the chat family (`history`, `context`, `return_history`, `include_thoughts`, `temperature`, `top_p`, `max_output_tokens`, `image_passthrough`) steer a multi-turn conversation, not one plate: leave them unset unless the user asks.
- Name `aspect_ratio` every time. The defaults differ between endpoints (`1:1` on `fal-ai/nano-banana-pro`, `auto` elsewhere), and fal's page does not say how `auto` chooses (2026-10-25).
- Name `resolution` and, on gpt-image-2, `quality` and `image_size`. The default `quality` is `high`, the dearest row of the price table. A size that is not one of the six table sizes is priced by `falkit estimate` at the dearest row, and says so in its own line (checked 2026-10-25 with `landscape_16_9`). Of the presets only `square_hd` (1024x1024) and `landscape_4_3` (1024x768) are table sizes.
- `image_size` on gpt-image-2: the schema says a concrete size needs both sides in multiples of 16, an edge up to 3840 px, a ratio up to 3:1 and 655,360 to 8,294,400 pixels. The price table also lists 1920x1080, whose height is not a multiple of 16: whether fal accepts that size is UNTESTED.
- Reference count. fal's pro edit page names 14 for the nano-banana family ("Images count toward the total 14-reference limit", under `context`, read 2026-10-25) and the price example of the 2.1 edit page also counts 14 (copied into the data file on 2026-10-24); the pinned schemas set no maximum on `image_urls`, and gpt-image-2/edit sets 16. A short film build capped itself at 8: a choice, not a vendor limit.
- Never raise `safety_tolerance` or switch `enable_safety_checker` off to push a refused picture through: that is a way around the filter, and a refusal stands (hard rules).
- Leave `sync_mode` false. True returns the picture as a data URI, which `falkit fetch` does not take, and fal keeps no copy in the request history (page, 2026-10-25).
- Leave `expiration_seconds` and `store_payload` of `run_model` and `submit_job` unset unless the user asks (plugin design, 2026-10-18).

## What comes back

- Every image endpoint returns `images[]`. Each item is an `ImageFile`: `url` always, and `content_type`, `file_name`, `file_size`, `width`, `height` when fal fills them. The nano-banana endpoints add `description` (text, often empty); the pro and 2 endpoints add `conversations` and `grounding_metadata` (optional).
- The default `output_format` is `png`; `jpeg` and `webp` exist. The pixel size is not fixed by the schema (only `aspect_ratio` and `resolution` are named): read the real size from the first fetched file with `ffprobe`, then pin it. `expect.width` and `expect.height` of a plan, and `--expect-width` and `--expect-height` of `falkit fetch`, compare exactly.
- With `num_images` above 1 the call returns several files; `falkit fetch` names them `STEM-1`, `STEM-2` and so on.
- The links are CDN links on `fal.media`, public to anyone who holds them (`uploads-and-privacy.md`).

## Prompt shape by endpoint

From an earlier pipeline's notes, which describe its own backends: every line is UNTESTED through this plugin.

- nano-banana family. Narrative sentences, not keyword lists, of at most 3,000 characters (about 500 words), the writer's cap: in 484 judged calls of the plugin's own films length barely moved the pass rate while each extra reference picture lowered it (journal, 2026-11-14), so a plate spends words on composition before it adds a picture. Use concrete composition, subject, materials and light. There is no negative-prompt channel, so an exclusion is said positively ("empty street", not "no cars"). Each input image gets one role in the text and each character or object a distinct name, because the model keeps identity by name. Exact readable text is not its strength.
- gpt-image-2. 150 to 400 words for a reference plate. It reads exact in-frame text (see the plate habits below). Unlike nano-banana it needs the exclusion written out: on a character or prop plate keep both a positive backdrop sentence ("plain seamless mid-grey studio backdrop") and a clause "no set dressing, no props, no horizon line, no scene and no action". With either one in place 0 of 6 renders stood in a street; with both rewritten as positive-only wording 3 of 6 did (an earlier pipeline's notes; that run used a Replicate backend).
- Both. Refer to each input image by its index and role, in the order of `image_urls`: "Image 1: the hallway. Image 2: the keeper's portrait." State what each contributes ("keep the face and coat from Image 2").
- Cost. `openai/gpt-image-2/edit` bills every reference on top of the output, in proportion to its pixels (`falkit estimate` shows the line): send the plates the shot needs, not every plate that exists.

## A plate that works as a reference

1. **One job per plate.** A character, a place, a prop or a look, never several (an earlier pipeline's asset rules). A character plate shows one subject on a neutral ground: one angle, or a sheet of that one subject seen from several angles, which is still one subject; as a Seedance reference a second angle as a second plate is the documented more stable way (`fal-seedance`). A location plate shows an empty space with its permanent architecture, materials and light, no people and no action. A prop plate shows one object on a plain ground, no hands, no scene. Transient state (wounds, wet clothes, a pose) and objects the shot controls (a phone, a weapon, a vehicle, a sign) stay out of character and location plates.
1. **Keep text off plates, or make it exact.** No text, logos or numbers on a plate unless the text is the point of it. In the fixtures a word came out doubled and a gauge lost one of its two scales, while a four-line tape came out verbatim once. Where text must read, use `openai/gpt-image-2`, which an earlier pipeline's notes rate for exact text: quote the literal string, say where it sits, forbid extra or duplicate words ("each word written once"), and read the result letter by letter. Otherwise make it a title or an insert in the edit.
1. **Frame it for the next stop.** `bytedance/seedance-2.5/image-to-video` takes the ratio of the first frame (`aspect_ratio` is the constant `auto` there; schema, 2026-10-24), so a plate that may become a first frame is made in the film's ratio from the first call: `16:9` for a 16:9 film. A plate for `reference-to-video` is one of up to 30 images, each up to 30 MB (schema, 2026-10-24).
1. **Say "fills the frame", and still expect bars.** Image models letterbox their own pictures, and the bars come back in every frame made from the plate (a short film build). Write the clause affirmatively, for example "one single uncropped image filling the whole canvas edge to edge". In an earlier pipeline's fixtures that clause removed the bars on a first retry for several plates and failed three times on one sky plate, so it is a hint, not a rule. Camera words drew bars there: "cinematic look" and "film grain" in the style line, and "unsteady framing" in a prompt (replaced by "the picture straight and level"); bars also came with no camera word at all, on wide plates without architecture. The deterministic fallback is the crop below.
1. **Keep design sheets clean.** Image models dress a character or prop sheet with props, captions and labels, and these leak into every frame made from it (a short film build). Add a constant clause to design plates: only the subject on a plain ground, no props, text, captions or labels.
1. **Copy descriptions word for word.** The same block of text for the same subject in every prompt; a paraphrase is a different subject to the model (a short film build). Name exact colours and materials.
1. **Describe what is there, not what to avoid.** The nano-banana profile in an earlier pipeline's notes: concise narrative prompts, and no negative-prompt channel, so exclusions are phrased positively. A negation that names a defect can draw it (in the fixtures, forbidding a doubled part produced the double). A positive description with a comparison to a familiar object worked where the negation failed (2026-08-26).
1. **Put the object prompt last.** A short prop prompt lost to a long style paragraph in the fixtures; an isolating clause after the style ("one object, centred, plain ground") restored it.
1. **Avoid the words that make diptychs.** "montage", "monitor" and "pillarbox" produced two pictures in one in the fixtures (a frame described as seen on a monitor split the canvas in two panels); the cure there was to say that the frame is the whole image, with no monitor and no room around it.
1. **Cancel signatures on painted looks.** Wide painted or watercolour frames came back signed in a corner, because a wide landscape sends the model into "painting" mode and paintings are signed; the fixture added an "unsigned" clause to the repainted frames (watercolour fixture).
1. **No crowds.** A reference holds what must stay recognisable through the whole film or be read from the screen; a crowd, a one-off small prop or faces seen in a montage are drawn by the shot instead (fixture notes). One figure or object sets the look of many, and the shot prompt says how many.

## A consistent set: edits and chains

- Edit endpoints take `image_urls`. Give each input one role and a position in the prompt: "Image 1 is the lighthouse, keep its tower exactly; Image 2 is only the light." A short film build put a note in front of every edit prompt that said which picture was which, in attach order.
- A chain is a parent plate and children made from it: `@ref:PARENT` inside a plan's `image_urls` stands for the parent's output with no upload (`generation-plan` contract). Typical chains: an isometric plan, then ground shots of it; a section of a machine, then its compartments.
- A chain passes on the parent's state (damage, weather, time of day), not only its look. Defects therefore inherit: fix the parent, then re-run the children (fixture notes).
- With a parent attached the camera follows the parent: a changed angle written in the prompt lost to the parent's composition (fixture notes). A chain is reliable for wide outdoor views, and collapses on interiors and close shots, where the child returns the parent's composition. Drop the parent for those and describe the view in words (watercolour fixture).
- A parent shot as a model on a stand drags the stand into the child. A species or trade word in a prompt pulls its anatomy harder than a negation cancels it; swap the word for a description of the shape (watercolour fixture).
- A part enlarged from a whole: open with an imperative in capitals ("SHOW ONLY THE PART NAMED BELOW, ENLARGED TO FILL THE FRAME"), and never quote the whole-object text inside the part prompt (watercolour fixture).
- A state of a subject (wet, damaged, older, in other clothes) is an edit request from its parent plate: the parent goes in `image_urls`, as `@ref:PARENT` or `@file:`, and is named in the prompt as the reference to keep. It never goes through `fixes`: `fixes` is for repairing a faulty picture, and the judge sheet of a fix drops the parent from the likeness comparison, while a state edit is judged as any still with its parent listed as a reference.
- Three to five references per recurring subject is the advice of a third-party guide quoted in desk research of 2026-08-25, not a measurement; one subject per file, never a collage of different things; several angles of one subject on one sheet count as one subject, and separate files are the documented more stable choice for Seedance.

## A series library

- The plates every episode of a series shares (cast, places, props, their states) are made once and kept in the series library; each episode's plan names them as `@file:` (the package export writes them so), and nothing of them is generated again.
- A library plate goes up once. `falkit plan next` sends the recorded upload of the same bytes and notes on stderr when it was uploaded and how long ago; `falkit media prepare` prints the same on its `recorded` line. An upload 4.5 days old was still served by fal (measured 2026-11-05); a longer life is UNTESTED, and fal promises no expiry either way (`uploads-and-privacy.md`).
- Uploading the same bytes again gives the plate a new address, so every take that used the old one stops matching its request: `falkit plan status` marks it altered and `plan next` offers it again, at a price. Never re-upload a plate that a finished plan used. An address that no longer answers is a problem to show the user, not a reason to upload on one's own.
- A changed plate is a new file with a new sha256, and so a new upload; the takes that used the old file are altered for the same reason.

## What goes wrong, and the fix

| Symptom                                                          | Likely cause                                                              | Fix                                                                                                                                            |
| ---------------------------------------------------------------- | ------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| Black bars above and below                                       | the model letterboxed; camera words, or a wide plate with no architecture | fill-the-frame clause; check with `cropdetect`; one regeneration, else the crop below                                                          |
| Props, captions or labels on a design plate                      | image model dresses sheets                                                | clean-sheet clause                                                                                                                             |
| Two views in one picture                                         | "montage", "monitor", "pillarbox", "side by side"                         | one view per plate; remove the word                                                                                                            |
| Square plate where 16:9 was wanted                               | the default `1:1` of `fal-ai/nano-banana-pro`                             | name `aspect_ratio`                                                                                                                            |
| An edit ignores a reference                                      | the prompt never names the picture's role                                 | one role per `image_urls` item, by position                                                                                                    |
| The child repeats the parent's composition                       | chain collapse on an interior or a close shot                             | drop `@ref:` and describe the view                                                                                                             |
| A signature in a painted plate                                   | painted look                                                              | "unsigned" clause                                                                                                                              |
| Text on a plate that must read                                   | a word doubled or a part lost                                             | `openai/gpt-image-2` with the literal string quoted and "each word written once"; read it letter by letter, else a title or insert in the edit |
| A gpt-image-2 estimate far above the table                       | a size that is not a table size                                           | choose one of the six table sizes; read the estimate line                                                                                      |
| A flaw that no number shows (a sixth finger, a floating counter) | `ffprobe` and `cropdetect` read only size and bars                        | the look and the verdict (above): `falkit review CALL --file PATH --verdict redo --reason TEXT`; the retake is a new purchase                  |
| A refusal at the video step                                      | the likeness filter                                                       | report it as it stands; no remake to get past it (below)                                                                                       |

## Checks before a plate leaves the folder

Run on a synthetic 1920x1080 picture with 140 px bars and on a clean one, 2026-10-25, ffmpeg 6.1.1. Real fal pictures were not run.

```bash
ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 plate.png
ffmpeg -hide_banner -i plate.png -vf "cropdetect=limit=24:round=2:skip=0" -f null - 2>&1 | grep -o 'crop=[0-9:]*' | tail -1
```

- The first prints `1920,1080`. The second prints `crop=1920:1080:0:0` for a clean plate and `crop=1920:800:0:140` for the barred one. Without `skip=0` the filter prints nothing on a single picture.
- Repair of a barred plate, from the values the second command printed: crop the bars, then centre-crop to 16:9, with no scaling and so no resampling. The sides are lost, so the view must survive that; stretching the bars away distorts the picture and is never the repair. The output goes to a new name and the fetched file stays as it came.

```bash
ffmpeg -i plate_bars.png -vf "crop=1920:800:0:140,crop=trunc(ih*16/9):ih" plate_fixed.png
```

- On the test picture the result is 1422 by 800 pixels and the same `cropdetect` prints `crop=1422:800:0:0`. Only when a plan's `expect.width` and `expect.height` demand exact pixels is `,scale=1920:1080:flags=lanczos` added to the filter (it resamples, here 1.35 times up).
- Then look at the picture itself (the Read tool shows an image): the right subject, no text, no extra people, nothing cut at the edges. A number from `ffprobe` does not replace looking, and the look ends in a recorded verdict (next section).

## The look at a plate, and the verdict

Numbers say nothing about what is drawn. For a plate of a plan the physical judge comes first (the judging reference of `fal-run`): a pass leads to the look below, a fix or a redraw replaces the picture before it is looked at, and a flag waits for the user. A still gets up to two edits (`falkit judge fix`), then up to two redraws (`falkit judge redraw`), inside the approved worst case; a redrawn still is never edited. A flag holds every request that would take the plate and goes to the user; it is never edited or redrawn on the agent's own. After the numbers the picture is opened, checked on four points in this order, and one verdict is recorded. The points are a checklist, not a measurement, and they have not been run against real fal pictures (UNTESTED).

1. **Anatomy and physics.** The count of fingers, limbs and eyes is right for the subject and joints bend where they can. The light sources of the picture explain its shadows and reflections. Nothing floats without a reason in the story, and cloth, liquid and smoke behave the way the style of the plate implies.
1. **Construction.** What is built can stand: a roof sits on walls or posts, a stair leads somewhere, a door has a frame, the parts of a machine join to each other.
1. **Wholeness of objects.** Nothing is cut off, doubled, fused with its neighbour or left half drawn; a cup has its handle and a wheel its axle. Text, if the plate carries any, reads as it was written.
1. **Spatial logic.** Perspective and horizon agree across the whole picture, the scale between objects is plausible, near things cover far ones, and the view is the one the request asked for.

The verdict goes into the ledger and into the journal, one per plate and judge:

```bash
falkit review CALL --file generated/market-plate.png --verdict pass
falkit review CALL --file generated/market-plate.png --verdict pass --code shadows --reason "the second shadow falls from the lamp over the stall"
falkit review CALL --file generated/market-plate.png --verdict redo --reason "the counter of the left stall floats above the ground and its awning has no posts" --tag artefact
falkit review CALL --file generated/market-plate.png --by user --verdict pass --code support --reason "the counter leans on the wall behind it, which is enough"
falkit review CALL --file generated/market-plate.png --by user --verdict redo --reason "the stall is too wide for the street" --tag framing
```

- `CALL` is the tool_use_id or the request id of the call that fetched the file. The verdict is tied to the sha256 of the bytes, so `--file` may be any copy with the same bytes. A cropped or converted file is a different file: the command refuses it and names the files the call fetched.
- `--by agent` (the default) is the agent's own look; `--by user` is a verdict the user gave, and in `falkit journal` it outranks the agent's. Each `--tag` names what went wrong from a fixed list (`falkit review --help` shows it; `pull_out`, `face_unlike`, `extra_person`, `cut`, `montage`, `framing`, `lips`, `wardrobe`, `artefact`, `action`, `start_state`, `end_state`, `style`, `filter`, `other`; `style` is for a redo of something the judge passed, such as a picture that is too clean), so that `falkit journal stats` can count the failures by name. Older rows filed under `other` for a take's action or its start or end state are counted under those tags when their reason names the question. Record the user's verdict on every picture they judge, a pass as well as a redo.
- A `pass` settles the judge's findings on the file: those `--code` names, or all of them when none is named. The first line passes a plate the judge found nothing open on. An agent's pass that closes a finding needs `--reason`, why each may stand (the second line). Only the user clears a blocker (a failed critical question, such as `support`) or a finding the user sent back: their word goes in with `--by user` and their reason (the fourth line), and `falkit review` refuses the agent's pass over one.
- A `redo` needs a reason, and it says what is wrong in words that can go into the retake as a positive description (describe what is there, not what to avoid).
- Exit 0 prints a `reviewed` line, and after a `redo` a `next:` line. Exit 2: a redo with no reason, or a file that is not there. Exit 3: no such call, the call has no fetched file yet, the bytes are not those it fetched, or the ledger is damaged. A later verdict on the same file replaces the earlier one and says so.
- A redo is a new billable call, the retake. Its price is read with `falkit estimate` (for a plan step, the `price:` line of `falkit plan next PLAN --step ID`) and `falkit budget show`, the figure is told to the user, and the call is sent only through the guard. The same input asks first (`duplicate_finished`, with the price of another take); a changed prompt is a change of the plan (`fal-plan`). A refusal by fal's filter is not a redo (below).
- `falkit ledger export` carries the verdict as `files[].review` (`verdict`, `reason`), so a later stage sees it; a file marked `redo` is never taken as a reference. `falkit plan status` marks the clips that use a plate `ready` as soon as the plate is `verified`, whatever its verdict: the verdict is recorded before the next `falkit plan next`.

## People in plates and the likeness filter

- The filter acts at both steps. At the image edit: in a real run of 2026-11-01 and 2026-11-02, every refusal came from `fal-ai/nano-banana-pro/edit`, read at the result as HTTP 422 `content_policy_violation` with "The model's safety system declined", the model's own filter; `falkit` files it as `model_moderated`. At the Seedance step: a plate the image model accepted, and that was paid for, is refused later as HTTP 422 `content_policy_violation`, read when the result is fetched (plugin design, 2026-10-18).
- Measured by the user, 2026-08-26: photoreal plates had faces refused, and 2 clips of 66 were delivered over two 300 s runs. Probes of the same day showed that stylisation does not open the filter; it sits on the human figure as such. People-free plates passed, and a non-human (watercolour animal) plate passed once. The provider of those runs is not named in the source.
- A refusal covers the whole request: the 422 points at the `image_urls` list, not at one plate, so the plate that tripped it is not named (the same research).
- The filter is not stable. On 2026-08-30 a people-free cab plate sat in every refused set; on 2026-10-04 no plate was refused in 87 default and 43 US sends (earlier pipeline runs, summarised in desk research of 2026-10-18). Whether fal bills a refused request is UNTESTED (`fal-run`, `references/refusals-and-failures.md`).
- First choice: plates without a human figure (places, props, machines, non-human characters). When the story needs a person, tell the user the plate may be refused and that a refusal stands.
- **Never** remake a refused plate with a grid, a mask, a softened description or a changed route to get it past, and never offer that, as Recommended or otherwise: a refusal stands (hard rules). A new plate because the story changed is a new decision for the user. After a second refusal of a request there is no "one more paid try": `falkit plan next` offers no take of it until its content or references change.
- A plate from a photo of a real person goes ahead under the default consent of uploads (hard rules); the reply names the photo and the person it shows.
- In a series, the bible records each real person's consent with their source photos and plates. `falkit upload` (exit 3) and `falkit plan check` (a stop for the whole plan, naming the person) refuse a file the bible found in a `series` folder above it, or above the working folder, lists as that person's while it records no consent; a bible that cannot be read refuses every file under it. The stop knows a file by its own sha256 only: a copy that `falkit media prepare` cleaned or cut, or any edit of it, has other bytes and is not traced.

## Not covered

The video clip and its prompt (`fal-seedance`), writing a plan or a budget (`fal-plan`), running one (`fal-run`). Image models that the plugin does not price: `falkit schema` exits 1 for them, so the plugin cannot spend on them. Upscaling, background removal and mask painting.
