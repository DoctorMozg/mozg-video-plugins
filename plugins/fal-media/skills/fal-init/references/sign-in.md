# Sign-in

- Pages read on 2026-10-30
- What the plugin sends
- Signing in
- Which server answers
- The key route
- When `/mcp` does not show connected
- When sign-in is not possible
- If a key or a token shows up in chat
- What stays UNTESTED

## Pages read on 2026-10-30

None of the pages carries a date. 2026-10-30 is the day they were read, except where 2026-10-31 is named.

- `https://code.claude.com/docs/en/mcp`: "Use `/mcp` to authenticate with remote servers that require OAuth 2.0 authentication". `/mcp` shows a checkmark and a tool count per connected server, and `claude mcp list` labels servers `✔ Connected`, `! Needs authentication` and `✘ Failed to connect`. A `401` or `403` from a server the user has not signed in to flags it in `/mcp` "so you can complete the OAuth flow". "If you configured `headers.Authorization` for the server and the server rejects that header, Claude Code reports the connection as failed instead of falling back to OAuth." `claude mcp login <name>` "runs a configured server's OAuth flow directly from your shell" (`--no-browser` prints the address instead of opening a browser), and `claude mcp logout <name>` clears the stored credentials. "Authentication tokens are stored securely and refreshed automatically"; the page names no lifetime and no storage place, and with no `oauth.scopes` set the scope set is left to the server. "Use "Clear authentication" in the `/mcp` menu to revoke access", while removing a server deletes its stored tokens but "doesn't revoke the tokens at the authorization server". A `claude -p` run "has no `/mcp` panel, so Claude Code can't run the OAuth flow there": the sign-in comes first, in a session or with `claude mcp login`. Precedence is local, project, user, then plugin; a plugin server "that points at the same URL" as an enabled server above it counts as a duplicate, and the whole entry of the winner is used. Nothing on the page says how signing in works for a server that a plugin ships.
- `https://fal.ai/docs/documentation/setting-up/mcp`: the relay `https://mcp.fal.ai/mcp-relay`. "The transport is Streamable HTTP and authentication is OAuth." "You don't need to create an API key or add an authorization header for these connections." For Claude Code the page gives `claude mcp add --transport http --scope user fal https://mcp.fal.ai/mcp-relay`, then `/mcp`. New operations go to the Active MCP account: "In MCP & connectors, select the Active MCP account." (or "Use for MCP" in the row menu of "Account settings"). "Your personal account is the default until you choose another." "If access to the selected account fails, operations stop instead of using personal credits." "Existing jobs stay with the account that started them." "API-key connections, including genmedia, keep using the account that owns their key." "Never paste an OAuth token or API key into chat." The page gives no revocation steps, no token lifetime and no scopes.
- `https://code.claude.com/docs/en/mcp`, read again on 2026-10-31 for `headersHelper`: a field of a remote server entry that names a command; it "must write a JSON object of string key-value pairs to stdout", runs in a shell with a 10 second limit, runs fresh at each connection and is re-run once after a `401` or `403`. "When the helper's output includes an `Authorization` header, Claude Code uses that credential as the server's authentication and doesn't fall back to OAuth"; a rejected credential shows as a failed connection. The page does not say that `claude mcp get` redacts the headers of a user-scope server.
- `https://fal.ai/mcp`: "Only clients that can't sign in with MCP OAuth need a key", sent as `Authorization: Key <key_id>:<key_secret>`. "The old setup used an API key in an Authorization header and now fails with 401." For missing tools: "Check that the server URL is https://mcp.fal.ai/mcp-relay and that no Authorization header is set."

## What the plugin sends

`.mcp.json` holds one server, `fal`, over HTTP to `https://mcp.fal.ai/mcp-relay`: no header, no variable and no key setting. A header would turn a refusal into a failed connection and switch the sign-in off, and a key option would ask every user for a secret that nothing in the plugin reads: `falkit` makes no call to the fal account, and the hooks never use a key.

Claude Code names the server `plugin:fal-media:fal` and its tools `mcp__plugin_fal-media_fal__NAME`. The guard's matcher takes any tool of a server whose name holds `fal` as a word, so these names, those of a user-scope `fal` and those of `fal-platform` are all covered.

## Signing in

