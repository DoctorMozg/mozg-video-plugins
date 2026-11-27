'use strict';
// The pose maths of data/animkit-stage.js: stepping, holds, eases into a key, loops and swaps.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const stage = require(path.join(__dirname, '..', '..', 'data', 'animkit-stage.js'));
const motion = require(path.join(__dirname, '..', '..', 'data', 'ffkit-motion.js'));

const key = (t, v, extra) => Object.assign({ t, v, ease: 'linear', hold: false }, extra);
const track = (keys, extra) => Object.assign({ part: 'a', prop: 'x', stepping: 1, loop: false, keys }, extra);
const near = (actual, expected, label) => assert.ok(Math.abs(actual - expected) < 1e-9, label + ': ' + actual);

test.describe('stepping', () => {
  test('on ones every frame keeps its own time', () => {
    for (let frame = 0; frame < 48; frame += 1) near(stage.steppedTime(frame / 24, 24, 1), frame / 24, 'frame ' + frame);
  });

  test('on twos and threes a value holds for two and three frames', () => {
    const twos = [0, 1, 2, 3, 4, 5].map((f) => stage.steppedTime(f / 24, 24, 2) * 24);
    const threes = [0, 1, 2, 3, 4, 5].map((f) => stage.steppedTime(f / 24, 24, 3) * 24);
    assert.deepEqual(twos.map(Math.round), [0, 0, 2, 2, 4, 4]);
    assert.deepEqual(threes.map(Math.round), [0, 0, 0, 3, 3, 3]);
  });

  test('a time a hair below a frame still lands on that frame', () => {
    near(stage.steppedTime(2 / 24 - 1e-12, 24, 2), 2 / 24, 'frame 2');
  });
});

test.describe('held keys as show and hide', () => {
  const shown = track([key(0, 0, { hold: true }), key(1, 1, { hold: true }), key(2, 0, { hold: true })], { prop: 'opacity' });

  test('the value changes on the frame of the key and not a frame before', () => {
    const at = (frame) => stage.valueAt(shown, stage.steppedTime(frame, 24, 1) * 0 + frame / 24);
    assert.deepEqual([22, 23, 24, 25, 47, 48].map(at), [0, 0, 1, 1, 1, 0]);
  });
});

test.describe('an ease into a held key on twos', () => {
  const scene = (keys, extra) => ({
    fps: 24,
    defaults: { x: 0, y: 0, rotate: 0, scale: 1, scale_x: 1, scale_y: 1, opacity: 1, squash: 1 },
    parts: [{ id: 'a', parent: null, pivot: [0, 0], z: 0, art: '<rect/>', swaps: {}, swap_default: null }],
    tracks: [track(keys, Object.assign({ stepping: 2 }, extra))],
  });
  const x = (s, frame) => Number(stage.poseAt(s, frame / 24).a.x.toFixed(6));

  test('a held key on an odd frame shows on its own frame, not the one after', () => {
    const s = scene([key(0, 0), key(5 / 24, 10, { hold: true }), key(2, 10)]);
    assert.deepEqual([3, 4, 5, 6].map((f) => x(s, f)), [4, 8, 10, 10]);
  });

  test('a held key on an even frame, and a key that is not held, step as before', () => {
    const even = scene([key(0, 0), key(6 / 24, 10, { hold: true }), key(2, 10)]);
    assert.deepEqual([4, 5, 6].map((f) => x(even, f)), [6.666667, 6.666667, 10]);
    const free = scene([key(0, 0), key(5 / 24, 10), key(2, 10)]);
    assert.deepEqual([4, 5, 6].map((f) => x(free, f)), [8, 8, 10]);
  });

  test('on ones nothing changes, and a loop lands on its held key each round', () => {
    const ones = scene([key(0, 0), key(5 / 24, 10, { hold: true }), key(2, 10)], { stepping: 1 });
    assert.deepEqual([4, 5].map((f) => x(ones, f)), [8, 10]);
    const loop = scene([key(0, 0), key(5 / 24, 10, { hold: true }), key(8 / 24, 0)], { loop: true });
    assert.deepEqual([5, 13].map((f) => x(loop, f)), [10, 10]);
  });
});

