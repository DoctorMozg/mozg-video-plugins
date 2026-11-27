# Traps: python

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- python-archive-project-crash: ArchiveProject
- python-crash-leaves-no-process: Resolve crash
- python-headless-modals-persist: resolve -nogui and modal dialogs
- python-modal-dialog-freezes-api: modal dialog
- python-saveproject-untitled-dialog: SaveProject on an Untitled Project
- python-activate-deactivate-flags: resolve -activate, -deactivate, -fastmode flags
- python-close-project-discards: CloseProject
- python-delete-has-no-undo: any call that deletes
- python-delete-lut-and-dctl-tools: delete_lut
- python-disable-background-tasks: DisableBackgroundTasksForCurrentResolveSession
- python-generate-lut-runs-python: generate_lut
- python-quit-closes-resolve: Quit
- python-run-script-unsafe: run_script_unsafe
- python-set-current-database: SetCurrentDatabase
- python-settings-preset-before-first-save: project-settings presets before first SaveProject
- python-dialog-detection: dialog detection on X11
- python-fusion-object: Fusion
- python-hasattr-always-true: hasattr on Resolve API objects
- python-missing-ai-package-string: AnalyzeForIntellisearch
- python-run-script-error-in-body: run_script
- python-run-script-not-hostile-proof: run_script sandbox
- python-script-server-open-port: script server port 1144
- python-setsettings-partial-apply: SetSettings partial apply
- python-setter-return-values-lie: setter return values
- python-bundled-python-isolated: ResolvePython
- python-cloud-and-headless: cloud projects and -nogui
- python-launch-resolve-tool: launch_resolve
- python-leftovers: run leftovers
- python-load-project-replaces: LoadProject
- python-module-path: DaVinciResolveScript
- python-new-project-unlisted: CreateProject
- python-quote-in-braces: quote inside braces in a Bash call
- python-reads-move-the-screen: GetCurrentRenderMode
- python-run-script-sandbox-limits: run_script sandbox
- python-save-project-owner: SaveProject
- python-scriptapp-fails: scriptapp
- python-settings-call-forms: SetSettings
- python-string-enum-keys-rejected: CreateSubtitlesFromAudio string enum keys
- python-update-dctl-overwrites: update_dctl

<!-- toc:end -->

## python-archive-project-crash: ArchiveProject

Severity: crash. Status: WORKAROUND. Builds: 21.1.1.10 confirmed. Guard: G2.
Happens: On a closed throwaway project with flags (False, False, True) it ran 10 s, left an empty .dra directory and killed Resolve (SIGSEGV in the script dispatcher). On the open project with every flag False it returned False. Other flag combinations were not isolated.
Do: Never call it. Back up with ProjectManager.SaveProject() and then ExportProject() to a new .drp.
Evidence: sandbox sweep of 2026-10-17: crash; crash dump 2026-10-17 23:39

## python-crash-leaves-no-process: Resolve crash

Severity: crash. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: After a crash every call answers None or 'NoneType is not callable', scriptapp('Resolve') fails and no resolve process exists. Resolve starts again as an empty Untitled Project.
Do: Read the newest entry of crash_archive.txt, start Resolve detached, reload the project and compare its state, and do not repeat the call that crashed it. Never restart a running Resolve.
Evidence: sandbox sweep of 2026-10-17: hazards; sandbox measurement of 2026-10-18: restart after a crash, script server up after 8 s

## python-headless-modals-persist: resolve -nogui and modal dialogs

Severity: hang. Status: UNTESTED.
Happens: Forum reports say that with -nogui errors still raise graphical modal dialogs and the script blocks forever; no flag or preference disables them and no call dismisses them. StartRendering takes an isInteractiveMode argument (default False) that the 21.0.4 README copy ties to error feedback in the UI during rendering.
Do: Do not expect -nogui to make a run dialog-proof: detect a dialog from the X11 window tree, report it for a person to dismiss, run scripts under a timeout and keep isInteractiveMode False.
Evidence: https://forum.blackmagicdesign.com/viewtopic.php?t=216034; https://gist.github.com/X-Raym/2f2bf453fc481b9cca624d7ca0e19de8; stubs 21.1.1.10, read 2026-10-19: StartRendering is declared as StartRendering(jobIds, isInteractiveMode=False)

## python-modal-dialog-freezes-api: modal dialog

