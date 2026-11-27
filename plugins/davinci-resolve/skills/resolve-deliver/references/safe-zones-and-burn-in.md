# Safe zones and captions burned in with ffmpeg

<!-- toc:start -->

## Contents

- What a safe zone is here, and how little is known
- The zones in the data
- The universal zone
- Burning the captions into the master
- Checking where the text landed
- Traps
- Not covered

<!-- toc:end -->

Provenance: the zones are rows of `<plugin>/data/platform-specs.json` (`<plugin>` is the plugin root as `SKILL.md` expands it), printed in the 'Safe zones' section of `references/platform-<id>.md` (the margins of the zone that covers the platform) and of `references/platform-specs.md` (which zone covers which platform, and the universal zone). The burn-in ran on 2026-10-21 and again on 2026-10-24 with ffmpeg 6.1.1-3ubuntu5 and its libass on a 3 s ProRes master (1080x1920, 30 fps, no Resolve); the frames were compared by pixels, never viewed on a platform. Burning in with Resolve's own subtitle settings is `resolve-render`; subtitle files, SRT timing and cue tables are `resolve-captions`. This reference is the styled burn-in as ffmpeg work after the master, which both skills leave here.

## What a safe zone is here, and how little is known

A safe zone is a margin, in pixels at 1080x1920, inside which text stays clear of the platform's own interface (account name, caption, buttons). Three facts limit it:

- Every number comes from an ADS page or from a third party's reading of an ads template. The data says on each row: "no platform publishes a zone for organic posts". A zone is a conservative planning figure for a post, with low confidence (`deliver-captions-burn-in-safe-zone`, UNTESTED).
- No tool checks text against a zone. `dvr-deliver` and `dvr-verify` never read them.
- A burned-in caption is the route because no Instagram organic or TikTok SRT upload was found (same ledger entry). Whether the platforms' own caption features would do the job is UNTESTED.

## The zones in the data

| Zone                     | Platforms                           | Source                               | Confidence | What the row is                                                                                                                                                                       |
| ------------------------ | ----------------------------------- | ------------------------------------ | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `meta_reels_ads`         | `instagram_reels`, `facebook_reels` | S4, and S5 for ads with a disclaimer | h          | A Meta ads page, as percentages of the frame                                                                                                                                          |
| `tiktok_ads_third_party` | `tiktok`                            | S14                                  | l          | A third party's reading of the in-feed ads template. TikTok publishes the template as downloads only. A separate wider right margin applies below y 840, where the action buttons sit |
| `youtube_shorts_ads`     | `youtube_shorts`                    | S20 (evidence: report)               | h          | A Google Ads page, from a report that was not re-read                                                                                                                                 |
| none                     | `x`, `linkedin`                     |                                      |            | No page states a zone                                                                                                                                                                 |

The pixel values are in the section 'Safe zones' of the file of the platform (`references/platform-<id>.md`); `references/platform-specs.md` lists which zone covers which platform. They are not copied here, so that the generated files stay the only place for them.

## The universal zone

The data also holds one zone that fits every platform: the widest margin on each side over all zones, with the disclaimer margin left out. At 1080x1920 it is 288 px from the top, 672 from the bottom, 120 from the left and 300 from the right, confidence `l` (read from the section 'Safe zones' of `references/platform-specs.md` when the files were generated on 2026-10-24). Text inside it is clear of all three zones.

The 300 on the right comes from the TikTok row below y 840. The ledger entry `deliver-captions-burn-in-safe-zone` gives the same zone since 2026-10-24; before, it named 192 px, the YouTube ads margin. If the generated files show other numbers, they win and the style below is recomputed with the formula in the next section.

## Burning the captions into the master

The order is: master, burn-in to a new captioned master, then `dvr-deliver` on the captioned master. The caption is then part of every delivered file and of the QC.

`force_style` margins are in the units of libass' script grid, which for an SRT file measured as 384 wide and 288 high, not in pixels of the picture. At 1080x1920 one vertical unit is 1920 / 288 = 6.667 px and one horizontal unit is 1080 / 384 = 2.8125 px (MEASURED on 2026-10-21: the box of the text matched the conversion). For the universal zone:

| Margin             | Zone | Smallest whole units | Used | Pixels |
| ------------------ | ---- | -------------------- | ---- | ------ |
| `MarginV` (bottom) | 672  | 672 / 6.667 = 100.8  | 103  | 686.7  |
| `MarginL`          | 120  | 120 / 2.8125 = 42.7  | 44   | 123.8  |
| `MarginR`          | 300  | 300 / 2.8125 = 106.7 | 108  | 303.8  |

`Alignment=2` is bottom centre. `FontSize=8` is 8 x 6.667 = 53 px. The top margin needs no value: the text sits near the bottom.

```bash
MASTER=src/master.mov
SRT=burnin/captions.srt
OUT=burnin/master_captioned.mov
STYLE="Alignment=2,MarginV=103,MarginL=44,MarginR=108,FontSize=8,Outline=0.5"
ffmpeg -nostdin -v error -n -i "$MASTER" \
  -vf "subtitles=f=$SRT:force_style='$STYLE'" \
  -map 0:v:0 -map 0:a:0 -c:v prores_ks -profile:v 3 -pix_fmt yuv422p10le -c:a copy "$OUT"
```