test.describe('values between keys', () => {
  test('before the first key and after the last the value stands still', () => {
    const keys = [key(1, 10), key(2, 20)];
    assert.equal(stage.valueAt(track(keys), 0), 10);
    assert.equal(stage.valueAt(track(keys), 3), 20);
  });

  test('the ease of the later key shapes the move into it', () => {
    const keys = [key(0, 0), key(1, 100, { ease: 'cubic-in' })];
    near(stage.valueAt(track(keys), 0.5), 100 * motion.ease('cubic-in')(0.5), 'half way');
  });

  test('a hold key keeps its value until the next key', () => {
    const keys = [key(0, 0, { hold: true }), key(1, 100)];
    assert.equal(stage.valueAt(track(keys), 0.99), 0);
    assert.equal(stage.valueAt(track(keys), 1), 100);
  });

  test('a swap changes at its key and never blends', () => {
    const keys = [key(0, 'A'), key(0.5, 'D')];
    assert.equal(stage.valueAt(track(keys, { prop: 'swap' }), 0.49), 'A');
    assert.equal(stage.valueAt(track(keys, { prop: 'swap' }), 0.5), 'D');
  });

  test('a loop starts again after its last key', () => {
    const keys = [key(0, 0), key(1, 10)];
    near(stage.valueAt(track(keys, { loop: true }), 1.25), 2.5, 'second lap');
    near(stage.valueAt(track(keys, { loop: true }), 3.5), 5, 'fourth lap');
  });
});

test.describe('the pose of a scene', () => {
  const scene = {
    fps: 24,
    defaults: { x: 0, y: 0, rotate: 0, scale: 1, scale_x: 1, scale_y: 1, opacity: 1, squash: 1 },
    parts: [
      { id: 'body', parent: null, pivot: [5, 5], rest: { x: 100, y: 50 }, z: 0, art: '<rect/>', swaps: {}, swap_default: null },
      { id: 'mouth', parent: 'body', pivot: [0, 0], rest: {}, z: 0, art: null, swaps: { X: '', A: '' }, swap_default: 'X' },
    ],
    tracks: [
      { part: 'body', prop: 'rotate', stepping: 2, loop: false, keys: [key(0, 0), key(1, 24)] },
    ],
  };

  test('a property without a track keeps its default and a swap its first drawing', () => {
    const pose = stage.poseAt(scene, 0.5);
    assert.equal(pose.body.scale_x, 1);
    assert.equal(pose.mouth.swap, 'X');
  });

  test('a stepped track moves on every second frame only', () => {
    near(stage.poseAt(scene, 3 / 24).body.rotate, 2, 'frame 3 shows frame 2');
    near(stage.poseAt(scene, 4 / 24).body.rotate, 4, 'frame 4');
  });

  test('the transform turns and scales the art about its pivot, placed at its position', () => {
    const values = Object.assign({}, scene.defaults, { x: 103, y: 50, rotate: 10, scale_x: 2 });
    assert.equal(stage.transformOf(scene.parts[0], values),
      'translate(103 50) rotate(10) scale(2 1) translate(-5 -5)');
  });
});

test.describe('a part at rest', () => {
  const defaults = { x: 0, y: 0, rotate: 0, scale: 1, scale_x: 1, scale_y: 1, opacity: 1, squash: 1 };
  const part = { id: 'prop', parent: null, pivot: [4, 8], rest: { x: 50, y: 60, scale: 0.5, rotate: 30, opacity: 0.4 }, swaps: {} };
  const scene = (tracks) => ({ fps: 24, defaults, camera: {}, parts: [part], tracks });

  test('with no track the part stands at its own position, size, turn and opacity', () => {
    const values = stage.poseAt(scene([]), 0.5).prop;
    assert.equal(values.opacity, 0.4);
    assert.equal(stage.transformOf(part, values), 'translate(50 60) rotate(30) scale(0.5 0.5) translate(-4 -8)');
  });

  test('a key holds the value itself, and a stretch of one axis multiplies the scale', () => {
    const tracks = [
      { part: 'prop', prop: 'rotate', stepping: 1, loop: false, keys: [key(0, 20)] },
      { part: 'prop', prop: 'scale', stepping: 1, loop: false, keys: [key(0, 2)] },
      { part: 'prop', prop: 'scale_x', stepping: 1, loop: false, keys: [key(0, 3)] },
    ];
    const values = stage.poseAt(scene(tracks), 0.5).prop;
    assert.equal(stage.transformOf(part, values), 'translate(50 60) rotate(20) scale(6 2) translate(-4 -8)');
  });
});

