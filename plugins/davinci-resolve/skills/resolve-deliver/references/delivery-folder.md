# The delivery folder of a video

`dvr-deliver MASTER --film DIR` (the `platforms` profile, the default) writes one new folder for one video and fills it. It is the last step of an export; `--profile simple` is the other export, one plain file.

## What it writes

The folder is `DIR/delivery/NAME/`, where NAME is the master's file name without its suffix. It is made new on every run: when `NAME` exists the next run takes `NAME_v2`, then `NAME_v3`, and an earlier folder is never touched. The files inside are named for the platform:

| File                  | What it is                                                                                |
| --------------------- | ----------------------------------------------------------------------------------------- |
| `youtube_shorts.mp4`  | the vertical master delivered with the `youtube_shorts` preset                            |
| `instagram_reels.mp4` | the same with the `instagram_reels` preset                                                |
| `tiktok.mp4`          | the same with the `tiktok` preset                                                         |
| `youtube.mp4`         | only with `--horizontal WIDE`: the landscape cut as a plain file at its own size and rate |
| `upload.md`           | one file of upload notes for the whole folder (next section)                              |
| `PLATFORM_qc.txt`     | the report of that delivery: plan, recipe, QC and the platform's eight checks             |

Each vertical file is made by the same code as `--platform ID` and judged by the same eight checks, so a file passes here exactly when `dvr-verify FILE --platform ID` passes it. For these three platforms the `video` check adds the recipe's exact size (1080x1920), square pixels and exact 30 fps to the platform's own rows: a 29.97 fps post pass, a non-square pixel shape and a size cut from a work size that is not 9:16 all fail (`references/dvr-verify.md`). The landscape file has no preset behind it: only the plain QC judges it, and it is never a platform file.

## Covers

Every vertical platform gets `PLATFORM_cover.jpg` beside its file. Without `--cover` it is the frame of the cut at `--cover-at` (default 1 s). `--cover FILE` uses a picture for every platform, `--cover PLATFORM=FILE` for one; the named platform wins over the bare file, and a platform left out keeps the frame. (With `--profile simple`, `--cover FILE` still names the cover PNG to write.)

- A picture must be 9:16 to the pixel (a width within one pixel of height times 9/16), or within 1% of that ratio: models return such sizes (`google/nano-banana-2.1/edit` gave 768x1376 for 9:16 at 1K). A picture within 1% is trimmed evenly on its long side to exact 9:16 (768x1376 loses 5 rows off the top and 6 off the bottom, to 768x1365) before the scaling, and the run prints one `trim` line naming the pixels cut. The picture is scaled to 1080x1920, flattened to RGB and saved as JPEG quality 92. A picture further from 9:16 than 1% is refused before any file is made, with its size named: nothing is cropped or stretched here. Which pictures a model returns at 9:16 is UNTESTED.
- `--subject-box [PLATFORM=]X,Y,W,H` says where the subject sits in the cover, in whole pixels of the cover file from its top left. The caller copies it from `files[].cover.subject_box` (`x`, `y`, `w`, `h`) of the kept cover (`kept: true`) in the generation ledger, which is the single source; the command does not read the ledger. The box is converted with the probed size of the cover picture that was given, so a box that reaches past that picture is refused. When the cover is trimmed the box is shifted by the trim and clipped to what is left before the band check; a box wholly inside the trimmed part is refused. Instagram's profile grid shows the central 1080x1440 (rows 240 to 1680 of 1920, that is 0.125 to 0.875 of the height): inside, the notes say the band is checked; outside, the Instagram file fails (exit 1, files kept); with no box the notes say it is unchecked. A box only makes sense with a given `--cover`, since the box was measured on that picture. The grid crop itself is from the platform's help pages and UNTESTED here.
- `files[].cover.title` of the same ledger row is the text printed on the cover. It is not the upload title: `upload.md` shows the title from `listing.json`.
- TikTok's API takes a frame of the video, not an image, so the TikTok notes name the second of the frame (`--cover-at`, else 1 s) beside the image.

## upload.md

One file per folder. A table lists each platform's file, its QC line and its cover; then each platform has a section with what its upload screen asks for. The text fields (title or caption, description, hashtags, tags, default language, related video) are read from `DIR/delivery/listing.json`, the `upload-listing` file that publish-listing (`pubkit`) writes; a `contract_version` that is not 0.1.x, or a field of the wrong type, stops the run with the file and the field named, and the delivered files stay.

- **DECIDE** marks what the listing cannot know: made for kids, category, license, comments, remixing or duet, who can watch, trial reel, visibility and schedule, and a landscape thumbnail. Those are the owner's to choose at upload.
- The AI toggles are On for every platform, by the suite rule that every film this suite makes carries the label. A listing that says off is flagged DECIDE, not followed.
- With no `listing.json`, the file says so at the top and every text field reads DECIDE; the AI toggles stay On. A platform the listing has no target for gets the same DECIDE on its text fields and a line saying so.
- Nothing is uploaded and the notes never claim a label reached a viewer. Field names and limits of the upload screens are not re-checked here: UNTESTED.

## Runs and exits

- A file that fails a check is kept, the other platforms are still made, and the exit status is 1. The last line of the report reads `outcome FAILED` and each file's report says which check failed.
- A refusal (a master that is not 1080x1920 at 30 fps, too little free space) stops the run with status 2. A folder that was made and holds nothing is removed again; files already delivered stay.
- Nothing is overwritten and nothing is uploaded. `--cover-at SECONDS` and `--min-free-gib N` work as for one platform; `--json` and `--platform` do not.

MEASURED on 2026-11-08 with ffmpeg 6.1.1 on a 3.4 s grey master and a 3.4 s 1920x1080 one: the three vertical files and `youtube.mp4` were written, exit 0, `youtube.mp4` at 1920x1080 and the others at 1080x1920. Real uploads and the platforms' own checks are UNTESTED; a long master was measured once (one 120.5 s master).
