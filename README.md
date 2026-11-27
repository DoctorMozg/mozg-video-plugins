![mozg-video](docs/images/banner-mozg-video.jpg)

# mozg-video-plugins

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

Requirements per plugin are in [docs/getting-started.md](docs/getting-started.md).

## Quick start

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

Version 0.44.2 of 2026-11-27 for all seven plugins. The marketplace, the six plugins and the bundle pass `claude plugin validate --strict`, and `make check` runs ruff, `mypy --strict`, the test suites, contract drift, validation and pre-commit. All of this is offline. What ran live, on what and when is in [docs/evidence.md](docs/evidence.md), and each release is in [CHANGELOG.md](CHANGELOG.md). Claims no person has checked yet are marked UNTESTED.

## Safety

- Resolve: a fail-closed hook blocks deletes, quits, unsafe renders and edits without a backup.
- fal.ai: hooks reserve a worst-case cost before every paid call, and with no budget set every billable call is denied. The budget cap is the spending consent. It prevents accidents and runaway loops and is not a security boundary.
- Gates: each opens the film's review page. Only an explicit Approve counts, and silence stops the run.
- Uploads: a file sent to fal's storage is public to anyone with its address. Prompts and media travel to `mcp.fal.ai` under [fal's privacy policy](https://fal.ai/privacy).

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

MIT, see [`LICENSE`](LICENSE). Vendored code, fonts and the models fetched at run time are listed in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

An independent project, not affiliated with or endorsed by fal.ai, Blackmagic Design or Anthropic. DaVinci Resolve is a trademark of Blackmagic Design.