test.describe('squash and follow', () => {
  const defaults = { x: 0, y: 0, rotate: 0, scale: 1, scale_x: 1, scale_y: 1, opacity: 1, squash: 1 };
  const part = (id, rest) => ({ id, parent: null, pivot: [0, 0], rest: rest || {}, z: 0, art: '<rect/>', swaps: {}, swap_default: null });

  test('a squash keeps the area of the art the same', () => {
    for (const squash of [0.4, 0.8, 1.3, 2]) {
      const values = Object.assign({}, defaults, { scale_x: 1.5, squash });
      const [sx, sy] = stage.transformOf(part('a'), values).match(/scale\(([^ ]+) ([^)]+)\)/).slice(1).map(Number);
      near(sx * sy, 1.5, 'squash ' + squash);
    }
  });

  test('down a chain each part repeats the one before later and smaller', () => {
    const scene = {
      fps: 24,
      defaults,
      parts: [part('t1'), part('t2'), part('t3')],
      tracks: [
        { part: 't1', prop: 'rotate', stepping: 1, loop: false, keys: [key(0, 0), key(0.5, 30), key(1, 0)] },
        { part: 't2', prop: 'rotate', stepping: 1, follow: { part: 't1', lag_s: 0.125, gain: 0.5 }, keys: [] },
        { part: 't3', prop: 'rotate', stepping: 1, follow: { part: 't2', lag_s: 0.125, gain: 0.5 }, keys: [] },
      ],
    };
    const peakOf = (id) => {
      let best = { t: 0, v: -Infinity };
      for (let f = 0; f <= 48; f += 1) {
        const v = stage.poseAt(scene, f / 24)[id].rotate;
        if (v > best.v + 1e-9) best = { t: f / 24, v };
      }
      return best;
    };
    const peaks = ['t1', 't2', 't3'].map(peakOf);
    near(peaks[1].t - peaks[0].t, 0.125, 'lag of t2');
    near(peaks[2].t - peaks[1].t, 0.125, 'lag of t3');
    near(peaks[1].v, 15, 'gain of t2');
    near(peaks[2].v, 7.5, 'gain of t3');
  });

  test('a follow repeats the change from rest: added to a turn, multiplied into a scale', () => {
    const scene = {
      fps: 24,
      defaults,
      parts: [part('arm', { rotate: 10, scale: 2 }), part('hand', { rotate: -20, scale: 0.5 })],
      tracks: [
        { part: 'arm', prop: 'rotate', stepping: 1, loop: false, keys: [key(0, 10), key(1, 40)] },
        { part: 'arm', prop: 'scale', stepping: 1, loop: false, keys: [key(0, 2), key(1, 3)] },
        { part: 'hand', prop: 'rotate', stepping: 1, follow: { part: 'arm', lag_s: 0, gain: 0.5 }, keys: [] },
        { part: 'hand', prop: 'scale', stepping: 1, follow: { part: 'arm', lag_s: 0, gain: 1 }, keys: [] },
      ],
    };
    const hand = stage.poseAt(scene, 1).hand;
    near(hand.rotate, -20 + 0.5 * 30, 'turn');
    near(hand.scale, 0.5 * 1.5, 'scale');
  });
});

test.describe('the multiplane camera', () => {
  const size = [960, 540];
  const camera = (extra) => Object.assign({ x: 0, y: 0, z: 0, zoom: 1, focus: 1, aperture: 0 }, extra);
  // Where a point of a layer's art lands on screen under the layer transform.
  const place = (transform, [x, y]) => {
    const [tx, ty, s, bx, by] = transform.match(/-?\d+(?:\.\d+)?(?:e[+-]?\d+)?/g).map(Number);
    return [tx + s * (x + bx), ty + s * (y + by)];
  };

  test('at rest every layer stays where it was drawn', () => {
    for (const depth of [0.5, 1, 4]) {
      const [x, y] = place(stage.layerTransform(camera(), depth, size), [100, 70]);
      near(x, 100, 'x at depth ' + depth);
      near(y, 70, 'y at depth ' + depth);
    }
  });

  test('a pan moves a layer by the pan over its depth', () => {
    const shift = (depth) => place(stage.layerTransform(camera({ x: 120 }), depth, size), [0, 0])[0];
    near(shift(1), -120, 'focal plane');
    near(shift(4), -30, 'far layer');
    near(shift(0.5), -240, 'near layer');
  });

  test('a dolly grows a near layer more than a far one, about the centre', () => {
    const grow = (depth) => {
      const [x] = place(stage.layerTransform(camera({ z: 0.5 }), depth, size), [580, 270]);
      return (x - 480) / 100;
    };
    near(grow(1), 2, 'depth 1 at half the distance');
    near(grow(4), 4 / 3.5, 'depth 4');
    const centre = place(stage.layerTransform(camera({ z: 0.5, zoom: 1.5 }), 3, size), [480, 270]);
    near(centre[0], 480, 'centre x holds');
    near(centre[1], 270, 'centre y holds');
  });

  test('the layer in focus is sharp and blur grows with distance from it', () => {
    const lens = camera({ focus: 2, aperture: 8 });
    near(stage.blurOf(lens, 2), 0, 'in focus');
    near(stage.blurOf(lens, 1), 4, 'nearer');
    near(stage.blurOf(lens, 8), 3, 'farther');
  });

  test('the pose carries the camera with its keyed values', () => {
    const scene = {
      fps: 24, defaults: {}, camera: camera(), parts: [],
      tracks: [{ part: 'camera', prop: 'x', stepping: 1, loop: false, keys: [key(0, 0), key(1, 48)] }],
    };
    const pose = stage.poseAt(scene, 0.5);
    near(pose.camera.x, 24, 'half way');
    assert.equal(pose.camera.zoom, 1);
  });
});

