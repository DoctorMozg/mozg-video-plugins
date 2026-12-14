![mozg-video](docs/images/banner-mozg-video.jpg)

# mozg-video-plugins

<p align="center">
  <a href="https://github.com/DoctorMozg/mozg-video-plugins/releases"><img src="https://img.shields.io/github/v/release/DoctorMozg/mozg-video-plugins?sort=semver&amp;logo=github&amp;label=release&amp;style=flat" alt="GitHub release" /></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Claude%20Code-A44716?style=flat&amp;logo=claude" alt="Claude Code" /></a>
  <a href="plugins/fal-media/README.md"><img src="https://img.shields.io/badge/fal.ai-6445A3?style=flat" alt="generation: fal.ai" /></a>
  <a href="plugins/ffmpeg-render/README.md"><img src="https://img.shields.io/badge/FFmpeg-126B67?style=flat&amp;logo=ffmpeg" alt="render: FFmpeg" /></a>
  <a href="plugins/davinci-resolve/README.md"><img src="https://img.shields.io/badge/DaVinci%20Resolve-1D5EAA?style=flat" alt="edit: DaVinci Resolve" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-1D5EAA?style=flat" alt="License: MIT" /></a>
</p>

Claude Code plugins for AI-generated video, from the first idea to a finished edit and its upload text. Each plugin works alone, and together they share versioned JSON contracts instead of code.

```mermaid
flowchart TB
    idea(["idea or song"]) --> drama
    clips(["filmed clips"]) -. "dvr-probe report" .-> drama
    drama["<b>dramaturgy</b><br>brief, story, cast, script, shots, sound"]
    drama -- "generation plan" --> fal["<b>fal-media</b><br>plan check, spend guard, run, fetch"]
    drama -- "animated shots" --> anim["<b>animation</b><br>2D scenes, 3D stages, takes"]
    drama -- "manifest skeleton" --> bind
    fal -- "ledger + files" --> bind
    anim -- "ledger + takes" --> bind
    bind(["bound manifest"]) --> ff["<b>ffmpeg-render</b><br>headless master + review file"]
    bind --> dvr["<b>davinci-resolve</b><br>conform, grade, captions, render, delivery"]
    ff --> pub
    dvr --> pub["<b>publish</b><br>titles, descriptions, captions"]
```

The dashed arrow is filmed footage: `dvr-probe` reads the clips and dramaturgy plans the edit from its report. Dramaturgy writes plans without generating anything, fal-media runs any plan, and both renderers take any bound manifest, built or hand-written. [docs/workflows.md](docs/workflows.md) walks each route.

<p align="center"><img src="docs/images/gifs/pipeline.gif" alt="The prompt to plan a 60 second sourdough explainer is typed, then a gold bead runs through eight stations, drama-brief, drama-story, drama-script, drama-shots, fal-plan, fal-run, ff-render and publish-listing, each pinned with its plugin, and ends at delivery/listing.md marked written" width="100%"></p>

## Plugins

| Plugin                                                 | What it does                                                                                              |
| ------------------------------------------------------ | --------------------------------------------------------------------------------------------------------- |
| [`dramaturgy`](plugins/dramaturgy/README.md)           | Script, pacing, cast, camera and sound plan for 30 s to 5 min video, with checks and a production package |
| [`fal-media`](plugins/fal-media/README.md)             | Generation on fal.ai with a spend guard, a ledger and resumable plans                                     |
| [`animation`](plugins/animation/README.md)             | 2D cutout animation and 3D stage takes drawn locally, no generative video                                 |
| [`davinci-resolve`](plugins/davinci-resolve/README.md) | Guarded control of DaVinci Resolve Studio: conform, grading, captions, delivery                           |
| [`ffmpeg-render`](plugins/ffmpeg-render/README.md)     | Headless render of a bound manifest with ffmpeg, and reels cut from footage                               |
| [`publish`](plugins/publish/README.md)                 | Upload text of a finished film, checked against the film and each platform's limits                       |
| [`mozg-video-suite`](plugins/mozg-video-suite)         | Bundle that installs the six above                                                                        |

