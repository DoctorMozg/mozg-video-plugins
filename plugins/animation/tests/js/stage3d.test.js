'use strict';
// The maths of data/animkit-stage3d.js: sun angles, facing, card frames, camera keys and layout.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const stage = require(path.join(__dirname, '..', '..', 'data', 'animkit-stage3d.js'));
const motion = require(path.join(__dirname, '..', '..', 'data', 'ffkit-motion.js'));

const near = (actual, expected, label) => assert.ok(Math.abs(actual - expected) < 1e-9, label + ': ' + actual + ' vs ' + expected);
const nearAll = (actual, expected, label) => expected.forEach((v, i) => near(actual[i], v, label + '[' + i + ']'));
const place = (extra) => Object.assign({ parent: null, rests: null, side: null, position: [0, 0, 0] }, extra);
const object = (id, extra, more) => Object.assign({ id, place: place(extra), faces: null, rotate: [0, 0, 0], keys: [] }, more);
const on = (parent, position = [0, 0, 0]) => ({ parent, rests: 'on', position });
const against = (parent, side, position = [0, 0, 0]) => ({ parent, rests: 'against', side, position });
const box = (hx, hz, h) => ({ hx, hz, h, pivot: [0, 0, 0] });
const boxes = {
  house: box(1.2, 1, 2.4), crate: box(0.25, 0.25, 0.5), lamp: box(0.05, 0.05, 0.4),
  body: box(0.2, 0.1, 0.6), arm: box(0.25, 0.05, 0.05), hand: box(0.05, 0.05, 0.05), paper: box(0.1, 0.01, 0.15),
};
const measure = (id) => boxes[id];
const baseOf = (placed, id) => stage.pointOf(placed.get(id).world, [0, 0, 0]);

test.describe('sun and facing', () => {
  test('azimuth 0 lights from the camera side, 90 from the right, 90 elevation from above', () => {
    nearAll(stage.sunDirection(0, 0), [0, 0, 1], 'front');
    nearAll(stage.sunDirection(90, 0), [1, 0, 0], 'right');
    nearAll(stage.sunDirection(0, 90), [0, 1, 0], 'overhead');
  });

  test('yaw turns the front (+z) towards a point', () => {
    near(stage.yawTowards([0, 0, 0], [0, 0, 5]), 0, 'ahead');
    near(stage.yawTowards([0, 0, 0], [5, 0, 0]), 90, 'right');
    near(stage.yawTowards([1, 0, 1], [1, 0, -4]), 180, 'behind');
  });

  test('a card plays one drawing per frame and loops', () => {
    assert.deepEqual([0, 1, 2, 3, 4].map((f) => stage.cardFrame(f / 24, 24, 3)), [0, 1, 2, 0, 1]);
  });
});

test.describe('camera keys', () => {
  const camera = {
    position: [0, 1, 10], target: [0, 1, 0], fov_y: 40, roll: 0,
    keys: [{ t: 1, position: [0, 1, 6], target: null, fov_y: null, ease: 'linear' },
      { t: 2, position: null, target: 'house', fov_y: 30, ease: 'linear' }],
  };
  const point = (id) => ({ house: [2, 1.2, 0] })[id];

  test('a property eases from the base into each key that sets it', () => {
    nearAll(stage.cameraAt(camera, 0.5, motion.ease, point).position, [0, 1, 8], 'halfway in');
    near(stage.cameraAt(camera, 1.5, motion.ease, point).fov, 32.5, 'fov eases from 0 to 2 s, past the key without one');
  });

  test('a target named by id is the centre of that object, and the last key holds', () => {
    const late = stage.cameraAt(camera, 5, motion.ease, point);
    nearAll(late.target, [2, 1.2, 0], 'target');
    nearAll(late.position, [0, 1, 6], 'position');
  });

  test('the ease of the later key shapes the move', () => {
    const eased = Object.assign({}, camera, { keys: [Object.assign({}, camera.keys[0], { ease: 'cubic-in' })] });
    near(stage.cameraAt(eased, 0.5, motion.ease, point).position[2], 10 - 4 * 0.125, 'cubic in');
  });
});

