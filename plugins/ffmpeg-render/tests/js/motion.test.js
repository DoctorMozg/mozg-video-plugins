'use strict';
// The curves and helpers of data/ffkit-motion.js, which every template page draws its motion with.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const motion = require(path.join(__dirname, '..', '..', 'data', 'ffkit-motion.js'));
const NAMES = Object.keys(motion.EASINGS);
const OVERSHOOT = ['back-out', 'spring'];
const steps = (n) => Array.from({ length: n + 1 }, (_, i) => i / n);

test.describe('the curves', () => {
  test('every curve starts at 0 and ends at 1', () => {
    for (const name of NAMES) {
      assert.ok(Math.abs(motion.ease(name)(0)) < 1e-9, name + ' at 0');
      assert.ok(Math.abs(motion.ease(name)(1) - 1) < 1e-9, name + ' at 1');
    }
  });

  test('the curves that do not overshoot never go back and stay inside 0 to 1', () => {
    for (const name of NAMES.filter((n) => !OVERSHOOT.includes(n))) {
      const values = steps(200).map(motion.ease(name));
      values.forEach((v, i) => {
        assert.ok(v >= -1e-9 && v <= 1 + 1e-9, name + ' leaves 0..1 at step ' + i);
        if (i) assert.ok(v >= values[i - 1] - 1e-9, name + ' goes back at step ' + i);
      });
    }
  });

  test('back-out and spring pass the end once and settle on it', () => {
    for (const name of OVERSHOOT) {
      const peak = Math.max(...steps(400).map(motion.ease(name)));
      assert.ok(peak > 1.02 && peak < 1.4, name + ' peaks at ' + peak);
      assert.ok(Math.abs(motion.ease(name)(0.95) - 1) < 0.02, name + ' has not settled');
    }
  });

  test('an out curve is ahead of linear halfway and an in curve behind it', () => {
    for (const kind of ['cubic', 'expo']) {
      assert.ok(motion.ease(kind + '-out')(0.5) > 0.5);
      assert.ok(motion.ease(kind + '-in')(0.5) < 0.5);
      assert.ok(Math.abs(motion.ease(kind + '-in-out')(0.5) - 0.5) < 1e-9);
    }
  });

  test('an unknown curve names the known ones', () => {
    assert.throws(() => motion.ease('bounce'), /no easing bounce; the easings are linear, cubic-in/);
  });
});

test.describe('timing', () => {
  test('progress holds at 0 before the start and at 1 after the end', () => {
    assert.equal(motion.progress(0.5, 1, 2, 'linear'), 0);
    assert.equal(motion.progress(2, 1, 2, 'linear'), 0.5);
    assert.equal(motion.progress(9, 1, 2, 'linear'), 1);
    assert.equal(motion.progress(1, 1, 0, 'linear'), 1);
  });

  test('each unit enters one stagger after the one before and all leave together', () => {
    const timing = { delay: 0.2, stagger: 0.1, enter: 0.5, exit: 0.4, total: 3, ease_in: 'linear', ease_out: 'linear' };
    const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-9, actual + ' is not ' + expected);
    near(motion.phases(0.45, 0, timing).enter, 0.5);
    near(motion.phases(0.45, 1, timing).enter, 0.3);
    near(motion.phases(2.8, 0, timing).exit, 0.5);
    near(motion.phases(2.8, 3, timing).exit, 0.5);
  });
});

test.describe('reveals', () => {
  test('a unit fully in and not leaving is drawn as it is', () => {
    assert.equal(motion.revealStyle('fade', 1, 0, 10).opacity, '1');
    assert.equal(motion.revealStyle('wipe', 1, 0, 10).clipPath, 'inset(0 0% 0 0%)');
    assert.equal(motion.revealStyle('mask', 1, 0, 10).transform, 'translateY(0%)');
    assert.equal(motion.revealStyle('blur', 1, 0, 10).filter, 'blur(0px)');
    assert.equal(motion.revealStyle('track', 1, 0, 10).letterSpacing, '0em');
  });

  test('a unit not yet in is hidden by its own means', () => {
    assert.equal(motion.revealStyle('wipe', 0, 0, 10).clipPath, 'inset(0 100% 0 0%)');
    assert.equal(motion.revealStyle('mask', 0, 0, 10).transform, 'translateY(110%)');
    assert.equal(motion.revealStyle('rise', 0, 0, 10).opacity, '0');
  });
});

test.describe('counter text', () => {
  test('numbers are grouped by thousands with their decimals', () => {
    assert.equal(motion.formatCount(1234567.891, 'number', 2), '1,234,567.89');
    assert.equal(motion.formatCount(-42, 'number', 0), '-42');
    assert.equal(motion.formatCount(-0.001, 'number', 1), '0.0');
  });

  test('a clock shows minutes of the day as HH:MM and a stopwatch seconds as m:ss', () => {
    assert.equal(motion.formatCount(167, 'clock', 0), '02:47');
    assert.equal(motion.formatCount(24 * 60 + 5, 'clock', 0), '00:05');
    assert.equal(motion.formatCount(125.9, 'stopwatch', 0), '2:05');
  });
});