1. Check first. `/mcp` lists `plugin:fal-media:fal`; a checkmark with a tool count means the sign-in is done, and `Needs authentication` (`! Needs authentication` in `claude mcp list`) means it is still to do.
1. The user signs in: `/mcp`, select `plugin:fal-media:fal`, Authenticate, then finish in the browser at fal. The model says this and waits. From a shell, `claude mcp login plugin:fal-media:fal` does the same (`--no-browser` over SSH). Whether `/mcp` offers Authenticate for a server that a plugin ships, and whether `claude mcp login` takes that name, is UNTESTED: the pages describe configured servers only.
1. The account that pays. fal bills new generations to the Active MCP account ("MCP & connectors" in the dashboard), and the model cannot see it. The user checks it once, before the first billable call.
1. Check again: `/mcp` shows the checkmark. If the row does not change, `/reload-plugins` or a restart (`claude --continue` returns to this conversation); which one is needed is UNTESTED.
1. A free `get_pricing` proves the tools and the hooks (the free-call step of `SKILL.md`).
1. **Never** ask for a token or a key or repeat one (the session transcript on disk keeps what is typed in chat), open a file that may hold a sign-in (`~/.claude.json`, `~/.claude/.credentials.json`, shell profiles, `.env`, any notes file), or look for where Claude Code keeps it. Signing out (`claude mcp logout`, "Clear authentication") is the user's act, not the model's.

## Which server answers

| Sign (nothing printed that holds a credential) | Plugin's server                    | User-scope `fal` server                                     |
| ---------------------------------------------- | ---------------------------------- | ----------------------------------------------------------- |
| `/mcp` row                                     | `plugin:fal-media:fal`             | `fal`                                                       |
| Tool prefix                                    | `mcp__plugin_fal-media_fal__`      | `mcp__fal__`                                                |
| Credentials                                    | browser sign-in (OAuth)            | a key header the user set up, or browser sign-in            |
| Billed account                                 | the Active MCP account of the user | the same with OAuth; the account that owns the key with one |
| Guard                                          | covered by the matcher             | covered by the matcher                                      |

Both routes are supported, and the sibling skills load the plugin's prefix first, then `mcp__fal__`. When both are defined at the same URL, the user-scope definition wins whole and the plugin's entry is a duplicate: observed on 2026-10-31, a user-scope `fal` entry at the relay's URL hid `plugin:fal-media:fal`. `claude mcp list` shows names and health. Never run `claude mcp get` on a user-scope entry: a header typed with a literal key would print as typed, and the model cannot tell which one the user wrote. A server that reaches fal under a name without a `fal` word sits outside the guard's matcher; the user decides what to do with it.

## The key route

A user who prefers a key to the browser sign-in runs their own user-scope MCP server named `fal`, with a key header they set up in their own terminal and files. The plugin supports that route beside its own server.

- **Observed on 2026-10-31**, on one machine, one account and one day: the relay `https://mcp.fal.ai/mcp-relay` accepted `Authorization: Key <key_id>:<key_secret>` that a `headersHelper` script returned for a user-scope server named `fal`; `claude mcp list` showed that server Connected, the session listed 65 tools, and the entry at the same URL hid `plugin:fal-media:fal`. This answers, for that setup, the question that fal's two pages leave open. Other accounts, other key types and later days are UNTESTED.
- **Who sets it up.** The user, outside the plugin. The key stays where the user keeps secrets, never in this repo, a plan, a ledger, a note or the chat. The model never types, reads, prints or asks for it, and never opens the script or the store behind it. `claude mcp list` is the health check; `claude mcp get` on that entry is never run.
- **The name.** It holds the word `fal` (`fal` itself): the guard's matcher reads the name, and a server called `media` would bypass it. Hard rule 1 keeps generation on the two prefixes only.
- **What changes for a run.** Nothing but the prefix: `mcp__fal__submit_job` and the rest are priced, held, recorded and fetched like the plugin's. `fal-run` loads the plugin's five names first and `mcp__fal__` second.
- **A rejected key** shows as a failed connection, not as `Needs authentication` (Claude Code page, 2026-10-31); the user fixes what the helper returns and reconnects from `/mcp`. The billed account is the one that owns the key.
- **Not shipped.** The plugin's `.mcp.json` stays headerless: a header in it would switch the browser sign-in off for everyone.

## When `/mcp` does not show connected

