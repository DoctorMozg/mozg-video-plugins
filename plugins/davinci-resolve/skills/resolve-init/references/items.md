# What dvr-init proposes

Two items, one file each, approved one by one. `dvr-init plan` is the authority; a test keeps the rule list on this page equal to the one the tool adds.

## Items

| Item          | File                                                                                                                                                | What it adds                                                                                       |
| ------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| `config`      | `$XDG_CONFIG_HOME/davinci-resolve/config.json`, else `~/.config/davinci-resolve/config.json`                                                        | the chosen folders in `render_roots`, as absolute normalized paths; every other key stays as it is |
| `permissions` | scope `local`: `<project>/.claude/settings.local.json`; scope `project`: `<project>/.claude/settings.json`; scope `user`: `~/.claude/settings.json` | the rules below, appended to `permissions.allow`; existing rules stay as is                        |

States: `create` (no file yet), `update` (the file changes), `same` (nothing to do), `blocked` (a person has to act; never written).

## Rules added to `permissions.allow`

Commands that only read:

- `Bash(dvr-doctor status *)`
- `Bash(dvr-doctor preflight *)`
- `Bash(dvr-doctor probe-build *)`
- `Bash(dvr-doctor watch *)`
- `Bash(dvr-init detect *)`
- `Bash(ffprobe *)`

Nothing else is added. No rule names an MCP tool and `permissions.deny` is left as it is: the plugin drives Resolve through Python scripting and ships no MCP server. A Resolve MCP server registered by hand gets no rule from this tool, and the guard watches it when its name contains `resolve` or `davinci`.

Rules that an earlier version of this tool added for MCP tools stay in the file. They match no tool now, and removing them is the user's job.

## Left out on purpose

`dvr-backup`, `dvr-doctor recover` and `dvr-init apply`. Each one writes or starts something, so each keeps asking. `dvr-init plan` only reads, but it stays a prompt as well, so that a setup run never starts unseen.

## Blocked: what the user does

| The note says                                                  | Cause                                                      | The user                                                                    |
| -------------------------------------------------------------- | ---------------------------------------------------------- | --------------------------------------------------------------------------- |
| `is not valid JSON`                                            | the file is not JSON (a comment, a trailing comma)         | fixes the file, then plans again                                            |
| `repeats the key`                                              | two equal keys; writing the object back would drop one     | removes the repeat                                                          |
| `does not hold a JSON object`                                  | the top level is a list, a string or a number              | fixes the file                                                              |
| `permissions must be a JSON object`, `... must be a JSON list` | a part of the file has another shape than Claude Code uses | fixes that part                                                             |
| `cannot read`                                                  | permissions, a directory in place of a file, bad encoding  | fixes the file or its mode                                                  |
| `render_roots[N] must be ...`                                  | the guard's own check of the folder                        | gives an absolute folder (a leading `~/` is fine), not the file system root |
| `outside Resolve's Media Storage volumes`                      | Resolve opens a blocking dialog for such a render folder   | picks a folder under a listed volume                                        |
| `Media Storage volumes are unknown`                            | Resolve answered with no volume, or did not answer         | starts Resolve (no project needed) and plans again                          |

## Approval and digests

- A changing item has a digest: 16 hex digits over the item id, the file path and the exact text to write. The plan prints it on the `approve with:` line.
- `apply` plans again with the same options and writes an item only when the digest the user approved equals the digest of the new proposal. A changed file, a changed option or a changed rule list makes them differ, and the item is refused with `changed since the plan`.
- An approval for an item the plan does not have, or two digests for one item, is a usage error (exit 2) and nothing is written.

## Undo

A replaced file is copied first to `<name>.bak-<YYYYmmdd-HHMMSS>` in the same folder; the report quotes the path. To go back the user copies that file over the original. A file that did not exist before is removed by the user. The skill deletes nothing.
