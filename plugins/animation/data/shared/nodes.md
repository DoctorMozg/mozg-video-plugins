A 2D scene and a 3D stage place things by one rule, as a 3D editor does. Each part or object is a node with an optional parent; it moves, turns and scales with that parent, and so does everything under it. A body, an arm, a hand and the paper it holds are four nodes, each the child of the one before.

- `position` puts the node's `pivot` in its parent's frame, or in the scene's or the world's frame for a node with no parent. `rotate` turns the node about its pivot and `scale` sizes it about the pivot.
- A key holds the channel's own value at its time, as an editor's curve does: a key of `x` at 120 puts the pivot at 120, not 120 from where it rests.
- A parent is another node of the same file, never the node itself, and parents never form a loop.
- A scene is in pixels with y down and `rotate` clockwise; a stage is in metres with y up and `rotate` `[pitch, yaw, roll]`. Seen from the front, a stage's (x, y) is a scene's (x, -y), and its roll is minus a scene's rotate.
- `animkit migrate FILE` rewrites a version 1 scene or stage to this rule, with the same poses frame for frame, and keeps the old text beside it as `FILE.v1.json`.