Severity: hang. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A bad call can raise a modal dialog that blocks every API call with no error and no timeout. Known triggers: a duplicate timeline name and a render folder outside Media Storage. Only a person can dismiss it.
Do: Run every script under timeout, check names and render folders first, and never retry in a loop. Ask the user to dismiss the dialog.
Evidence: sandbox sweep of 2026-10-17: modal dialogs

## python-saveproject-untitled-dialog: SaveProject on an Untitled Project

Severity: hang. Status: UNTESTED.
Happens: A third-party project reports that SaveProject on an empty, never-saved 'Untitled Project' opens a modal dialog that blocks the script until a person answers it.
Do: Load the real project before any save, never save the Untitled one, and run every script under a timeout.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp

## python-activate-deactivate-flags: resolve -activate, -deactivate, -fastmode flags

Severity: destructive. Status: UNTESTED. Guard: G12.
Happens: The installed resolve binary holds the launch-flag strings -activate, -deactivate and -fastmode, with license messages such as 'License activated successfully.', 'No activation found on this machine to deactivate.' and 'Maximum automatic deactivations per week exceeded.'. The flags were not run; -fastmode reportedly leaves the scripting listener unbound.
Do: Never launch resolve or fuscript with -activate or -deactivate (the guard denies them, G12), avoid -fastmode, and leave license changes to the user.
Evidence: strings of the installed resolve binary 21.1.1.10, checked 2026-10-19; web research 2026-10-18: Resolve scripting pitfalls and unattended operation; https://github.com/samuelgursky/davinci-resolve-mcp

## python-close-project-discards: CloseProject

Severity: destructive. Status: WORKAROUND. Builds: 21.1.1.10 confirmed. Guard: G2.
Happens: CloseProject discards a new project that was never saved, and closes a project someone may be editing.
Do: Do not call it. Call ProjectManager.SaveProject() and ask the user to close or switch projects.
Evidence: sandbox sweep of 2026-10-17: projects and backup

## python-delete-has-no-undo: any call that deletes

Severity: destructive. Status: WORKAROUND. Builds: 21.1.1.10 confirmed. Guard: G1.
Happens: Resolve has no undo. Delete* calls remove projects, bins, clips, timelines, tracks and render jobs for good; a project returns only from a backup.
Do: Leave deleting to the user. Say what to delete and where in the Resolve UI instead of calling Delete*.
Evidence: sandbox sweep of 2026-10-17: no guard and no undo

## python-delete-lut-and-dctl-tools: delete_lut

Severity: destructive. Status: UNTESTED. Guard: G13.
Happens: delete_lut and delete_dctl, tools of a Resolve MCP server registered by hand, remove files from that server's LUT folder. They were never called during the sweep.
Do: Leave deleting to the user. The guard denies both tools (G13).
Evidence: sandbox sweep of 2026-10-17: not exercised

## python-disable-background-tasks: DisableBackgroundTasksForCurrentResolveSession

Severity: destructive. Status: UNTESTED. Guard: G2.
Happens: It switches background tasks off for the session and cannot be undone short of restarting Resolve. It was never called during the sweep.
Do: Never call it.
Evidence: sandbox sweep of 2026-10-17: not exercised

## python-generate-lut-runs-python: generate_lut

Severity: destructive. Status: UNTESTED. Guard: G9.
Happens: generate_lut, a tool of a Resolve MCP server registered by hand, evaluates its transform argument as Python on the server side, and its description says other imports are allowed, so the text can do anything the server can. The call that ran in the sweep wrote a valid .cube.
Do: Write a look with dvr-make-look, which evaluates no text. When the user names generate_lut, show the transform text first and wait for the answer; the guard asks (G9).
Evidence: tool description read 2026-10-19: 'math is pre-imported, other imports allowed'; sandbox sweep of 2026-10-17: a 17-point cube matched the transform

## python-quit-closes-resolve: Quit

Severity: destructive. Status: UNTESTED. Guard: G2.
Happens: Quit closes Resolve together with whatever it holds unsaved. It was never called during the capability sweep.
Do: Never call it. Ask the user to close Resolve.
Evidence: sandbox sweep of 2026-10-17: not exercised

## python-run-script-unsafe: run_script_unsafe