test.describe('layout', () => {
  test('parents come before their children, whatever the file order', () => {
    const order = stage.nodeOrder([object('lamp', on('crate')), object('crate', on('house')), object('house', {})]);
    assert.deepEqual(order.map((item) => item.id), ['house', 'crate', 'lamp']);
  });

  test('on stacks on the top of the parent, moved by its position', () => {
    const placed = stage.solveLayout([
      object('house', { position: [1, 0, 2] }), object('crate', on('house', [0.3, 0.1, -0.2])), object('lamp', on('crate')),
    ], measure, [0, 1, 10]);
    nearAll(baseOf(placed, 'crate'), [1.3, 2.5, 1.8], 'crate');
    near(baseOf(placed, 'lamp')[1], 3.0, 'lamp on crate');
  });

  test('against touches each side, slides along it and keeps the parent floor', () => {
    const cases = { left: [[0, 0, 0.5], [-1.45, 0.5]], right: [[0, 0, 0.5], [1.45, 0.5]], back: [[0.5, 0, 0], [0.5, -1.25]], front: [[0.5, 0, 0], [0.5, 1.25]] };
    for (const [side, [position, [x, z]]] of Object.entries(cases)) {
      const placed = stage.solveLayout([object('house', {}), object('crate', against('house', side, position))], measure, [0, 1, 10]);
      nearAll(baseOf(placed, 'crate'), [x, 0, z], side);
    }
  });

  test('a position out from the side holds an object off it', () => {
    const placed = stage.solveLayout([object('house', {}), object('crate', against('house', 'right', [0.2, 0, 0]))], measure, [0, 1, 10]);
    near(baseOf(placed, 'crate')[0], 1.65, 'gap');
  });

  test('faces turns towards the camera or another object; a rotate yaw stays as given', () => {
    const placed = stage.solveLayout([
      object('house', {}, { faces: 'camera' }), object('crate', { position: [4, 0, 0] }, { faces: 'house' }),
      object('lamp', { position: [0, 0, 3] }, { rotate: [0, 45, 0] }),
    ], measure, [10, 1, 0]);
    near(stage.yawOf(placed.get('house').world), 90, 'to camera');
    near(stage.yawOf(placed.get('crate').world), -90, 'to house');
    near(stage.yawOf(placed.get('lamp').world), 45, 'fixed');
  });

  test('what rests on a turned parent turns with it, its offset included', () => {
    const placed = stage.solveLayout([
      object('house', {}, { rotate: [0, 90, 0] }), object('crate', on('house', [0.3, 0, 0])),
    ], measure, [0, 1, 10]);
    nearAll(baseOf(placed, 'crate'), [0, 2.4, -0.3], 'the offset turns');
    near(stage.yawOf(placed.get('crate').world), 90, 'and so does the crate');
  });

  test('a chain of children follows each turn up the chain: body, arm, hand, paper', () => {
    const chain = [
      object('body', { position: [0, 1, 0] }),
      object('arm', { parent: 'body', position: [0.5, 0, 0] }, { rotate: [0, 0, 40] }),
      object('hand', { parent: 'arm', position: [0.4, 0, 0] }),
      object('paper', { parent: 'hand', position: [0.1, 0, 0] }),
    ];
    const placed = stage.solveLayout(chain, measure, [0, 1, 10]);
    const [c, s] = [Math.cos(40 * Math.PI / 180), Math.sin(40 * Math.PI / 180)];
    nearAll(baseOf(placed, 'paper'), [0.5 + 0.5 * c, 1 + 0.5 * s, 0], 'paper at the end of the raised arm');
  });
});

