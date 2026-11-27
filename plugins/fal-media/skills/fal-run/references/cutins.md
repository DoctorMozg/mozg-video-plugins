# Cut-ins after the first pass

A film made of single masters has one video track. `falkit plan cutins PLAN` looks at the masters that were kept and proposes close views laid over them.

## What it does

- It reads each request whose chosen take is verified: the stored scan (`<file>.motion.json`, from `falkit judge scan`), the kept window and, with `--package FILE`, the voice lines over its shot.
- It proposes a cut-in at an impact onset the scan found, and at the second a voice line names a prop the take shows.
- For each fault of a master still to be mended (a finding that is open or will_fix, with a time) it proposes a cover insert that starts 0.3 s before the fault and ends 0.3 s after it, unless an insert of the plan hides the fault already.
- For each stretch of a kept master that plays longer than `max_uncut_s` with no cut (4 s, suite rule of 2026-11-07, UNTESTED as a measure of attention) and that no insert of the plan or of this proposal breaks, it proposes a `pace` insert at the middle of the stretch, and again in each side that is still too long. A 6 s master with no insert gets one at 2 to 4 s. A `pace` insert is not held to the count per master or the distance between two, because the suite rule outranks them; the count still bounds the other kinds. The same rule is TIM-020 of `drama-shots` and `uncut_stretch` of `dvr-conform plan`.
- For each lip-synced voice line over a master (`delivery_mode` `lip_sync`, with a speaker) whose shot shows another character, it proposes a `reaction` cut-in of that listener, in the middle of the speech and clear of its first and last words, so the lips are seen where the speech starts and ends. The words are spread over the line by letters, as SHT-088 of `drama-shots` reads them; a line too short to hold the insert between its edge words gets none. The master's sound plays under it. The listener must be in the master's picture, since the still is edited from a frame of it (UNTESTED when they are not). A reaction is a cut like the others, so a pace insert is asked only for the stretches it leaves past `max_uncut_s`.
- Each cut-in is two requests: a close still edited from a frame of the master (`@frame:<master>:<seconds>`), then a short image-to-video take that opens on it and carries `insert` (`over`, `at_s`, `seconds`). The model is the master's own, its image-to-video endpoint.
- It prices the two together. Nothing is sent to fal.

## Limits

`data/cutin_limits.json` holds the length of an insert, the distance between two, the count per master, the shortest master that takes one and `max_uncut_s`, the longest stretch of a master with no cut. They are starting values (UNTESTED on generated pieces). A moment that falls outside the master, too close to another insert or past the count is dropped, the earliest kept first. An insert the plan already holds over the shot counts.

## Steps

1. After pass 1 is kept and scanned: `falkit plan cutins PLAN --package PACKAGE`.
1. Show the user each line: where, why, the price.
1. Only on the user's yes: `falkit plan cutins PLAN --package PACKAGE --add ID` writes the named cut-ins into the plan after their master. The take of a cut-in carries the master's other input fields that the endpoint has, as `plan fill` does; `--set FIELD=VALUE` (repeatable; JSON when it parses, else text) writes a field into the input of each take written, and the plan check refuses an unknown field or a bad value. Then `falkit plan check`, `falkit estimate --plan`, and the loop of this skill runs the new requests as any others.

## A cover insert and the fault under it

When a master's only fault lies inside the span of an insert, the master need not be shot again. After the cover insert is made and passes its own judge: `falkit review --file MASTER --verdict pass --by user --plan PLAN --covered-by INSERT`. The pass is refused while a fault still to be mended lies outside the span the insert plays over (counted from where the kept part of the master starts), or has no time; that fault stays a redo. The ledger export then carries `under_insert` on the file, and `dvr-manifest bind` keeps the master only if the manifest has that insert over the shot.
