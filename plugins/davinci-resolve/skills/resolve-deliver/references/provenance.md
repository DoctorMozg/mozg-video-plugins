# Provenance: the manifest field, file tags and platform AI labels

<!-- toc:start -->

## Contents

- What this skill does with labels, and what it leaves to the user
- The manifest field `disclosure`
- What the delivery tools do to a label in the file
- Putting a container label back after delivery
- What the platforms say about AI content (read on 2026-10-24)
- Machine-readable marking and the EU rule
- Uploading
- Not covered

<!-- toc:end -->

Provenance: the tag results were measured on 2026-10-21 and again on 2026-10-24 with ffmpeg 6.1.1-3ubuntu5 on a 3 s test master, no Resolve involved. The manifest results are from `dvr-manifest check` on the example of the contract and on two changed copies (2026-10-24). The platform statements come from the public pages listed below, each fetched on 2026-10-24 through a page reader that returns a summary of the page, not its raw text: the wording quoted here is the summary's and is RESEARCHED, never MEASURED. `<plugin>` is the plugin root as `SKILL.md` expands it.

## What this skill does with labels, and what it leaves to the user

| Task                                                            | Who does it                                                                                                    |
| --------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Say what a label is for and which platform asks for one (below) | This skill, as information                                                                                     |
| Decide that a given video needs a label                         | The suite rule for films this suite makes: on, as `upload.md` says; any other file, the user. Not legal advice |
| Set the label in the platform's upload screen                   | The user, by hand, after the file is delivered                                                                 |
| Keep a container tag on the delivered file                      | This skill, with the script below, and only when the user wants the tag kept                                   |
| Sign the file with C2PA                                         | Nobody here: no C2PA tool is installed, UNTESTED                                                               |
| Upload                                                          | Nobody here: see 'Uploading'                                                                                   |

## The manifest field `disclosure`

`project.disclosure` of the assembly manifest (`<plugin>/data/contracts/assembly-manifest.schema.json`, the same file as `contracts/assembly-manifest/schema.json` in the repository) is an object with two keys:

| Key            | Type              | Meaning                                                                   |
| -------------- | ----------------- | ------------------------------------------------------------------------- |
| `ai_generated` | boolean, required | Whether the video holds generated material                                |
| `markers`      | boolean, optional | The schema does not say what it means, and no tool in the plugin reads it |

No other key is allowed. MEASURED with `dvr-manifest check` on 2026-10-24:

| Manifest                                                       | Result                                                                                                                             | Exit                     |
| -------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- | ------------------------ |
| The contract's example `generated-short.json`                  | `ok`                                                                                                                               | 0                        |
| `ai_generated` false, with shots whose `origin` is `generated` | `warn /project/disclosure/ai_generated disclosure_mismatch: ai_generated is false, but shot 's01' has origin generated and 3 more` | 0, and 1 with `--strict` |
| A third key (`label`) in `disclosure`                          | `fail /project/disclosure schema.additionalProperties`: `'label' was unexpected`                                                   | 1                        |

`dvr-manifest bind` writes the field: `ai_generated` is true for generated shots unless `--no-ai` is given.

`dvr-deliver` and `dvr-verify` take no manifest. Their help texts do not mention one, and no `manifest` or `disclosure` reader exists in the delivery or verify modules (code read on 2026-10-24). The field therefore changes nothing in a delivered file and nothing in a verdict. It is a record for people and for `dvr-manifest check`. A skill that needs the label in the file writes it itself (next section).

## What the delivery tools do to a label in the file

MEASURED on 2026-10-24. The test master carries the free-form tag `AIGC={"Label":"1","ContentProducer":"demo"}` and a `title`. The tag is the kind generators such as Kling write (`deliver-ffmpeg-strips-provenance-tags`, WORKAROUND); the value above is made up for the test.

| Step                                                | `title` | `AIGC`  |
| --------------------------------------------------- | ------- | ------- |
| The master                                          | present | present |
| `dvr-deliver MASTER OUT` (plain delivery)           | kept    | dropped |
| `dvr-deliver MASTER OUT --platform instagram_reels` | dropped | dropped |
| `dvr-deliver MASTER OUT --profile review`           | kept    | dropped |
| `dvr-render review MASTER` (the review copy)        | dropped | dropped |

