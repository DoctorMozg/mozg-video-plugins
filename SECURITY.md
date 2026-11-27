# Security policy

## Reporting a vulnerability

Report a vulnerability privately through GitHub's private vulnerability reporting: open the repository's Security tab and choose "Report a vulnerability". Do not open a public issue or pull request for it.

A report should name the plugin, the version from its `plugin.json`, the steps to reproduce, and what an attacker gains. Do not paste keys, tokens or the contents of a credentials file. A description of where one leaked is enough.

## In scope

- The fal spend guard in `plugins/fal-media`: `hooks/guard.py`, `hooks/hooks.json` and the ledger it reads and writes. A bypass that lets a billable call run with no budget, past the cap, or through a server name the matcher misses is in scope.
- The Resolve guard in `plugins/davinci-resolve`: `hooks/guard.sh`, `hooks/guard_main.py` and its analyzer. A bypass of the blocks on deletes, quits, unsafe renders or edits without a backup is in scope.
- Handling of fal credentials anywhere in the suite. The plugin holds no key: its `.mcp.json` points at `https://mcp.fal.ai/mcp-relay` with no header, and the user signs in through the browser (OAuth). A path that makes the plugin read, store, print or send a key or token is in scope. The user's own `fal` server with a key header is the user's setup, outside the plugin. `plugins/fal-media/skills/fal-init/references/sign-in.md` explains both routes.
- Files a plugin sends to fal's storage, which are public by address. A path that uploads a file the skills did not name is in scope.

## Out of scope

- The guards prevent accidents and runaway loops. They are not a security boundary against a user who controls the machine.
- Vulnerabilities in Claude Code, fal.ai, DaVinci Resolve, or the vendored libraries listed in `THIRD_PARTY_NOTICES.md`. Report those to their owners.

## Secrets in issues

Never post a fal key, an OAuth token, an Anthropic key or the contents of `~/.claude.json`, `.env` files or shell profiles in an issue, pull request or log excerpt. If one was posted, revoke it first (a fal key at `https://fal.ai/dashboard/keys`), then tell the maintainers.
