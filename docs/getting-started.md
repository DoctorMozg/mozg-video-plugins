# Getting started

Requirements, install, the first run of each plugin and how to update. Back to the [docs index](README.md) or the [root README](../README.md).

## Requirements

| Plugin            | Needs                                                                                                                                                 |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `dramaturgy`      | Claude Code, Python 3.11+                                                                                                                             |
| `fal-media`       | Linux, Claude Code 2.1.295+, a fal.ai account, Python 3.11+, ffprobe. The measures need numpy, opencv-contrib-python and mediapipe                    |
| `animation`       | Python 3.11+, ffmpeg, Chrome or Chromium. Rhubarb Lip Sync 1.14.0 for lip-sync. onnxruntime and the MoGe-2 weights for the stage camera (optional)    |
| `davinci-resolve` | Resolve Studio on Linux (measured on 21.1.1.10), Python 3.11+ with the packages of its `requirements.txt`, ffmpeg                                     |
| `ffmpeg-render`   | Python 3.11+, ffmpeg and ffprobe (measured on 6.1.1). Some commands need numpy, opencv-contrib-python or faster-whisper, and Chrome for HTML graphics |
| `publish`         | Claude Code, Python 3.11+, ffprobe                                                                                                                    |

Only `davinci-resolve` needs Resolve. The other five run without it, and `ffmpeg-render` renders the same bound manifest headless.

## Install

```bash
claude plugin marketplace add DoctorMozg/mozg-video-plugins
claude plugin install mozg-video-suite@mozg-video --scope project   # all six plugins
claude plugin install dramaturgy@mozg-video --scope project         # or one at a time
```

A local clone works the same way: `claude plugin marketplace add /path/to/mozg-video-plugins`. Restart Claude Code after an install.

### Scope

The default install is for every folder of the machine. The Resolve hook inspects every Bash call, passes most at once and blocks one it cannot check. `--scope project` (or `--scope local`) keeps the plugins, and both guards, to the folder where the video work happens, so that is the recommended choice for the suite.

## First run

Each plugin loads its skills from their descriptions, so a plain request is enough. Run the init skills once per machine.

| Plugin            | First step                                                                                                                                                                  |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `fal-media`       | `/fal-media:fal-init` checks the setup, walks through the browser sign-in (`/mcp`) and sets a spend budget before anything billable can run                                 |
| `davinci-resolve` | `/davinci-resolve:resolve-init` sets the render folders for the guard and the permission rules for the read-only checks                                                     |
| `dramaturgy`      | Describe the video. `drama-brief` starts a film, `drama-series` a series of episodes                                                                                        |
| `animation`       | Run `animkit doctor`, which finds Chrome and ffmpeg. Then ask for a character rig (`anim-rig`) or a shot (`anim-shot`)                                                      |
| `ffmpeg-render`   | Check `ffkit --help`, `ffmpeg -version` and `ffprobe -version`. Then ask for a headless render of a bound manifest (`ff-render`) or a reel from long footage (`ff-montage`) |
| `publish`         | Ask for the upload text of a finished film. `publish-listing` loads by its description                                                                                      |

The fal budget with the guard's confirm ask is the consent to spend. Setting or raising the cap is the user's step, see [safety.md](safety.md).

A first prompt that needs no account and makes no paid call:

```text
Plan a 60 second explainer about how sourdough rises. Start with the brief.
```

Dramaturgy asks about the brief, then goes on through story, cast, script, shots and sound, with a gate on the review page before each commitment. [workflows.md](workflows.md) shows where the package goes from there.

## Updating

An installed copy changes only when the plugin's `version` string does (Claude Code docs, "Keep users up to date", read 2026-10-31). Updating the bundle alone leaves its plugins at their old version (seen 2026-10-31). Update each one:

```bash
claude plugin marketplace update mozg-video
claude plugin update dramaturgy@mozg-video
claude plugin update fal-media@mozg-video
claude plugin update animation@mozg-video
claude plugin update davinci-resolve@mozg-video
claude plugin update ffmpeg-render@mozg-video
claude plugin update publish@mozg-video
```

Restart Claude Code afterwards. All seven plugins carry the same version, 0.48.3 at the time of writing.

## Platforms

Linux only. `mozg-video-suite` installs both guards, and each runs `bash` or `python3` as a hook that fails closed. On macOS or Windows they still load. Without `bash` or Python 3.11 or newer on `PATH` they block every call they guard. This follows from `onFailure: "block"` and was not tried on either system, so it is UNTESTED.

On those systems install `dramaturgy` alone. Its one hook only refreshes the review page and exits 0 whatever happens. Whether claude.ai and Cowork load that hook, or a plugin with a `bin/` folder, is UNTESTED.

## Next

- [workflows.md](workflows.md): the routes from an idea to an upload.
- [troubleshooting.md](troubleshooting.md): guard refusals, missing tools, update gotchas.
