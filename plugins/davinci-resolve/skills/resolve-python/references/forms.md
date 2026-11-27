# Call forms on Resolve 21.1.1.10

<!-- toc:start -->

## Contents

- The ladder
- Forms table
- Renamed and unsupported
- Probing a name
- Still UNTESTED

<!-- toc:end -->

The vendor README (sections "Deprecated Resolve API Functions" and "Deprecated Calling Conventions", read 2026-10-19) and the 21.1 CHANGELOG ("Overloaded function signatures are deprecated") name the old forms. Deprecated is not removed: wherever both families were run on this build, both answered. The README is wrong at least once (`ImportMedia`), so a README example is a hypothesis until a read-back confirms it.

## The ladder

1. Use the canonical form when a run on 21.1.1.10 confirmed it (table, last column).
1. When the canonical form failed here, use the deprecated form that was confirmed. Assert its result and read the effect back.
1. When neither form was ever run, try the canonical one first in a scratch project the user names: after `dvr-backup`, under `timeout`, compared with a getter. Only then use it on another project.
1. When both fail, stop. Report the call, the arguments and the replies. Never reach the effect through another door (`resolve.Fusion()`, computed attribute names, `exec`): G2 and G3 deny them.

## Forms table

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10).

| Call                                          | Canonical form                                             | Deprecated form                         | Measured on 21.1.1.10                                                                                                                                                         |
| --------------------------------------------- | ---------------------------------------------------------- | --------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `MediaPool.ImportMedia`                       | `([{"FilePath": p}])`                                      | `([p1, p2])`                            | canonical returned None twice; the path list works. Compare `len(result)` with the request: a relative path or a non-media file returns `[]` (`media-pool-import-empty-list`) |
| `MediaStorage.AddItemListToMediaPool`         | `([{"media": p, "startFrame": a, "endFrame": b}])`         | `([p])`, `(p1, p2)`                     | the dict with a range and the plain list both returned items; the varargs form was not run                                                                                    |
| `MediaPool.AppendToTimeline`                  | `([{"mediaPoolItem": c, "startFrame": a, "endFrame": b}])` | `(c1, c2)`, `([c1, c2])`                | canonical in dozens of runs, `endFrame` exclusive; the list `([clip])` worked once with one audio clip; varargs UNTESTED                                                      |
| `MediaPool.CreateTimelineFromClips`           | `(name, [{"mediaPoolItem": c, ...}])`                      | `(name, c1, c2)`, `(name, [c1, c2])`    | canonical with ranges; deprecated UNTESTED                                                                                                                                    |
| `MediaPoolItem.GetClipProperty`               | `()` returns a dict                                        | `(name)` returns one value              | both ran: `()` in one run, `(name)` throughout the sweep. The stub still declares `propertyName=None`                                                                         |
| `MediaPoolItem.GetMetadata`                   | `()` returns a dict                                        | `(type)`                                | `()` ran; the keyed form is UNTESTED                                                                                                                                          |
| `MediaPoolItem.SetMetadata`                   | `({"Scene": "42"})`                                        | `(type, value)`                         | dict returned True and read back; an unknown key returned False; deprecated UNTESTED                                                                                          |
| `MediaPoolItem.SetThirdPartyMetadata`         | `({"k": "v"})`                                             | `(type, value)`                         | dict adds and does not replace; deprecated UNTESTED                                                                                                                           |
| `Project.GetSettings`, `Timeline.GetSettings` | `()` returns a dict                                        | `GetSetting(name)`                      | `()` ran; `GetSetting(name)` ran in 8 sweep scripts                                                                                                                           |
| `Timeline.SetSettings`                        | `({"timelineResolutionWidth": "720"})`                     | `SetSetting(k, v)`                      | one-key dict returned True and read back 720; `SetSetting` also ran; several keys at once UNTESTED                                                                            |
| `Project.SetSettings`                         | `({...})`                                                  | `SetSetting(k, v)`                      | dict UNTESTED; `SetSetting` worked in the phone-footage reel. The 4-argument `SetSetting('superScale', 2, sharpness, noise)` is not deprecated                                |
| `TimelineItem.GetProperties`, `SetProperties` | `()` and `({"ZoomX": 2.0})`                                | `GetProperty(key)`, `SetProperty(k, v)` | canonical in many runs. One unknown key among valid ones made the whole call False; values clip silently; deprecated UNTESTED                                                 |