Reasons, from the ledger and the encode lines logged with `-v`: ffmpeg drops a free-form mp4 tag unless `-movflags +use_metadata_tags` is given (`deliver-ffmpeg-strips-provenance-tags`), and the platform recipe adds `-map_metadata -1` to keep the metadata minimal, which drops every tag of the master with or without that flag (`deliver-map-metadata-drops-master-tags`, WORKAROUND). Both are deliberate in the recipe. The reports of both runs say nothing about the tags that were lost. The two review rows were measured on 2026-11-02 with the same tags on a 3 s 64x36 ProRes master: the review profile encodes as the plain delivery does, and the review copy drops every tag on purpose, because it is a file to listen to, never one to upload. No delivery tool writes a label; the script in the next section puts it back on the delivered file. Whether Resolve itself passes such a tag from an input to a render is UNTESTED.

The reader of this file therefore reads the tag from the master before the delivery and again from the delivered file after it:

```bash
ffprobe -v error -show_entries format_tags -of default=noprint_wrappers=1 /abs/path/file.mp4
```

## Putting a container label back after delivery

The label goes on as a last step, as a stream copy of the finished platform file. The picture and the sound are not re-encoded. Show the script to the user first and give the output its own new name.

```bash
SOURCE=src/master_tagged.mov
DELIVERED=out/rel_instagram_reels.mp4
OUT=out/labelled_script.mp4
LABEL=$(ffprobe -v error -show_entries format_tags=AIGC -of default=noprint_wrappers=1:nokey=1 "$SOURCE")
ffmpeg -nostdin -v error -n -i "$DELIVERED" -map 0 -c copy \
  -movflags +faststart+negative_cts_offsets+use_metadata_tags -use_editlist 0 -write_tmcd 0 \
  -metadata "AIGC=$LABEL" "$OUT"
```

Replace the first three lines: the labelled master, the delivered platform file, a new output name. The flags after `-c copy` repeat the container flags of the platform recipe and add `+use_metadata_tags`.

Result on 2026-10-24: exit 0. The `AIGC` tag read back with the same value. `dvr-verify OUT --platform instagram_reels` still exited 0 (`result: ok, 8 checks (6 pass, 0 warn, 0 FAIL, 2 skip)`). The video packets and the audio packets of OUT hash the same as those of the delivered file (the md5 comparison of recipe 8 in `resolve-verify`, `references/ffmpeg-recipes.md`). Run the same read-back on every real file; the result above holds for a 3 s test file only.

C2PA: no C2PA tool is installed and no C2PA box was written or read, so whether a signed manifest survives `dvr-deliver` is UNTESTED. The ledger advice is to apply C2PA after the last encode (`deliver-ffmpeg-strips-provenance-tags`).

## What the platforms say about AI content (read on 2026-10-24)

None of these pages was checked against the behaviour of the upload screen: no upload was made.

