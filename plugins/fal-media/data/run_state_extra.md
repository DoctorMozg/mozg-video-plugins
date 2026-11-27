A generation run keeps these lines as well, each ending in the ISO UTC time it was written:

```text
Plan of record: <path>, sha256 <64 hex digits> <ISO timestamp>
HOME: <path> <ISO timestamp>
Ledger home: <path> <ISO timestamp>
Plugin versions: <plugin> <version>, <plugin> <version> <ISO timestamp>
Delegation: "<the user's words>", cap <limit>, ends <when> <ISO timestamp>
Run contract: takes <every|flagged>, "<the user's words>" <ISO timestamp>
Hold: <what is held>, <why> <ISO timestamp>
Allow: <class>, up to <seconds> s, "<the user's words>" <ISO timestamp>
```

Facts that a tool derives (`falkit plan status`, `falkit budget show`, `falkit doctor`) stay out of the file and are read again after a compaction.