Return values stay untrusted in every row (`python-setter-return-values-lie`): the effect is read back with a getter.

## Renamed and unsupported

- Index-based render jobs are unsupported: `StartRendering(idx)`, `GetRenderJobStatus(idx)`, `DeleteRenderJobByIndex(idx)`. Use the id string that `AddRenderJob()` returns; the stubs declare `StartRendering(jobIds: list[str], isInteractiveMode=False)`.
- Setting keys: `perfProxyMediaOn` became `perfProxyMediaMode` (0 disabled, 1 when available, 2 when the source is not available); `videoMonitorUseRec601For422SDI` became `videoMonitorUseMatrixOverrideFor422SDI` plus `videoMonitorMatrixOverrideFor422SDI`.
- Dict-returning getters are deprecated; the stubs declare list-returning twins (grep of `DaVinciResolveScript.pyi`, 2026-10-19): `GetProjectsInCurrentFolder` to `GetProjectListInCurrentFolder`, `GetFoldersInCurrentFolder` to `GetFolderListInCurrentFolder`, `GetRenderJobs` to `GetRenderJobList`, `GetRenderPresets` to `GetRenderPresetList`, `GetMountedVolumes` to `GetMountedVolumeList`, `GetSubFolders` to `GetSubFolderList`, `GetFiles` to `GetFileList`, `AddItemsToMediaPool` to `AddItemListToMediaPool`, `Folder.GetClips` to `GetClipList`, `GetFlags` to `GetFlagList`, `Timeline.GetItemsInTrack` to `GetItemListInTrack`, `GetFusionCompNames` to `GetFusionCompNameList`, `GetVersionNames` to `GetVersionNameList`. The sweep used the twins. Whether the old names still answer is UNTESTED; new scripts do not use them.
- `TimelineItem.SetLUT`, `GetLUT`, `GetNumNodes` and `GetNodeLabel` are deprecated on the item; the stubs declare them on `Graph`. Reach it with `GetNodeGraph()` (declared on `Timeline` and `TimelineItem`).
- A new `...Status` poller exists for each 21.1.1 async call (SmartReframe, CreateSubtitlesFromAudio, TranscribeAudio, DetectSceneCuts, quick export); poll it, never sleep a fixed time.
- Enum arguments take the module constants (`resolve.EXPORT_EDL`), not strings: confirmed for `AutoSyncAudio` (`timeline-sync-needs-constants-and-tracks`), UNTESTED for `CreateSubtitlesFromAudio` and `Timeline.Export` (`python-string-enum-keys-rejected`).

## Probing a name

`hasattr()` is true for any name on a Resolve proxy (third-party report; here an unknown name on the Project proxy came back non-callable and failed only when called, `python-hasattr-always-true`).

```python
if not callable(getattr(item, "GetNodeGraph", None)):
    raise ResolveError("GetNodeGraph is not callable on this build")
```

The name is a literal because the guard denies a computed one (G3). Then confirm the name in the stubs (`grep -n "def GetNodeGraph" /opt/resolve/Developer/Scripting/DaVinciResolveScript.pyi`), look for it in `/opt/resolve/Developer/Scripting/CHANGELOG.md`, which says what 21.1 changed, and read back the first real call. `dvr-doctor probe-build` lists the ledger entries that were never verified on the installed build. A form canary does not exist yet (planned, not built).

## Still UNTESTED

- `Project.SetSettings` with a dict.
- The error channel of `SetSettings`: the README says a failing key gives False "with an error message listing the setting keys that failed". No run captured where that message lands (return value, log or exception). `SetProperties` and `SetMetadata` returned only False for a bad key in the sweep.
- Partial apply: keys before the failing one stay applied (README); never run (`python-setsettings-partial-apply`). Read every key back and resend only those that did not take.
- The deprecated overloads of `CreateTimelineFromClips`, `SetMetadata`, `GetMetadata`, `SetProperty`, `GetProperty`, and the varargs form of `AppendToTimeline`.
- Pending discovery experiments (desk research, 2026-10-18): "Dict `SetSettings` and its error channel; form canary across deprecated forms; `fuscript -p` as a readiness probe". They run only in a scratch project the user names, under `timeout`, after `dvr-backup`.