test.describe('paths and draw-on', () => {
  const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

  test('a path starts and ends on its first and last points and passes the ones between', () => {
    const points = [[0, 0], [100, 50], [200, 0]];
    const start = stage.pathAt(points, 0);
    const end = stage.pathAt(points, 1);
    assert.deepEqual([start.x, start.y], [0, 0]);
    near(end.x, 200, 'end x');
    near(end.y, 0, 'end y');
    const middle = stage.pathAt(points, 0.5);
    assert.ok(dist(middle, { x: 100, y: 50 }) < 0.5, 'through the middle point: ' + JSON.stringify(middle));
  });

  test('equal steps along the path cover equal distances', () => {
    const points = [[0, 0], [30, 80], [160, 90], [200, 0]];
    const steps = [];
    for (let i = 0; i < 20; i += 1) steps.push(dist(stage.pathAt(points, i / 20), stage.pathAt(points, (i + 1) / 20)));
    const mean = steps.reduce((a, b) => a + b) / steps.length;
    for (const step of steps) assert.ok(Math.abs(step / mean - 1) < 0.01, 'step ' + step + ' against ' + mean);
  });

  test('the heading follows the path, in degrees clockwise from +x', () => {
    near(stage.pathAt([[0, 0], [100, 0]], 0.5).angle, 0, 'right');
    near(stage.pathAt([[0, 0], [0, 100]], 0.5).angle, 90, 'down');
  });

  test('an oriented part sits on its path and turns with it', () => {
    const part = { pivot: [0, 0], path: [[0, 0], [0, 100]], orient: true };
    const values = { x: 10, y: 10, rotate: 5, scale: 1, scale_x: 1, scale_y: 1, squash: 1, along: 0.25 };
    assert.equal(stage.transformOf(part, values), 'translate(10 35) rotate(95) scale(1 1) translate(0 0)');
  });

  test('draw-on dashes a stroke of length 1, and a full stroke keeps no dash', () => {
    assert.deepEqual(stage.drawDash(0), { array: '1 1', offset: '1' });
    assert.deepEqual(stage.drawDash(0.25), { array: '1 1', offset: '0.75' });
    assert.equal(stage.drawDash(1), null);
  });
});

test.describe('morphs', () => {
  const square = 'M0,0L20,0L20,20L0,20Z';
  const triangle = 'M10,0L20,20L0,20Z';
  const bar = 'M0,8L40,8L40,12L0,12Z';
  const pairs = stage.morphs([square, triangle, bar]);

  test('a whole shape number shows that shape as written', () => {
    assert.equal(stage.morphAt(pairs, 0), square);
    assert.equal(stage.morphAt(pairs, 1), triangle);
    assert.equal(stage.morphAt(pairs, 2), bar);
  });

  test('between two shapes the path is new, and the same each time it is asked for', () => {
    const half = stage.morphAt(pairs, 1.5);
    assert.ok(![square, triangle, bar].includes(half));
    assert.equal(stage.morphAt(stage.morphs([square, triangle, bar]), 1.5), half);
  });

  test('a shape number past either end holds the end shape', () => {
    assert.equal(stage.morphAt(pairs, -1), square);
    assert.equal(stage.morphAt(pairs, 9), bar);
  });
});

