# Residual risks of the guard

<!-- toc:start -->

## Contents

- How to read this file
- R1 Indirect execution
- R2 Import depth
- R3 Backup gate and project identity
- R4 Time of check and time of use
- R5 Other routes around the hook
- R6 Cowork
- Further limits from the README

<!-- toc:end -->

## How to read this file

The guard is a tripwire for accidents, not a sandbox. Each risk below has a gap, a consequence and a closing behaviour. The closing behaviour is the model's own discipline, so it applies even while the hook works.

Sources: desk research (2026-10-18; risks 1 to 6), plugin README (section Known limits) and the scanners' code. The consequences are derived from what the scanners do not read; none was demonstrated against a live Resolve (UNTESTED). R1 and R2 were demonstrated at the guard on 2026-11-19: a Makefile, a shell wrapper, eval, sh -c and a 3-deep import with DeleteProject all passed hooks/guard.sh; no live Resolve was used and the deletion was not run.

## R1 Indirect execution

- Gap: Makefiles, shell scripts and other languages are not followed past the file named on the command line. `eval`, `-c "$CODE"` and computed pipelines into `sh` are not resolved.
- Consequence: a `Delete*` call inside `make render` or `bash run.sh` runs unseen.
- Closing behaviour: run Resolve scripts only as `python3 script.py`, with the file named on the command line. Never hide a Resolve call behind a wrapper, `eval` or code built from strings. Read a user's wrapper in full before running it, and apply G1 and G2 by hand.

## R2 Import depth

- Gap: local imports are followed two levels deep. A helper module that neither names Resolve nor imports a file that does, and calls only methods such as `GetClipProperty` or `SetLUT`, is not scanned. The plugin's own `dvrkit` is trusted and followed, never scanned.
- Consequence: a banned call, or an obfuscated one, in a deeper module passes.
- Closing behaviour: keep a script flat, one file plus `dvrkit`. Read every helper module before it runs. No computed names, per G3.

## R3 Backup gate and project identity

- Gap: the gate looks at the backup folder only and cannot tell which project a backup belongs to.
- Consequence: a backup of project A opens the gate for a write to project B, and B has no backup.
- Closing behaviour: compare the open project with the one meant before the first write, run `dvr-backup`, and read its `project:` line. `dvrkit.session.ResolveSession` compares the project name on every access, so a script that needs a checked connection uses it.

## R4 Time of check and time of use

- Gap: the hook reads a script file once, when the call is checked. A file changed between the check and the run is checked as it was.
- Consequence: a script that rewrites itself or one of its imports, or a second process that edits the file, runs text the hook never saw.
- Closing behaviour: write the script, run it, and leave it alone in between. Never let a script write or patch another script that is about to run. One check, one run.

## R5 Other routes around the hook

- Gap: other MCP servers, a Resolve server registered under a name without `davinci` or `resolve`, a user-installed `tool.check` mod (it can override the block of a hook that is not managed) and `disableAllHooks` bypass the guard.
- Consequence: a Resolve call through such a route meets no check at all.
- Closing behaviour: reach Resolve only through Python scripts named on the command line. When hooks may be off, the hard rules at the top of every skill are the only protection, and the model keeps every one of them.

## R6 Cowork

- Gap: Cowork drops plugin hooks (desk research, 2026-10-18; not tested here). The same research also notes that claude.ai and Cowork refuse a plugin that ships `bin/`; what a skill copied there would meet is UNTESTED.
- Consequence: no guard in that host.
- Closing behaviour: the same as R5. Every skill restates the hard rules for this reason.

## Further limits from the README

- A method name that a newer Resolve build adds is never blocked unless a rule covers its prefix (`Delete*` does). The plugin's stub-coverage test reports such names; at run time an unclassified name is not counted as a write either, so G7 stays silent for it. Treat it as a write: read its signature in `/opt/resolve/Developer/Scripting/DaVinciResolveScript.pyi` first, and take a backup.
- G5 (preset names), G6 and G8 read literal arguments only. A render folder, a preset name or a project path computed at run time is not checked, and the hard rules still apply to it.
- A script file over 1 MB is denied because it cannot be scanned (G14). Keep scripts small.
- `kill -0 PID`, the liveness probe, is denied like any kill aimed at Resolve (G10). `pgrep`, `ps`, `ss` and `dvr-doctor status` are not blocked.
- A broken install or a broken config blocks guarded calls until the plugin is disabled or the file is repaired. The cost of failing closed is accepted on purpose (desk research, 2026-10-18).