test.describe('object keys', () => {
  const walker = object('puppet', { position: [-2, 0, 1] }, {
    rotate: [0, 90, 0],
    keys: [{ t: 1, ease: 'linear', x: 0, y: 0.5, z: 1 }, { t: 2, ease: 'linear', yaw: 0, scale: 2, opacity: 0 }],
  });

  test('each keyed channel eases from its base and holds after its last key', () => {
    const half = stage.poseAt(walker, 0.5, motion.ease);
    nearAll([half.x, half.y, half.z], [-1, 0.25, 1], 'position halfway');
    near(half.yaw, 90 - 22.5, 'yaw eases from 0 to 2 s');
    const late = stage.poseAt(walker, 3, motion.ease);
    nearAll([late.x, late.z], [0, 1], 'position holds');
    assert.deepEqual([late.scale, late.opacity, late.yaw], [2, 0, 0]);
  });

  test('an object with no keys keeps its place, a scale and an opacity of 1', () => {
    const still = stage.poseAt(object('crate', on('house', [0.2, 0, 0])), 1, motion.ease);
    assert.deepEqual([still.x, still.y, still.z, still.yaw, still.scale, still.opacity], [0.2, 0, 0, 0, 1, 1]);
  });

  test('a starting scale and opacity hold until the first key and ease from there', () => {
    const shelf = object('crate', {}, {
      scale: 0.03, opacity: 0, keys: [{ t: 1, ease: 'linear' }, { t: 2, ease: 'linear', scale: 1, opacity: 1 }],
    });
    const start = stage.poseAt(shelf, 0, motion.ease);
    assert.deepEqual([start.scale, start.opacity], [0.03, 0]);
    const half = stage.poseAt(shelf, 1.5, motion.ease);
    near(half.scale, 0.03 + 0.97 * 0.75, 'scale eases from its start over 0 to 2 s');
    near(half.opacity, 0.75, 'opacity too');
  });

  test('pitch and roll turn about the pivot, which stays on its mount', () => {
    const lever = object('crate', against('house', 'right'), { rotate: [0, 0, 10], keys: [{ t: 1, ease: 'linear', pitch: 50 }] });
    const objects = [object('house', {}), lever];
    const at = (t) => stage.solveLayout(objects, measure, [0, 1, 10], (item) => stage.poseAt(item, t, motion.ease));
    nearAll(baseOf(at(0.5), 'crate'), baseOf(at(0), 'crate'), 'the hinge stays on its mount');
    assert.deepEqual([stage.poseAt(lever, 0.5, motion.ease).pitch, stage.poseAt(lever, 0.5, motion.ease).roll], [25, 10]);
  });

  test('what rests on a moving parent goes with it, and grows with its scale', () => {
    const cart = object('house', {}, { keys: [{ t: 1, ease: 'linear', x: 4, scale: 2 }] });
    const placed = stage.solveLayout([cart, object('crate', on('house'))], measure, [0, 1, 10], (item) => stage.poseAt(item, 1, motion.ease));
    nearAll(baseOf(placed, 'crate'), [4, 4.8, 0], 'crate rides on the doubled house');
    near(placed.get('crate').scale, 2, 'and doubles with it');
  });
});

test.describe('card playback', () => {
  const at = (play, count, times) => times.map((t) => stage.cardFrame(t, 24, count, play));

  test('a rate plays drawings a second from the start time, holding the first drawing before it', () => {
    assert.deepEqual(at({ start: 0.5, rate: 12, mode: 'loop' }, 3, [0, 0.49, 0.5, 0.55, 0.6, 0.7, 0.76]), [0, 0, 0, 0, 1, 2, 0]);
  });

  test('once stops on the last drawing and hold keeps the first', () => {
    assert.deepEqual(at({ start: 0, rate: null, mode: 'once' }, 3, [0, 1 / 24, 2 / 24, 5 / 24]), [0, 1, 2, 2]);
    assert.deepEqual(at({ start: 0, rate: 12, mode: 'hold' }, 3, [0, 0.5, 1]), [0, 0, 0]);
  });
});

