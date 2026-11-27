# mozg-video-plugins

Plugin marketplace `mozg-video` with six plugins for AI-generated video: `dramaturgy` (script and plan), `fal-media` (generation on fal.ai), `animation` (2D animation and 3D stage takes, no generative video), `davinci-resolve` (assembly), `ffmpeg-render` (headless ffmpeg render of the same manifest), `publish` (the upload text). `mozg-video-suite` is a bundle that installs all six. A plugin-level `CLAUDE.md` is not loaded by Claude Code, so rules for work on the suite live here.

## Layout

- `.claude-plugin/marketplace.json` — registry of the seven entries: the six plugins and the bundle.
- `plugins/<name>/` — one self-contained plugin each: `.claude-plugin/plugin.json`, `skills/`, `hooks/`, `bin/`, `src/`, `data/`, `tests/`.
- `contracts/` — the nine shared schemas (`production-package`, `series-bible`, `generation-plan`, `generation-ledger`, `assembly-manifest`, `review-page`, `song-analysis`, `upload-listing`, `film-viewing`), the review page with its helper, and shared code (`mediaprobe`, `mediarun`, `pagerender`, `weights`, vendored three.js). `tools/sync_contracts.py` copies each schema into the `data/contracts/` of the plugins that `contracts/consumers.json` lists, and the page and helper into each plugin it lists under `review-page writers`; never edit a copy by hand.
- `.mz/` — working notes (git-ignored).
- `CLAUDE.local.md` — folders that belong to one machine, such as the render volume and the test-video folder (git-ignored).

## Commands

```bash
make check      # ruff, mypy --strict, pytest, contract drift, plugin validate, pre-commit
make fmt        # format and auto-fix Python
python3 tools/lint_skills.py [--fix]   # skill anatomy, limits and emphasis caps; --fix writes the shared blocks and the reference tables of contents
claude plugin validate . --strict
```

## Rules

- A phase touches at most 5 files and ends with every check green, then one commit.
- Commit messages: at most 6 words, one line, no `Co-Authored-By`, no "Generated with" line, no other AI attribution. Never push; the maintainer publishes.
- Plugins never import each other. They share only files in `contracts/`. A test enforces it.
- The plugin that owns a contract defines its shape; writers elsewhere adapt. Every schema carries `contract_version` (semver): additions are minor, removals and renames are major.
- `dramaturgy` ships one hook, the PostToolUse refresh of the review page, which blocks nothing and always exits 0 (whether claude.ai and Cowork load it is UNTESTED); its `bin/dramakit` launcher is a plain script, and whether those hosts load a plugin with a `bin/` is UNTESTED. `fal-media` ships `bin/` on purpose, because its spend guard must not install where hooks do not run.
- Every number a plugin ships carries a source, a population and a date, and goes stale after 90 days. Untested claims stay marked UNTESTED.
- Vendor facts (prices, limits, model names) are re-fetched from the vendor's page on the day they are written into a skill or data file.
- A gate's display is the film's review page: the chat carries 5 to 10 lines and the path of the page, not the full message. The ask is `AskUserQuestion` with exactly Approve and Reject; silence or no answer is never an approval and stops the run as blocked.
- The fal budget cap, with the guard's confirm ask, is the spending consent: the price needs no separate yes before the first billable call. The estimate and the budget are shown, and setting or raising the cap is the user's.
- The plugin's fal server signs in through the browser, and the user's own user-scope `fal` server may carry a key header that the user set up; the plugin holds no key. A fal key is never a file in this repo, never read and never printed. A file that holds secrets is never read (`CLAUDE.local.md` names a machine's own).
- Resolve: never call `Delete*`, `Quit`, `CloseProject`, `ArchiveProject` or `RenderWithQuickExport`; render only under a Media Storage volume of Resolve (the folder is in `CLAUDE.local.md`), to a new name; compare the project name with the one the user named before every write, and write nothing when no name was given; verify output with `ffprobe`.
- Test videos that a person might open go to `<test-video folder>/<plugin>/<test-id>/` (the folder is in `CLAUDE.local.md`), never to the folder of real renders and never into the repo. They must look presentable: designed frames, a title and caption, a quiet audio bed, `yuv420p` H.264 with `+faststart`, no test patterns, no people in generated prompts. Each folder keeps an `INDEX.md`. Clips stay short and fixtures stay tiny.

## Code style

- Python 3.11+, strict typing everywhere, `Protocol` for structural typing, classes for related logic and plain functions for stateless helpers.
- Comments explain why, not what, in one or two lines. No section banners.
- Explicit error handling with specific messages; log decisions and boundaries, not hot paths.
- Public functions validate their inputs. Functions with more than four parameters take a params object.
- Tests check behavior and corner cases, are grouped by feature, and reuse fixtures. Tests that call the real `claude` CLI carry the `live_claude` marker, and tests that run a real model on fetched weights carry `live_ml`; both stay out of `make check`.
- Skills follow the mozg anatomy and are written with `mz-base:construct-skill`: `SKILL.md` of 100 to 150 lines and at most 20,000 characters, references of at most 400 lines, description of at most 250 characters, shaped as a capability, then "Use when", then "Not for" naming the sibling skill in `(use name)` (a hidden skill may skip "Not for"). `Input`, `References` and `Error Handling` are optional sections, in the guideline's order. References over 100 lines open with a table of contents that `tools/lint_skills.py --fix` writes; a generated reference gets it from its renderer. Prose carries no emphasis caps (NEVER, MUST, NOT and the like, listed in `tools/skill_emphasis.py`): a binding rule is written in lower case with its reason; acronyms, status tokens, placeholders, code and quotes keep their capitals.
- Text in docs, comments and commit messages is impersonal: no first person.