| Platform            | What the page says                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | Page and date shown                                                                                                     | Status                                                                                                         |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| YouTube             | Creators must disclose realistic content that is altered or synthetic during upload, in YouTube Studio, setting `AI use` under `Attributes`. The page lists realistic cases (a real person made to say or do something they did not, altered footage of a real event or place, a realistic scene that did not occur, music that is the main focus). It exempts clearly unrealistic content and minor aesthetic edits. YouTube adds a label itself for its own AI tools, for content with C2PA metadata and for content it detects, and such a label cannot be changed. Repeated non-disclosure can bring a label added by YouTube, removal, or suspension from the Partner Program. Disclosing alone does not limit reach or earnings. Shorts are not named | `support.google.com/youtube/answer/14328491`, no date on the page                                                       | RESEARCHED. `deliver-youtube-ai-disclosure-label`, UNTESTED                                                    |
| TikTok              | "We require creators to label" realistic AI-generated or significantly edited content; unlabelled content "may be removed, restricted, or labeled by our team". The page names no label text and no C2PA.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | `tiktok.com/community-guidelines/en/integrity-authenticity`: released 2026-08-25, effective 2026-09-24                  | RESEARCHED                                                                                                     |
| TikTok              | Labelling tools plus detection models. C2PA Content Credentials are read and added to TikTok-made AI content. "Invisible watermarking" is in testing. Labels "may be removed when content is reuploaded or edited elsewhere"                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                | `newsroom.tiktok.com/more-ways-to-spot-shape-and-understand-ai-content`, shown date 2025-11-19                          | RESEARCHED. The sentence on removal reads as general; whether it covers a label made from C2PA is an inference |
| TikTok              | Content from other platforms is labelled automatically only when it carries Content Credentials metadata                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `newsroom.tiktok.com/en-us/partnering-with-our-industry-to-advance-ai-transparency-and-literacy`, 2024-05-09            | RESEARCHED, dated 2024                                                                                         |
| TikTok              | The creator setting `AI-generated content` under `More options`, and an automatic C2PA label the poster cannot strip                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | The help-centre article did not load. A web-search summary said so                                                      | UNTESTED                                                                                                       |
| Instagram, Facebook | "We'll require people to use this disclosure and label tool when they post organic content with a photorealistic video or realistic-sounding audio that was digitally created or altered"; penalties may apply. The post names the `AI generated` information in the C2PA and IPTC standards as a signal                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `about.fb.com/news/2024/02/labeling-ai-generated-images-on-facebook-instagram-and-threads`, 2024-02-06                  | RESEARCHED, dated 2024                                                                                         |
| Instagram, Facebook | The label reads `AI info` (it replaced `Made with AI`). It is added when Meta detects "industry standard AI image indicators" or when people disclose it. The page states no obligation and no penalty                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | `transparency.meta.com/governance/tracking-impact/labeling-ai-content`, updated 2025-02-19; newsroom post of 2024-04-05 | RESEARCHED                                                                                                     |
| Instagram           | Where the disclosure control sits in the upload flow                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | The Instagram help-centre article was not found. `help.instagram.com/407718162047721` is about Threads                  | UNTESTED                                                                                                       |

Statements to hand to the user as they are, without upgrading them:

- A platform label can come from the file itself (C2PA at YouTube and TikTok, C2PA and IPTC at Meta) and then the poster may be unable to remove it. Whether the file carries such data is the user's choice, made on purpose before delivery (`deliver-youtube-ai-disclosure-label`).
- The container tag from the section above is not named by any of these pages. Whether any platform reads it is UNTESTED.
- The pages change. Fetch them again before relying on one for a new job, and say the date.

## Machine-readable marking and the EU rule

RESEARCHED on 2026-10-24: the European Commission page `digital-strategy.ec.europa.eu/en/factpages/quick-facts-transparency-rules-ai-systems` (last update 2026-07-29) says the transparency rules of the AI Act apply from 2026-08-02. Providers of generative systems must mark synthetic audio, image, video and text in a machine-readable way and make it detectable. Deployers must disclose deepfakes with a clear label. A grace period for the marking runs to December 2026 for systems first offered before the start date. Earlier deepfakes need no retroactive label, though it is encouraged. A voluntary Code of Practice on the transparency of AI-generated content was published in June 2026.

Whether a pipeline that makes video for third parties counts as a provider, and which of its files count as deepfakes, is an open legal question (`deliver-eu-ai-act-art50-marking`, UNTESTED). The skill records the facts and does not conclude. When the user asks for a machine-readable mark, the options named here are the container tag above and C2PA, which is UNTESTED; the choice and the legal reading are the user's.

## Uploading

Never upload. This skill ends with a file on disk and a verdict. Resolve itself can send a finished render to an online account: `QuickExportRenderSettings.EnableUpload` and render presets with an upload target (`deliver-upload-presets-publish-render`, UNTESTED, destructive). The guard denies both (rule G5 in `resolve-entry`, `references/guard-rules.md`). A request to post the video gets the path of the delivered file and the note that the upload, the caption and the label are the user's steps. A render preset named after a platform is never loaded to get a platform file; `dvr-deliver --platform` makes that file with ffmpeg and a preset of the data file.

## Not covered

- Whether a label, a tag or a C2PA box reaches the viewer on any platform: no upload was made.
- The Instagram upload screen, the TikTok setting name and the YouTube Shorts flow: UNTESTED, see the table.
- C2PA signing or reading, IPTC fields, XMP, and a watermark: no tool for them is installed here.
- Legal advice, and the meaning of `disclosure.markers`.
