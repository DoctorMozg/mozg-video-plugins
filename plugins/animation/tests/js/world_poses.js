'use strict';
// World matrices of every part at sampled frames, composed from the player's own transformOf, so
// a test can hold the poses of a scene still across a change of its file format.
const fs = require('node:fs');
const path = require('node:path');

const stage = require(path.join(__dirname, '..', '..', 'data', 'animkit-stage.js'));

const multiply = (m, k) => [
  m[0] * k[0] + m[2] * k[1], m[1] * k[0] + m[3] * k[1],
  m[0] * k[2] + m[2] * k[3], m[1] * k[2] + m[3] * k[3],
  m[0] * k[4] + m[2] * k[5] + m[4], m[1] * k[4] + m[3] * k[5] + m[5],
];

function matrixOf(transform) {
  let m = [1, 0, 0, 1, 0, 0];
  for (const [, name, args] of transform.matchAll(/(translate|rotate|scale)\(([^)]*)\)/g)) {
    const n = args.trim().split(/[\s,]+/).map(Number);
    if (name === 'translate') m = multiply(m, [1, 0, 0, 1, n[0], n[1]]);
    if (name === 'scale') m = multiply(m, [n[0], 0, 0, n[1], 0, 0]);
    if (name === 'rotate') {
      const r = n[0] * Math.PI / 180;
      m = multiply(m, [Math.cos(r), Math.sin(r), -Math.sin(r), Math.cos(r), 0, 0]);
    }
  }
  return m;
}

function worldPoses(scene, frames) {
  const byId = Object.fromEntries(scene.parts.map((p) => [p.id, p]));
  const out = {};
  for (const frame of frames) {
    const pose = stage.poseAt(scene, frame / scene.fps);
    const world = {};
    const of = (id) => {
      if (!world[id]) {
        const part = byId[id];
        const own = matrixOf(stage.transformOf(part, pose[id]));
        world[id] = part.parent ? multiply(of(part.parent), own) : own;
      }
      return world[id];
    };
    out[frame] = Object.fromEntries(scene.parts.map((p) => [p.id, of(p.id).map((v) => Math.round(v * 1e6) / 1e6)]));
  }
  return out;
}

if (require.main === module) {
  const [file, ...frames] = process.argv.slice(2);
  const scene = JSON.parse(fs.readFileSync(file, 'utf8'));
  process.stdout.write(JSON.stringify(worldPoses(scene, frames.map(Number))));
}

module.exports = { worldPoses, matrixOf };
