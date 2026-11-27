'use strict';
// Where each object of a stage stands at sampled frames, from the stage page's own layout, so a
// test can hold the placement of a stage still across a change of its file format.
const fs = require('node:fs');
const path = require('node:path');

const stage3d = require(path.join(__dirname, '..', '..', 'data', 'animkit-stage3d.js'));
const motion = require(path.join(__dirname, '..', '..', 'data', 'ffkit-motion.js'));

// The box a primitive of `size` has when turned by yaw, as the page measures it with Box3.
function measureOf(objects) {
  const byId = Object.fromEntries(objects.map((o) => [o.id, o]));
  return (id, yaw) => {
    const { size: [sx, sy, sz], pivot } = byId[id];
    const r = yaw * Math.PI / 180;
    const [c, s] = [Math.abs(Math.cos(r)), Math.abs(Math.sin(r))];
    return { hx: (c * sx + s * sz) / 2, hz: (s * sx + c * sz) / 2, h: sy, pivot: [(pivot[0] - 0.5) * sx, pivot[1] * sy, (pivot[2] - 0.5) * sz] };
  };
}

const round = (v) => Math.round(v * 1e6) / 1e6;

// Each object's world matrix (row-major 3x4) and opacity at each frame.
function stagePoses(stage, frames) {
  const measure = measureOf(stage.objects);
  const out = {};
  for (const frame of frames) {
    const t = frame / stage.fps;
    // The page lays out with the camera's first position; a card re-faces the camera as it draws.
    const placed = stage3d.solveLayout(stage.objects, measure, stage.camera.position, (item) => stage3d.poseAt(item, t, motion.ease));
    out[frame] = Object.fromEntries([...placed].map(([id, p]) => [id, [...p.world, p.opacity].map(round)]));
  }
  return out;
}

if (require.main === module) {
  const [file, ...frames] = process.argv.slice(2);
  const stage = JSON.parse(fs.readFileSync(file, 'utf8'));
  process.stdout.write(JSON.stringify(stagePoses(stage, frames.map(Number))));
}

module.exports = { stagePoses, measureOf };