Severity: destructive. Status: UNTESTED. Guard: G9.
Happens: run_script_unsafe, a tool of a Resolve MCP server registered by hand, adds file, network and process access to the Resolve API. It was never called during the sweep.
Do: Do file, network and process work in a Bash call, where the guard reads it. Call run_script_unsafe only when the user names it; the guard asks (G9).
Evidence: sandbox sweep of 2026-10-17: not exercised

## python-set-current-database: SetCurrentDatabase

Severity: destructive. Status: UNTESTED.
Happens: SetCurrentDatabase switches the database and with it every project the session can see. It was never called during the sweep.
Do: Do not call it. Ask the user to switch databases.
Evidence: sandbox sweep of 2026-10-17: not exercised

## python-settings-preset-before-first-save: project-settings presets before first SaveProject

Severity: destructive. Status: UNTESTED.
Happens: A third-party issue (reproduced twice on 21.1.0.14) reports that changing project-settings presets before a project's first SaveProject leaves the project unloadable.
Do: Save a new project once before touching any project-settings preset, and reload the project afterwards to confirm that it still opens.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp (issue 207)

## python-dialog-detection: dialog detection on X11

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A dialog shows up in the X11 window tree (xwininfo -root -tree) as a window titled Message. The count prints 0 also when xwininfo itself failed (no DISPLAY, no X server), and a one-shot window flashes after RevealInStorage outside a mounted volume.
Do: Require three consecutive hits, and treat a failed xwininfo as unknown rather than zero. Only the user dismisses a dialog.
Evidence: sandbox sweep of 2026-10-17: a rule the measurements force

## python-fusion-object: Fusion

Severity: silent. Status: UNTESTED. Guard: G2.
Happens: Resolve.Fusion() hands out the Fusion application object. Its methods lie outside the Resolve API classes, so a guard cannot tell a harmless call from a dangerous one.
Do: Do not call it. Build Fusion work through TimelineItem.AddFusionComp and the comp's own methods.
Evidence: decision 2026-10-15 in an earlier Lua-based tool: the Fusion object is blocked

## python-hasattr-always-true: hasattr on Resolve API objects

Severity: silent. Status: UNTESTED.
Happens: A third-party project reports that hasattr() returns True for names that do not exist on Resolve API objects, so a missing call fails only when it is called (ApplyGradeFromStill and Timeline.GetTimelineByName are not declared in the 21.1.1.10 stubs). Here an unknown name on the Project proxy came back non-callable.
Do: Check names against the installed DaVinciResolveScript.pyi (grep -n 'def Name'), test callable(getattr(obj, 'Name', None)) with a literal name instead of hasattr (the guard denies a computed one, G3), and read back the effect of the first real call.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp; stubs 21.1.1.10, read 2026-10-19: neither name is declared; sandbox sweep of 2026-10-17: unknown name on the Project proxy

## python-missing-ai-package-string: AnalyzeForIntellisearch

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: When an AI package is not installed, AnalyzeForIntellisearch, AnalyzeForSlate and Project.GenerateSpeech return a string such as 'Required package ... is not installed.' There is no dialog and no download.
Do: A truthy string is a refusal. Test 'result is True' and report the string.
Evidence: sandbox sweep of 2026-10-17: speech and AI

## python-run-script-error-in-body: run_script

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: The run_script tool of a Resolve MCP server registered by hand returns a raised exception as {'error': '<traceback>'} with isError false, so a failed script looks like a successful call.
Do: Read the reply body for an 'error' key on every run_script call.
Evidence: sandbox test of 2026-10-17: MCP route

## python-run-script-not-hostile-proof: run_script sandbox

Severity: silent. Status: UNTESTED. Guard: G3.
Happens: The sandbox of run_script, a tool of a Resolve MCP server registered by hand, stops accidents, not hostile code: getattr, type and object exist, and it was never tested against hostile scripts.
Do: Do not count on it for safety. Avoid computed attribute names, exec and eval in scripts; the guard denies them.
Evidence: sandbox test of 2026-10-17: MCP route

## python-script-server-open-port: script server port 1144