<p align="center"><img src="docs/images/gifs/animkit-dogfood.gif" alt="An excerpt of a bouncing-ball scene is typed as JSON on the left and passes animkit's check, then the take that animkit render drew from that file plays on the right: a gold ball that arcs, bounces and squashes" width="100%"></p>

The take in the GIF above is real `animkit` output. The ffmpeg-render plugin's `ffkit` drew all four GIFs in this README from HTML pages in [docs/images/gifs/src](docs/images/gifs/src).

Requirements per plugin are in [docs/getting-started.md](docs/getting-started.md).

## Quick start

<p align="center"><img src="docs/images/gifs/quick-start.gif" alt="The commands to add the mozg-video marketplace and install mozg-video-suite are typed, six plugin rows show installed, and the first prompt, a sourdough explainer, loads the drama-brief skill" width="100%"></p>

```bash
claude plugin marketplace add DoctorMozg/mozg-video-plugins
claude plugin install mozg-video-suite@mozg-video --scope project
```

Run the install inside the folder where the video work happens. `--scope project` keeps the plugins, and their guards, to that folder. A local clone works too: `claude plugin marketplace add /path/to/mozg-video-plugins`.

Restart Claude Code, then try a first prompt:

```text
Plan a 60 second explainer about how sourdough rises. Start with the brief.
```

The `drama-brief` skill loads from its description and interviews you. To generate clips, run `/fal-media:fal-init` once for the sign-in and a spend budget. Linux only, see [docs/getting-started.md](docs/getting-started.md) for platforms and first runs of the other plugins.

## Status

Version 0.49.0 of 2026-12-03 for all seven plugins. The marketplace, the six plugins and the bundle pass `claude plugin validate --strict` apart from its claude.ai `bin/` warning, and `make check` runs ruff, `mypy --strict`, the test suites, contract drift, validation and pre-commit. All of this is offline. What ran live, on what and when is in [docs/evidence.md](docs/evidence.md), and each release is in [CHANGELOG.md](CHANGELOG.md). Claims no person has checked yet are marked UNTESTED.

## Safety

- Resolve: a fail-closed hook blocks deletes, quits, unsafe renders and edits without a backup.
- fal.ai: hooks reserve a worst-case cost before every paid call, and with no budget set every billable call is denied. The budget cap is the spending consent. It prevents accidents and runaway loops and is not a security boundary.
- Gates: each opens the film's review page. Only an explicit Approve counts, and silence stops the run.
- Uploads: a file sent to fal's storage is public to anyone with its address. Prompts and media travel to `mcp.fal.ai` under [fal's privacy policy](https://fal.ai/privacy).

<p align="center"><img src="docs/images/gifs/spend-guard.gif" alt="With no budget a billable call reaches the spend guard and is denied; after falkit budget set --total 20 the call reserves its worst case in the ledger, the gate opens, a gold trace carries the call to fal.ai, and the result comes back verified" width="100%"></p>

Details are in [docs/safety.md](docs/safety.md).

## Documentation

| Page                                               | Covers                                                            |
| -------------------------------------------------- | ----------------------------------------------------------------- |
| [docs/getting-started.md](docs/getting-started.md) | Requirements, install, scopes, first run per plugin, updating     |
| [docs/workflows.md](docs/workflows.md)             | End-to-end routes: generated film, footage, animation, ad, series |
| [docs/safety.md](docs/safety.md)                   | Guards, budget consent, gates, uploads, privacy                   |
| [docs/contracts.md](docs/contracts.md)             | The shared schemas and code, and who owns, writes and reads each  |
| [docs/evidence.md](docs/evidence.md)               | What was measured, the evidence rule and UNTESTED marks           |
| [docs/troubleshooting.md](docs/troubleshooting.md) | Guard refusals, missing tools, update gotchas                     |

The full index is [docs/README.md](docs/README.md).

## Contributing

Working rules, setup and checks are in [`CONTRIBUTING.md`](CONTRIBUTING.md). In short:

```bash
pip install --group dev    # pip 25.1 or newer
make check
```

Report vulnerabilities as described in [`SECURITY.md`](SECURITY.md).

## License

[MIT](LICENSE). Vendored code, fonts and the models fetched at run time are listed in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

An independent project, not affiliated with or endorsed by fal.ai, Blackmagic Design or Anthropic. DaVinci Resolve is a trademark of Blackmagic Design.