test.describe('kinetic type', () => {
  test('words keep the space after them and letters split one by one', () => {
    assert.deepEqual(stage.splitText('Draw the line', 'word'), ['Draw ', 'the ', 'line']);
    assert.deepEqual(stage.splitText('ab c', 'letter'), ['a', 'b', ' ', 'c']);
  });

  test('units enter in turn: none at 0, all at 1, an earlier one always ahead', () => {
    const at = (reveal) => [0, 1, 2, 3, 4].map((i) => stage.unitProgress(reveal, i, 5, 3));
    assert.deepEqual(at(0), [0, 0, 0, 0, 0]);
    assert.deepEqual(at(1), [1, 1, 1, 1, 1]);
    for (const reveal of [0.2, 0.5, 0.8]) {
      const row = at(reveal);
      for (let i = 1; i < row.length; i += 1) assert.ok(row[i - 1] >= row[i], 'order at ' + reveal);
    }
    near(stage.unitProgress(0.5, 0, 5, 3), 1, 'first unit in by half way');
  });

  test('a rising unit starts low and transparent and lands in place', () => {
    assert.deepEqual(stage.unitLook('rise', 0, 40), { opacity: 0, drop: 24 });
    assert.deepEqual(stage.unitLook('rise', 1, 40), { opacity: 1, drop: 0 });
    assert.deepEqual(stage.unitLook('type', 0.01, 40), { opacity: 1, drop: 0 });
    assert.deepEqual(stage.unitLook('fade', 0.25, 40), { opacity: 0.25, drop: 0 });
  });
});

test.describe('line boil', () => {
  test('each noise drawing holds its frames and the cycle repeats', () => {
    const boil = { drawings: 3, frames: 2 };
    const shown = [];
    for (let frame = 0; frame < 14; frame += 1) shown.push(stage.boilDrawing(boil, frame / 24, 24));
    assert.deepEqual(shown, [0, 0, 1, 1, 2, 2, 0, 0, 1, 1, 2, 2, 0, 0]);
  });
});

test.describe('effects', () => {
  const shake = { speed: 6, seed: 3, reach: 11 };

  test('a shake stays inside its amplitude and is zero without one', () => {
    for (let frame = 0; frame < 96; frame += 1) {
      const [dx, dy] = stage.shakeAt(shake, 10, frame / 24);
      assert.ok(Math.abs(dx) <= 10 && Math.abs(dy) <= 10, 'frame ' + frame);
    }
    assert.deepEqual(stage.shakeAt(shake, 0, 0.5), [0, 0]);
    assert.deepEqual(stage.shakeAt(null, 10, 0.5), [0, 0]);
  });

  test('a shake depends on the time and the seed only, in any order of frames', () => {
    const forward = [0, 1, 2, 3, 4].map((f) => stage.shakeAt(shake, 10, f / 24));
    const backward = [4, 3, 2, 1, 0].map((f) => stage.shakeAt(shake, 10, f / 24)).reverse();
    assert.deepEqual(forward, backward);
    assert.notDeepEqual(stage.shakeAt(shake, 10, 0.5), stage.shakeAt({ ...shake, seed: 4 }, 10, 0.5));
    assert.notDeepEqual(forward[1], forward[2]);
  });

  test('haze is nothing on the focal plane and grows toward its amount behind it', () => {
    const haze = { color: '#c8d4e0', amount: 0.6 };
    const camera = { z: 0 };
    near(stage.hazeOf(haze, camera, 1), 0, 'focal plane');
    near(stage.hazeOf(haze, camera, 3), 0.4, 'depth 3');
    assert.ok(stage.hazeOf(haze, camera, 100) < 0.6);
    near(stage.hazeOf(haze, { z: 0.5 }, 1.5), 0, 'a push in brings a layer to the focal plane');
    near(stage.hazeOf(null, camera, 3), 0, 'no haze');
  });

  test('the haze matrix keeps alpha and mixes each channel toward the colour', () => {
    const values = stage.hazeMatrix('#ff8000', 0.25).split(' ').map(Number);
    assert.deepEqual(values.slice(0, 5), [0.75, 0, 0, 0, 0.25]);
    near(values[9], 0.25 * 128 / 255, 'green offset');
    assert.deepEqual(values.slice(15), [0, 0, 0, 1, 0]);
  });

  test('grain draws a new noise each frame and the same noise for the same frame', () => {
    const grain = { amount: 0.08, seed: 2 };
    const seeds = [0, 1, 2].map((f) => stage.grainSeed(grain, f / 24, 24));
    assert.equal(new Set(seeds).size, 3);
    assert.equal(stage.grainSeed(grain, 2 / 24 - 1e-12, 24), seeds[2]);
  });
});