Replace the first three lines (the master, the SRT, a new output name). Result on the test master (2026-10-24): exit 0, ProRes HQ, 10-bit 4:2:2, 23 MB for 3 s. The colour tags carried over unchanged (bt709, bt470m, bt709) and the PCM stream hashed the same as the master's. Then:

```bash
dvr-deliver burnin/master_captioned.mov out/NAME.mp4 --platform youtube_shorts
```

It exited 0 with 7 pass and 1 skip, and the caption stood in the same place in the delivered frame (box x 224 to 678, y 1185 to 1226 at frame 24).

On 2026-11-19 the burn-in ran with ProRes Standard and 4444 (prores_ks reports yuv444p12le for 4444) and with `FontName`, `PrimaryColour`, `OutlineColour`, `BorderStyle`, `Bold`, `Italic` and `Shadow`: the caption stayed inside the zone.

What the run did not cover, all UNTESTED: another ProRes profile than HQ, Standard and 4444; fonts, colours and boxes through `force_style` fields other than the six used (a look of its own is a `FontName`, colour and border change on the same line, never run); an `.ass` file; an SRT path with a colon, comma, quote, space or bracket, which needs escaping at two levels in the filter graph (the test path had none); and an SRT exported from a Resolve timeline, whose first cue may count from the timeline start instead of the first frame of the master: compare the first cue with the frame that shows it. Run `df` first: each captioned master is another full ProRes file (a 26 s ProRes 422 HQ master was 709 MB in the project record). The file is never written over the master.

## Checking where the text landed

The zone is a rectangle: x from 120 to 780 (1080 minus 300) and y from 288 to 1248 (1920 minus 672). The check takes one frame from the master and one from the captioned master, subtracts them and prints the box of what differs by 40 levels or more. Choose the frame of the longest cue, a few frames after its start.

```bash
PLAIN=src/master.mov
CAPTIONED=burnin/master_captioned.mov
TMP=$(mktemp -d)
for FRAME in 24 60; do
  ffmpeg -nostdin -v error -i "$PLAIN" -vf "select='eq(n,$FRAME)'" -fps_mode passthrough -frames:v 1 -update 1 "$TMP/plain_$FRAME.png"
  ffmpeg -nostdin -v error -i "$CAPTIONED" -vf "select='eq(n,$FRAME)'" -fps_mode passthrough -frames:v 1 -update 1 "$TMP/captioned_$FRAME.png"
  echo -n "frame $FRAME: "
  ffmpeg -nostdin -i "$TMP/plain_$FRAME.png" -i "$TMP/captioned_$FRAME.png" \
    -filter_complex "blend=all_mode=difference,format=gray,bbox=min_val=40" -f null - 2>&1 |
    grep -o "x1:[0-9-]* x2:[0-9-]* y1:[0-9-]* y2:[0-9-]*" | tail -1
done
echo "scratch frames in $TMP"
```

Replace the first two lines and the frame numbers. Result on 2026-10-24:

```text
frame 24: x1:224 x2:678 y1:1185 y2:1226
frame 60: x1:138 x2:759 y1:1185 y2:1235
```

Both boxes lie inside the zone (x1 at least 120, x2 at most 780, y1 at least 288, y2 at most 1248). Control: frame 3, before the first cue, printed nothing after `frame 3:`. The script leaves the PNG frames in the temporary folder it prints. Look at one with the Read tool when the claim is about the look of the text, and leave the folder for the user to remove.

The test master's picture is flat. On a busy picture the difference box can include pixels the burn-in did not draw if the two frames are not the same frame: the `select` must name the same index in both files.

## Traps

| Trap                                                                                                                                                                                                                               | Measured   | Ledger id                                                |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- | -------------------------------------------------------- |
| `-ss` before `-i` together with the `subtitles` filter shows no caption: the box printed nothing, while `-ss` after `-i` printed the box of frame 24 (2026-10-24). Pick the frame with `select` as above                           | MEASURED   | no entry                                                 |
| libass draws a percent sign as typed: the cue `A second caption, 100% sure` came out intact. The percent trap belongs to `drawtext`, which expands `%{...}`; for any text a script did not write itself use `expansion=none` there | MEASURED   | `deliver-drawtext-expands-percent-sequences`, WORKAROUND |
| Margins in `force_style` are script-grid units (384 x 288 for SRT), not pixels                                                                                                                                                     | MEASURED   | no entry                                                 |
| Text placed by eye lands inside a zone that is itself low confidence                                                                                                                                                               | RESEARCHED | `deliver-captions-burn-in-safe-zone`, UNTESTED           |

## Not covered

- Organic safe zones: no page states one.
- How any platform draws its interface over the picture: nothing was uploaded (`deliver-platform-ingest-not-run`, UNTESTED).
- Caption styling beyond the six style fields above, and word-by-word highlights (`resolve-captions` lists the highlight as UNTESTED).
- Text+ titles and lower thirds: `resolve-fusion`.
