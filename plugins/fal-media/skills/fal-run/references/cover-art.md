# Covers made on fal

A platform shows a cover before the film plays, so a film is delivered with one 9:16 picture besides the cut. `falkit plan cover` writes the request that makes it. The cover is paid for on the user's yes, once for each film.

## What the request is

- One edit on `google/nano-banana-2.1/edit`, 9:16 at 1K: a frame of a key shot (`@frame:<request>:<seconds>`, grabbed on this machine) first, then the plate of each person the shot shows, found from their `references` in the plan or else the one picture of the plan that shows them alone. A person with no such picture is named and drawn from the frame alone.
- The prompt opens with the camera: medium close shot, eye level, level; the subject inside the central 3:4 band that a grid of 3:4 pictures crops to, with the top of the frame left open for a title. The wording and the model are UNTESTED on fal.
- The title is drawn only when the user gave one, quoted in the prompt exactly as given, with every other surface written as blank, plain and unlabelled. How reliably a model spells it is UNTESTED, which is why the judge's sheet reads the letters. With no title the prompt says every surface is blank, plain and unlabelled. With the frame and a plate it sends `thinking_level: high`, and each picture is named by position (`Image 1 is the frame ...`, `Image 2 is NAME, used only for their face ...`).
- The request carries `shows.cover` (generation-plan 0.12, with the title), so the judge knows it is a cover. `--add` raises an older plan to 0.14.0.
- The price is the edit price of the data (`models.json`) for one output at 1K plus each picture sent, about $0.04 to $0.05 for a cover with a plate or two. Quote the figure `falkit plan cover` prints, which is read from the data on the day.

## Steps

1. Pick the key shot's request (the `key` of the plan marks it) and a second of its kept take where the subject is clear and near the middle of the frame. Open the take's frames to choose it.
1. `falkit plan cover PLAN --from REQUEST --at SECONDS [--title TEXT]`: it prints the request, the plates it uses, the people left without one and the price. Nothing is sent.
   For a film whose takes ran in another ledger, give `--frame FILE` instead of `--at`, and one `--plate FILE` for each shown person in the order of the shot's people (plates the plan does not make): the request then carries `@file:` tokens and waits for nothing.
1. Ask with `AskUserQuestion`, naming the film, the title text or that there is none, the frame and the price: **Yes** (make this cover) or **No** (no cover; the platforms use a frame of their own). This yes covers one cover of this film; another film, a second title or a redo asks again.
1. Only on the yes: the same command with `--add`, then `falkit plan check`, `falkit estimate --plan` and the loop of this skill. The guard asks again before the call is sent, as for any other request.
1. `falkit fetch`, then `falkit judge sheet PLAN --step cover-N` and the `physical-judge` agent with that sheet alone. Beside the general questions it asks whether the subject is inside the band, whether the faces and hands are sound at thumbnail size, whether the title reads exactly as given (or the picture carries no text), and whether each person matches their plate.
1. The judge may add `subject_box`, the box the subject fills as fractions of the picture. `falkit judge record` turns it into pixels of the file and keeps it in the record beside the file. Leaving it out is allowed; a reader that crops the cover then reports the crop as unchecked.
1. `falkit ledger export` marks the file with `files[].cover` (the title, the `subject_box` and the judge's `decision` with the tags of its findings as `codes`, kept or not) and `kept` on the file that passed, one for each cover request. Delivery reads the kept cover from there.

## When it fails

A cover sent back is a redo with a price, told to the user as for any picture (`references/retakes.md`). A title that is misspelled on a second try is not tried a third time: ask the user whether to make the cover with no text and put the title on it in Resolve (`resolve-fusion`).