Severity: silent. Status: UNTESTED.
Happens: The script server (fuscript) listens on 0.0.0.0 at TCP and UDP 1144 without credentials, and TCP 15000 and 49152 are bound on all interfaces too (the manual names 15000 as the Remote Grading default). A firewall may be off. Any peer that reaches a port can run scripts in Resolve as the user. Whether External scripting = Local changes a bind address is not known.
Do: Set External scripting to Local, then compare ss -ltnup before and after and test a connection from a second host: do not treat Local as proof of isolation. Firewall the ports on a shared network.
Evidence: sandbox sweep of 2026-10-17: listener; listeners read with ss -ltnup on the install machine, 2026-10-19: fuscript on 0.0.0.0, TCP and UDP 1144, TCP 15000 and 49152; https://forum.blackmagicdesign.com/viewtopic.php?t=197141

## python-setsettings-partial-apply: SetSettings partial apply

Severity: silent. Status: UNTESTED.
Happens: Per the 21.1 README, SetSettings applies keys one by one (useCustomSettings first). When one key fails, the keys applied before it stay applied and the call returns False with a message naming the failed keys. SetProperties differs: it validates every key first and is all-or-nothing. The partial apply was not run here.
Do: Read every key back after SetSettings instead of trusting the return value, and re-send only the keys that did not take. Do not rely on the text of the error message.
Evidence: vendor README 21.1.1.10, read 2026-10-19: section Setting values; vendor README 21.1.1.10, read 2026-10-19: section Looking up Timeline item properties

## python-setter-return-values-lie: setter return values

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: About one call in seven returned False, None or an empty list in the probes. Setters lie both ways: SetRenderSettings with mp3 returned True and changed nothing, SetClipProperty('Clip Name') returned False and renamed, SetInput returned None and worked.
Do: Read every write back with a getter, a rendered frame or measured audio. Test results with 'is True', never by truthiness.
Evidence: sandbox sweep of 2026-10-17: verdict, the agent is blind

## python-bundled-python-isolated: ResolvePython

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: The bundled /opt/resolve/bin/ResolvePython (Python 3.14) ignores PYTHONPATH and the script's own folder, so a script cannot import sibling modules.
Do: Use an ordinary python3 with PYTHONPATH set to the Scripting/Modules folder for scripts that import their own modules.
Evidence: sandbox test of 2026-10-17: connecting

## python-cloud-and-headless: cloud projects and -nogui

Severity: quirk. Status: UNTESTED.
Happens: The four cloud-project calls need a Blackmagic cloud account, and headless -nogui start was not tried. Whether port 1144 answers a second machine is also unknown.
Do: Do not plan on cloud calls or headless runs without a test in the sandbox project.
Evidence: sandbox sweep of 2026-10-17: not exercised

## python-launch-resolve-tool: launch_resolve

Severity: quirk. Status: UNTESTED. Guard: G11.
Happens: launch_resolve, a tool of a Resolve MCP server registered by hand, starts Resolve and waits up to 60 s for it. It was never called during the sweep.
Do: After a crash use dvr-doctor recover: it starts only a Resolve that is gone and never restarts a running one. The guard asks before launch_resolve (G11).
Evidence: sandbox sweep of 2026-10-17: not exercised

## python-leftovers: run leftovers

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Refused render starts leave Ready jobs in the queue, StopRendering leaves a partial file, RemoveMotionBlur writes next to the media, ExportRenderPreset creates a folder, and probes leave bins, timelines, presets and projects behind.
Do: Put each run into its own bin and give timelines and files new names, so the user can remove a run in one move.
Evidence: sandbox sweep of 2026-10-17: leftovers

## python-load-project-replaces: LoadProject

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: LoadProject replaces the open project and takes 4 to 6 s. Resolve autosaves the old project, but a new project that was never saved is not kept.
Do: Call manager.SaveProject() first unless the open project is an empty Untitled Project, and wait for the call to return.
Evidence: sandbox test of 2026-10-17: open a project; sandbox sweep of 2026-10-17: loading a project

## python-module-path: DaVinciResolveScript

Severity: quirk. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: import DaVinciResolveScript fails with ModuleNotFoundError when the interpreter does not know Resolve's module folder.
Do: Run with PYTHONPATH=/opt/resolve/Developer/Scripting/Modules (the Linux default location).
Evidence: sandbox test of 2026-10-17: connecting

## python-new-project-unlisted: CreateProject

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A new project is not listed until SaveProject has run. The default project is 1920x1080 at 24 fps.
Do: Call manager.SaveProject() right after CreateProject.
Evidence: sandbox sweep of 2026-10-17: projects, database and backup

## python-quote-in-braces: quote inside braces in a Bash call

