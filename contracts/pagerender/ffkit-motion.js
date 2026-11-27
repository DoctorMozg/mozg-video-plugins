// Eased motion for the template pages: curves, timed progress, staggered units and reveals.
// Everything is a pure function of the frame time, so a seek to any frame draws the same picture.
(function (root) {
  'use strict';

  const cubicIn = (p) => p * p * p;
  const cubicOut = (p) => 1 - Math.pow(1 - p, 3);
  const expoIn = (p) => (p <= 0 ? 0 : Math.pow(2, 10 * p - 10));
  const expoOut = (p) => (p >= 1 ? 1 : 1 - Math.pow(2, -10 * p));
  const BACK = 1.70158;

  // A damped spring from rest at 0 to 1, settled by p = 1 (about 0.4 % left, then snapped).
  function spring(p) {
    if (p <= 0) return 0;
    if (p >= 1) return 1;
    const zeta = 0.45;
    const omega = 12;
    const damped = omega * Math.sqrt(1 - zeta * zeta);
    const decay = Math.exp(-zeta * omega * p);
    return 1 - decay * (Math.cos(damped * p) + ((zeta * omega) / damped) * Math.sin(damped * p));
  }

  const EASINGS = {
    linear: (p) => p,
    'cubic-in': cubicIn,
    'cubic-out': cubicOut,
    'cubic-in-out': (p) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2),
    'expo-in': expoIn,
    'expo-out': expoOut,
    'expo-in-out': (p) => (p <= 0 ? 0 : p >= 1 ? 1
      : p < 0.5 ? Math.pow(2, 20 * p - 10) / 2 : (2 - Math.pow(2, -20 * p + 10)) / 2),
    'back-out': (p) => 1 + (BACK + 1) * Math.pow(p - 1, 3) + BACK * Math.pow(p - 1, 2),
    spring,
  };

  function ease(name) {
    const curve = EASINGS[name];
    if (!curve) throw new Error('no easing ' + name + '; the easings are ' + Object.keys(EASINGS).join(', '));
    return curve;
  }

  // The eased progress of a move that starts at `start` and lasts `duration` seconds, at time t.
  function progress(t, start, duration, name) {
    const linear = duration > 0 ? Math.min(1, Math.max(0, (t - start) / duration)) : (t >= start ? 1 : 0);
    return ease(name)(linear);
  }

  // How far unit `index` has come in and gone out at time t: `enter` and `exit` are 0 to 1.
  function phases(t, index, timing) {
    const begin = timing.delay + index * timing.stagger;
    const leave = timing.total - timing.exit;
    return {
      enter: progress(t, begin, timing.enter, timing.ease_in),
      exit: timing.exit > 0 ? progress(t, leave, timing.exit, timing.ease_out) : 0,
    };
  }

  // The inline style of a unit for a reveal mode; `u` is one hundredth of the short side in px.
  function revealStyle(mode, enter, exit, u) {
    const shown = Math.max(0, Math.min(1, enter)) * (1 - exit);
    switch (mode) {
      case 'fade':
        return { opacity: String(shown) };
      case 'rise':
        return { opacity: String(shown), transform: 'translateY(' + ((1 - enter) * 4 * u - exit * 2 * u) + 'px)' };
      case 'wipe':
        return { clipPath: 'inset(0 ' + (1 - Math.min(1, enter)) * 100 + '% 0 ' + exit * 100 + '%)' };
      case 'mask':
        return { transform: 'translateY(' + ((1 - enter) * 110 - exit * 110) + '%)' };
      case 'blur':
        return { opacity: String(shown), filter: 'blur(' + Math.max(0, (1 - enter) + exit) * 1.5 * u + 'px)' };
      case 'track':
        return { opacity: String(shown), letterSpacing: Math.max(0, 1 - enter + exit) * 0.6 + 'em' };
      default:
        throw new Error('no reveal ' + mode);
    }
  }

  // The text of a counter at `value`: a number, a stopwatch (m:ss) or a clock time (HH:MM).
  function formatCount(value, format, decimals) {
    if (format === 'clock') {
      const minutes = Math.max(0, Math.floor(value));
      return String(Math.floor(minutes / 60) % 24).padStart(2, '0') + ':' + String(minutes % 60).padStart(2, '0');
    }
    if (format === 'stopwatch') {
      const seconds = Math.max(0, Math.floor(value));
      return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
    }
    const fixed = Math.abs(value).toFixed(decimals);
    const [whole, part] = fixed.split('.');
    const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (value < 0 && Number(fixed) !== 0 ? '-' : '') + grouped + (part ? '.' + part : '');
  }

  // Splits `text` into units by line or word; a unit clips its inner span only for a mask reveal,
  // since a blur or a wide tracking would be cut at its edges.
  function splitUnits(container, text, by, clip) {
    const pieces = by === 'line' ? text.split('\n') : by === 'word' ? text.split(/(\s+)/) : [text];
    const units = [];
    for (const piece of pieces) {
      if (by === 'word' && /^\s+$/.test(piece)) {
        container.appendChild(document.createTextNode(piece.includes('\n') ? '\n' : ' '));
        continue;
      }
      const outer = document.createElement('span');
      outer.className = 'ffkit-unit';
      outer.style.display = by === 'line' ? 'block' : 'inline-block';
      outer.style.overflow = clip ? 'hidden' : 'visible';
      outer.style.verticalAlign = 'bottom';
      const inner = document.createElement('span');
      inner.style.display = 'inline-block';
      inner.textContent = piece;
      outer.appendChild(inner);
      container.appendChild(outer);
      units.push(inner);
    }
    return units;
  }

  const Motion = { EASINGS, ease, progress, phases, revealStyle, formatCount, splitUnits };
  if (typeof module === 'object' && module.exports) module.exports = Motion;
  else root.ffkitMotion = Motion;
})(typeof window !== 'undefined' ? window : globalThis);
