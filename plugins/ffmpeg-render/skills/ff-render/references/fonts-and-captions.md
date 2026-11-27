# Fonts and burned-in text

The plugin ships 54 static faces of open-licence families (SIL OFL 1.1), all with Latin and Cyrillic: a baseline for any language written in those two scripts, not a limit. Another script (Greek, Arabic, Devanagari, CJK and so on) needs a font that covers it: put the static `.ttf` or `.otf` in a folder of its own and pass that folder as `--fontsdir`; `ffkit fonts check` then resolves names against that folder alone. `ffkit fonts list` prints them by role with the exact name to write; `data/font_roster.json` records the file, licence, source commit, hash and whether a face was instanced or subset. The fonts folder is `data/fonts/` beside the plugin sources; point libass at it with `fontsdir`.

## Roster by role

| Role              | Families (weights shipped)                                                                                                   |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `caption_heavy`   | Montserrat, Rubik, Golos Text, Onest, Inter (700 to 900), Nunito (800, 900)                                                  |
| `caption_clean`   | Manrope (500 to 800), PT Sans (400, 700), Nunito                                                                             |
| `condensed_title` | Oswald (500, 700), Roboto Condensed (700, 900), Alumni Sans (700, 900), Yanone Kaffeesatz (500, 700), Tektur Condensed (900) |
| `display`         | Tektur (700), Russo One, Unbounded (700, 900), Dela Gothic One, Rubik Mono One                                               |
| `retro`           | Press Start 2P, Exo 2 (700, 900), Play (400, 700), Rubik Mono One                                                            |
| `script`          | Lobster, Pacifico, Marck Script, Bad Script                                                                                  |
| `handwritten`     | Caveat (700), Amatic SC (700), Neucha, Marck Script, Bad Script, Pangolin                                                    |
| `labels`          | Inter, Manrope, PT Sans, Play, Jost (500, 700)                                                                               |
| `serif`           | PT Serif (400, 700)                                                                                                          |

How to pick: a role from the brief's tone first (a loud caption, a quiet one, a title, a hand-made label), then one family, then one weight, and keep it for the whole film. Two families at most: one for captions, one for titles or labels. Say the choice in words before any file is written.

## The naming rule

libass matches the requested name, case-insensitively, against the family (name ID 1), full (ID 4) and PostScript (ID 6) names of the faces in the fonts folder. The shipped weights are separate static files, so the weight is part of the name and `Bold` stays off:

```
Style: Cap,Montserrat Black,112,...,0,...     Fontname "Montserrat Black", Bold field 0
```

`Montserrat` with Bold -1 asks for a face named `Montserrat`, which does not exist. libass has no variable-font support; it renders a variable file at its default instance and fakes bold. Only static files are shipped for that reason. A `\fn` override follows the same rule.

A missing name does not fail: libass falls back to a system font without a word. A user's own installed variable font of the same family wins over the shipped static one: with a variable Montserrat installed (ffmpeg 6.1.1 libass, fontconfig, 2026-11-19) libass answered `Montserrat Black` from the variable file, not from the fonts folder. On that build the weight came out right (fontconfig names the instance, wght 900); a wrong weight was seen once on another setup and is UNTESTED here. The checks below report the substitution either way. Two checks:

- `ffkit fonts check FILE.ass [--fontsdir DIR]` reads every style and `\fn` name and fails when no face of the folder answers to it. With `--fontsdir` only that folder is searched, as libass will search it.
- `ffkit fonts check FILE.ass --render` also renders the file once at a small size with ffmpeg's verbose log and fails when a request was answered by a file outside the folder. It depends on the `fontselect:` log line of libass 0.17.1; on another build without that line it stops with a message and the static check is all there is. `ffkit render` of a reel with captions does both for the burn: it checks the ASS file against the fonts folder (the shipped one unless `fonts_dir` is set) before ffmpeg runs, runs the guard and every burning ffmpeg with `ffkit.fonts.isolated_env`, and refuses the render when a face came from outside the folder. A command of your own that burns with libass should do the same.

## Text size and safe zones

At PlayRes 1080x1920: heavy caps read at 70 to 100 px by vendor guidance, and one vertical video showed 78 too small and a 112 px heavy face with outline 7 and shadow 5 reading well. Those figures come from that one video, judged by eye, and are UNTESTED on other footage, languages and caption lengths. A style preset is a named look to start from (heavy caps, clean sentence case, heavy comic, title box, handwritten label, accent line), not a measured standard; change size and margins to the footage.

Safe zones come from third-party guides that disagree (`data/text_styles.json` lists them under `safe_zones`, with the preset values); all of it is UNTESTED:

| Preset            | Alignment | MarginV | MarginL, MarginR | Note                                       |
| ----------------- | --------- | ------- | ---------------- | ------------------------------------------ |
| `caption_default` | 2         | 600     | 90               | at most two lines                          |
| `caption_ad_safe` | 2         | 680     | 90               | for paid placement, which hides more       |
| `title_top_third` | 8         | 270     | 90               | titles stay in the top third, below 270 px |

Keep a caption to two lines. Where a platform's guide gives a larger figure, the larger one wins.

## Style presets

`data/text_styles.json` holds named styles built on the roster, one look each; `ffkit captions cards WORDS --out FILE.ass --style NAME` takes any of them. A style names a safe zone (`zone`) and takes its margins from it; `text_case` is `upper` or `keep`; `card` (`max_words`, `max_chars`) sets the caption card limits of a style, which the `cards` flags override (`caption_comic` holds two words).

| Style                        | Look                                                          | Font and size           | Zone              |
| ---------------------------- | ------------------------------------------------------------- | ----------------------- | ----------------- |
| `caption`                    | heavy caps, pink keyword (the first preset)                   | Montserrat Black 112    | `caption_default` |
| `caption_heavy_caps`         | heavy caps, thick outline, yellow keyword                     | Montserrat Black 100    | `caption_default` |
| `caption_heavy_caps_ad_safe` | the same, raised for paid placement                           | Montserrat Black 100    | `caption_ad_safe` |
| `caption_clean`              | sentence case, thin outline, no pop                           | Inter Bold 78           | `caption_default` |
| `caption_comic`              | heavy rounded caps, thick outline and shadow                  | Rubik Black 108         | `caption_default` |
| `title_box`                  | title on a dark box (`BorderStyle` 3, the outline is the box) | Montserrat ExtraBold 84 | `title_top_third` |
| `label_handwritten`          | handwritten label in the top third                            | Caveat Bold 96          | `title_top_third` |
| `accent_line`                | one small condensed line above a caption                      | Oswald Bold 64          | own margins       |

The sizes were judged by eye on one vertical video with one language and are UNTESTED on other footage, languages and caption lengths; widen or shrink to the footage. To add a style, add an entry to the file (the writer is shared); to use a font that is not shipped, name its family in `font` and pass its folder as `fontsdir`.

## Licences

Every family keeps its `OFL.txt` in `data/font_licenses/`, outside the fonts folder so that libass reads only fonts there. PT Sans, PT Serif and the few other families that carry a Reserved Font Name ship as the upstream files, unmodified; the other faces are instances or Latin and Cyrillic subsets, which the licence allows when it travels with them. `scripts/build_fonts.py` rebuilds the folder from the pinned google/fonts commit and checks each source against the recorded hash.