Severity: quirk. Status: UNTESTED.
Happens: Claude Code's own pre-run check refuses a Bash call that holds a quote character between { and }, anywhere in the call including a heredoc body. A python3 heredoc holding a dict literal such as {"TargetDir": "/x"} therefore needs approval, or is denied outright in claude -p, even where an allow rule covers the command.
Do: Save the script to a file and run python3 FILE (the guard reads that file too), or build the dict without braces, dict(TargetDir=path), so no quote sits between { and }.
Evidence: earlier Lua-bridge calls measured 2026-10-15: a quote between braces in a heredoc made an allowed read call ask, and claude -p denied it; earlier Python-route note: a heredoc holding a dict literal trips the brace-and-quote check (not re-measured for this plugin)

## python-reads-move-the-screen: GetCurrentRenderMode

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: GetCurrentRenderMode silently switches the UI to the Deliver page and RevealInStorage switches it to Media. A read can move the page the user is looking at.
Do: Avoid both in a user's session. When a later call needs a page, call OpenPage and read GetCurrentPage back.
Evidence: sandbox sweep of 2026-10-17: projects, database and backup

## python-run-script-sandbox-limits: run_script sandbox

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: run_script of a Resolve MCP server registered by hand allows only time, json, math, re, datetime, collections, itertools, functools, dataclasses and string; os, sys, pathlib, typing, statistics and random are denied, and open, eval, exec and compile are missing. Every call starts in a fresh namespace with resolve and project injected, and costs about 44 ms whatever it does.
Do: Run anything that writes, reads a file or needs dvrkit as a script file. In a payload put the whole job into one call, start it with a project-name check, and do file and ffprobe checks outside it.
Evidence: sandbox test of 2026-10-17: MCP route; sandbox sweep of 2026-10-17: MCP server

## python-save-project-owner: SaveProject

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: SaveProject belongs to ProjectManager. On the Project proxy an unknown name comes back as a non-callable that fails only when it is called.
Do: Call manager.SaveProject(). Check that a method exists before building on it.
Evidence: sandbox sweep of 2026-10-17: projects, database and backup

## python-scriptapp-fails: scriptapp

Severity: quirk. Status: UNTESTED.
Happens: scriptapp('Resolve') fails when Resolve is not running or when External scripting is set to None. The exact symptom was never provoked.
Do: Check that Resolve runs and that Preferences > System > General > External scripting using is not None.
Evidence: sandbox test of 2026-10-17: connecting

## python-settings-call-forms: SetSettings

Severity: quirk. Status: UNTESTED.
Happens: The 21.1 README lists single-key SetSetting/GetSetting, GetClipProperty(name), GetProperty/SetProperty and other overloads as deprecated, while the stubs declare only the dict forms. On 21.1.1.10 both families answered wherever both ran; the dict form of Project.SetSettings never ran, and ImportMedia([dict]) returned None for a plain file.
Do: Use the form that was verified, assert its return value and read the value back. Try the dict forms in the sandbox project before relying on them, and keep the path-list import as the fallback.
Evidence: vendor README 21.1.1.10, read 2026-10-19: section Deprecated Calling Conventions; stubs 21.1.1.10, read 2026-10-19: only the dict forms are declared; sandbox sweep of 2026-10-17: Timeline.SetSettings with a one-key dict returned True and read back; SetSetting also ran; ImportMedia with dicts returned None

## python-string-enum-keys-rejected: CreateSubtitlesFromAudio string enum keys

Severity: quirk. Status: UNTESTED.
Happens: A third-party project reports that AutoSyncAudio, CreateSubtitlesFromAudio and Timeline.Export reject string enum keys and expect the resolve module constants. AutoSyncAudio is confirmed here (timeline-sync-needs-constants-and-tracks); the other two were only run with constants.
Do: Pass the resolve module constants (for example resolve.EXPORT_EDL) for enum arguments, and read the result back.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp

## python-update-dctl-overwrites: update_dctl

Severity: quirk. Status: UNTESTED. Guard: G9.
Happens: update_dctl, a tool of a Resolve MCP server registered by hand, writes or overwrites a .dctl in that server's LUT folder after compiling it, and nothing in the call asks before replacing an existing file.
Do: Use a new file name for every call and let the user answer the guard's ask (G9).
Evidence: tool description read 2026-10-19: 'Write or overwrite a .dctl file'; sandbox sweep of 2026-10-17: the file was written byte for byte