| What shows                                    | Likely cause                                                                                    | Next                                                                                                                                                                                                                                         |
| --------------------------------------------- | ----------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Needs authentication`                        | not signed in yet, or the stored sign-in was rejected and could not be refreshed                | Authenticate (Re-authenticate after an earlier sign-in) in `/mcp`, or `claude mcp login NAME` in a shell                                                                                                                                     |
| A cross with 401 or 403 in the `Issue:` row   | an Authorization header is configured somewhere (a user-scope entry at the same URL wins whole) | Browser sign-in meant: remove the header; fal: "Check that the server URL is https://mcp.fal.ai/mcp-relay and that no Authorization header is set." Key route meant: the user fixes the key their helper returns and reconnects from `/mcp`. |
| A cross without a status                      | network, proxy or a fal outage                                                                  | Retry later. `claude mcp list` shows the health.                                                                                                                                                                                             |
| no `plugin:fal-media:fal` row                 | the plugin is not enabled in this session                                                       | `/plugin`, then `/reload-plugins` or a restart. `falkit: command not found` is the same sign.                                                                                                                                                |
| connected, tools named `mcp__fal__`           | the user's own `fal` server answers; it hides the plugin's at the same URL                      | Not a fault: a supported route (see 'The key route').                                                                                                                                                                                        |
| connected, but a tool says the account failed | the Active MCP account cannot pay, or is not the one meant                                      | The user picks the account in "MCP & connectors". fal: "operations stop instead of using personal credits."                                                                                                                                  |

A checkmark proves the handshake only. A free `get_pricing` that returns a price and leaves a saved answer proves tool calls and hooks. Three failures of the `auth`, `lock` or `unclassified` kind in a row open the breaker (`references/budget-and-platform.md`).

## When sign-in is not possible

- **A run without a browser.** A `claude -p` run cannot sign in. The user signs in first, in a session or with `claude mcp login`, and the run then reuses the stored sign-in; that reuse for a server a plugin ships is UNTESTED. Over SSH, `--no-browser` prints an address to open on the user's own machine.
- **A client that cannot sign in at all.** fal's page `https://fal.ai/mcp` says both "Only clients that can't sign in with MCP OAuth need a key" and that an old setup with a key in an Authorization header "now fails with 401". The key route above is the user's answer for such a machine: a user-scope server named `fal` with a header the user set up, which worked on one setup on 2026-10-31. The plugin ships no key route of its own.
- **The Platform MCP** is another server with its own key (`references/budget-and-platform.md`). fal: "SDK calls, genmedia CLI, and the separate Platform MCP still use their own authentication".

## If a key or a token shows up in chat

The model stops, does not repeat or use it, and tells the user what to undo. A fal API key is revoked and replaced at `https://fal.ai/dashboard/keys`. An OAuth token cannot be seen from here: the user chooses "Clear authentication" in `/mcp` and signs in again, and whether that revokes anything at fal is UNTESTED (the pages give no revocation steps). The session transcript on disk holds everything typed in chat, so deleting the message undoes nothing.

Then `falkit ledger show` against fal's request history (the Platform MCP reads it from inside Claude Code): the ledger sees this plugin's calls only, so a call in fal's history that the ledger lacks came from elsewhere. If the breaker opened on 401s meanwhile, `falkit breaker reset --reason TEXT` follows the new sign-in and never precedes it.

## What stays UNTESTED

- Whether `/mcp` offers Authenticate for `plugin:fal-media:fal`, and whether `claude mcp login` and `claude mcp logout` take that name. The pages describe configured servers, and say nothing of plugin servers.
- Whether the sign-in survives a restart, how long a token lasts, where it is stored on this Linux machine and whether it refreshes without a new browser step. The docs say "refreshed automatically" and give no more.
- Whether a `claude -p` run reuses the sign-in of an interactive session for this server.
- Which account pays for a session of this plugin (the Active MCP account, by fal's page), and whether the free tools work right after the sign-in.
- Whether `/reload-plugins` connects the server after the sign-in or a restart is needed.
- Whether "Clear authentication" or `claude mcp logout` revokes the token at fal.
- Whether the key route works beyond the one setup observed on 2026-10-31: other accounts, key scopes, a key that rotates, a reconnect after a long idle, and the same route from a `claude -p` run.
- Whether `claude mcp list` lists the plugin's server under its `plugin:` name.
