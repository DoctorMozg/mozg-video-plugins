# Contributing

This repository holds the `mozg-video` plugin marketplace for Claude Code: six plugins for AI-generated video and a bundle that installs them. The README describes each plugin and what it needs. This file covers working on the repository itself.

## Layout

- `.claude-plugin/marketplace.json` lists the six plugins and the bundle.
- `plugins/<name>/` is one self-contained plugin: `.claude-plugin/plugin.json`, `skills/`, `hooks/`, `bin/`, `src/`, `data/`, `tests/`.
- `contracts/` holds the shared schemas and the review page with its helper.
- `tools/` holds the repository's own scripts (contract sync, skill lint, commit-message hook).

## Setup

You need:

- Python 3.11 or newer, and the dev group from `pyproject.toml`: `pip install --group dev` (pip 25.1+) or `uv sync`.
- ffmpeg and ffprobe, which several plugin tests call.
- Node, for `make js` (`node --test`).
- `uv`, because `make lint` runs the eval-case checker `mzeval` through `uvx` from a pinned commit of [mozg-eval-pipelines](https://github.com/DoctorMozg/mozg-eval-pipelines). The first run needs network access.
- The `claude` CLI, for `claude plugin validate`.
- Optionally, DaVinci Resolve's typed scripting stubs. `pyproject.toml` points mypy at `/opt/resolve/Developer/Scripting`, and the repository does not ship them. Without them, the Resolve-facing modules do not type-check.

Install the hooks once with `pre-commit install`. The config installs both the pre-commit and the commit-msg stage.

## Checks

```bash
make check      # static checks, then every test suite
make fmt        # ruff format and ruff check --fix
python3 tools/lint_skills.py [--fix]
claude plugin validate . --strict
pre-commit run --files <changed files>
```

`make check` runs `make static` (ruff, mypy `--strict`, node tests, contract drift, plugin validation, pre-commit on all files), then pytest. Each plugin is a separate pytest and mypy run, because test module names repeat across plugins. `make help` lists the other targets, including `make gate`, which repeats the tests under several hash seeds.

`make eval PLUGIN=<name>` runs a plugin's eval cases. It spends tokens on your own credential and needs `ANTHROPIC_API_KEY` for the judge. It is not part of `make check`.

### Python 3.11 and 3.14

Use separate environments with the dev group installed. Run the baseline on Python 3.11 and the three hash seeds on Python 3.14. Keep mypy in the 3.11 environment for both runs. The project targets 3.11, and newer NumPy stubs can require newer Python syntax.

```bash
# In the Python 3.11 environment
export MYPY="$(command -v mypy)"
make check

# After activating the Python 3.14 environment in the same shell
make gate
```

OpenCV is part of the dev group for the synthetic transition tests. The Resolve speech integration needs the optional `faster-whisper` package from [Resolve requirements](plugins/davinci-resolve/requirements.txt) and ffmpeg with the flite filter. In the environment with those dependencies, run the following check and confirm all four cases ran.

```bash
python -m pytest -m live_ml plugins/davinci-resolve/tests/test_take_speech.py
```

## Contracts

The plugins share files in `contracts/` and nothing else. They never import each other, and a test enforces it.

- `contracts/<name>/schema.json` is the source. `python3 tools/sync_contracts.py` copies it into the `data/contracts/` of the plugins that `contracts/consumers.json` lists. Never edit a copy by hand. `make contracts` fails on drift.
- The plugin that owns a contract defines its shape. Writers elsewhere adapt.
- Every schema carries `contract_version` (semver). Additions are a minor bump, removals and renames a major one. `contracts/README.md` has the full rules.

## Skills

Skills follow one anatomy, checked by `tools/lint_skills.py`:

- `SKILL.md` of 100 to 150 lines and at most 20,000 characters.
- References of at most 400 lines. Those over 100 lines open with a table of contents, which `--fix` writes.
- A description of at most 250 characters: a capability, then "Use when", then "Not for" naming the sibling skill as `(use name)`.
- No emphasis capitals (NEVER, MUST and the like). Write a binding rule in lower case with its reason. Acronyms, status tokens, code and quotes keep their capitals.

## Evidence rule

Every number a plugin ships carries a source, a population and a date, and goes stale after 90 days. A claim nobody has tested stays marked UNTESTED. Vendor facts (prices, limits, model names) are re-fetched from the vendor's page on the day they are written into a skill or data file.

## Code style

- Strict typing everywhere. `Protocol` for structural typing, classes for related logic, plain functions for stateless helpers.
- Public functions validate their inputs. More than four parameters means a params object.
- Errors are specific and name the value that failed. Log decisions and boundaries, not hot paths.
- Comments explain why, in one or two lines, with no section banners.
- Docs, comments and commit messages are impersonal: no first person.

## Tests

Tests check behavior and corner cases, are grouped by feature, and share fixtures. Three markers keep expensive tests out of `make check`:

- `live_claude` runs the real `claude` CLI and costs cents.
- `live_ml` runs a real model using packaged or cached weights.
- `live_render` starts headless Chromium through playwright.

Run one with `pytest -m live_claude <path>`, deliberately.

## Commits

One line, at most six words, no `Co-Authored-By`, no "Generated with" line, no other AI attribution. The commit-msg hook (`tools/check_commit_msg.py`) rejects a message that breaks these. A pull request touches a small, reviewable set of files and ends with every check green.

## Secrets

A fal key is never a file in this repository, and nobody reads or prints one. See `SECURITY.md`.