test.describe('depth of field', () => {
  // 2 * atan(12 / 50) degrees: a 50 mm lens on a 24 mm high frame.
  const fov50 = 2 * Math.atan(12 / 50) / (Math.PI / 180);

  test('the lens follows the vertical field of view of a 24 mm frame', () => {
    const lens = stage.lens(fov50, 2, 1280);
    near(lens.focal, 0.05, 'focal length in metres');
    near(lens.spread, (0.05 / 2) * 0.05 * 1280 / 0.024, 'aperture times focal length, in frame pixels');
  });

  test('blur grows with distance from the plane of focus, more in front than behind', () => {
    const lens = stage.lens(fov50, 2, 1280);
    near(stage.cocPixels(lens, 4, 4), 0, 'in focus');
    const front = stage.cocPixels(lens, 2, 4);
    const behind = stage.cocPixels(lens, 8, 4);
    assert.ok(front > behind && behind > 0, front + ' then ' + behind);
    near(stage.cocPixels(stage.lens(fov50, 4, 1280), 2, 4), front / 2, 'one stop down halves it');
  });

  const camera = (focus, keys = []) => ({ position: [0, 1, 10], target: [0, 1, 0], fov_y: 40, roll: 0, keys, focus });
  const depthOf = (spec) => (spec.on === 'near' ? 3 : spec.distance !== null ? spec.distance : 10);
  const spec = (extra) => Object.assign({ on: null, distance: null, f_stop: null, tilt: null }, extra);

  test('focus is the target unless set, and off when the stage or the look says so', () => {
    assert.equal(stage.focusAt(camera(null), 0, motion.ease, depthOf, null), null);
    assert.equal(stage.focusAt(camera('off'), 0, motion.ease, depthOf, { f_stop: 4, tilt: 0 }), null);
    assert.deepEqual(stage.focusAt(camera(null), 0, motion.ease, depthOf, { f_stop: 4, tilt: 0 }), { distance: 10, fStop: 4, tilt: 0 });
    assert.deepEqual(stage.focusAt(camera(null), 0, motion.ease, depthOf, stage.LOOKS.miniature.dof), { distance: 10, fStop: 0.7, tilt: -45 });
    assert.deepEqual(stage.focusAt(camera(spec({ on: 'near', tilt: -6 })), 0, motion.ease, depthOf, null), { distance: 3, fStop: 4, tilt: -6 });
  });

  test('a key pulls focus and the f-stop, eased like the camera', () => {
    const pulled = camera(spec({ distance: 2, f_stop: 2 }), [
      { t: 1, position: null, target: null, fov_y: null, ease: 'linear', focus: spec({ on: 'near', f_stop: 8 }) },
    ]);
    const half = stage.focusAt(pulled, 0.5, motion.ease, depthOf, null);
    near(half.distance, 2.5, 'distance');
    near(half.fStop, 5, 'f-stop');
  });
});

test.describe('looks', () => {
  test('each look names a tone map, a sun and an effect plan', () => {
    assert.deepEqual(Object.keys(stage.LOOKS), ['miniature', 'realistic', 'toon']);
    for (const [name, look] of Object.entries(stage.LOOKS)) {
      assert.match(look.tone, /ToneMapping$/, name);
      assert.ok(look.sun.intensity > 0 && look.sun.elevation > 0, name);
    }
    assert.ok(stage.LOOKS.toon.ramp.length >= 2 && stage.LOOKS.toon.ao === null && stage.LOOKS.toon.outline > 0, 'toon has a ramp and an outline, no AO');
  });

  test('grain changes every frame and repeats for the same frame', () => {
    assert.deepEqual([0, 1 / 24, 2 / 24, 1 / 24].map((t) => stage.frameSeed(t, 24)), [1, 2, 3, 2]);
  });
});
