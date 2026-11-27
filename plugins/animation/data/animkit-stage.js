// The stage of an animkit scene: the pose of every part at time t, and an SVG that shows it.
// The pose is a pure function of t, so a seek to any frame draws the same picture. animkit
// checks the scene before it reaches the page; this file trusts it.
(function (root) {
  'use strict';

  const inNode = typeof module === 'object' && module.exports;
  const motion = inNode ? require('./ffkit-motion.js') : root.ffkitMotion;
  const flubber = inNode ? require('./vendor/flubber/flubber.min.js') : root.flubber;
  const SVG = 'http://www.w3.org/2000/svg';

  // Times this close are one instant, whatever the float arithmetic made of them.
  const LANDING_EPSILON = 1e-9;

  // On twos a value changes every second frame: t snaps to the start of its step.
  function steppedTime(t, fps, step) {
    const frame = Math.round(t * fps);
    return (Math.floor(frame / step) * step) / fps;
  }

  // A key's ease shapes the move into it; a hold key keeps its value until the next key.
  function valueAt(track, t) {
    const keys = track.keys;
    let at = t;
    if (track.loop) {
      const period = keys[keys.length - 1].t;
      at = ((t % period) + period) % period;
    }
    if (at <= keys[0].t) return keys[0].v;
    for (let i = 1; i < keys.length; i += 1) {
      const from = keys[i - 1];
      const to = keys[i];
      if (at < to.t) {
        if (typeof from.v === 'string' || from.hold) return from.v;
        const p = motion.ease(to.ease)((at - from.t) / (to.t - from.t));
        return from.v + (to.v - from.v) * p;
      }
    }
    return keys[keys.length - 1].v;
  }

  // A held key is a pose the eye must see on its own frame: when one falls inside the step that
  // t sits in, the track shows it from that frame on, so an ease into it lands on time instead of
  // a frame late, with its last stair as big as the ease leaves it.
  function landOnHeldKey(track, stepped, t) {
    const keys = track.keys;
    const period = track.loop ? keys[keys.length - 1].t : 0;
    const base = period ? Math.floor(t / period) * period : 0;
    let at = stepped;
    for (const key of keys) {
      const when = base + key.t;
      if (key.hold && when > at + LANDING_EPSILON && when <= t + LANDING_EPSILON) at = when;
    }
    return at;
  }

  // A follow track repeats its driver's change from rest lag_s later, times gain: added to the
  // part's own rest for a position or a turn, multiplied into it for scale; any other property takes
  // the driver's value times gain. Down a chain of parts this is overlap and follow-through. Each
  // track keeps its own stepping.
  function sample(scene, rests, byKey, track, t) {
    const at = steppedTime(t, scene.fps, track.stepping);
    if (!track.follow) return valueAt(track, landOnHeldKey(track, at, t));
    const { part, gain, lag_s: lag } = track.follow;
    const value = sample(scene, rests, byKey, byKey[part + '.' + track.prop], at - lag);
    const [own, from] = [rests[track.part][track.prop], rests[part][track.prop]];
    if (ADDED.includes(track.prop)) return own + gain * (value - from);
    if (track.prop === 'scale') return own * gain * (value / from);
    return gain * value;
  }

  const ADDED = ['x', 'y', 'rotate'];

  // Every part's values at time t; a property without a track keeps its rest, else its default.
  function poseAt(scene, t) {
    const pose = { camera: Object.assign({}, scene.camera) };
    const rests = {};
    const byKey = {};
    for (const part of scene.parts) {
      rests[part.id] = Object.assign({}, scene.defaults, part.rest);
      pose[part.id] = Object.assign({}, rests[part.id], { swap: part.swap_default });
    }
    for (const track of scene.tracks) byKey[track.part + '.' + track.prop] = track;
    for (const track of scene.tracks) {
      pose[track.part][track.prop] = sample(scene, rests, byKey, track, t);
    }
    return pose;
  }

  const SAMPLES_PER_SPAN = 32;

  // A Catmull-Rom spline through the points, so an arc passes through every point it is given.
  function splinePoint(points, span, u) {
    const p0 = points[Math.max(span - 1, 0)];
    const p1 = points[span];
    const p2 = points[span + 1];
    const p3 = points[Math.min(span + 2, points.length - 1)];
    const u2 = u * u;
    const u3 = u2 * u;
    const axis = (i) => 0.5 * (2 * p1[i] + (p2[i] - p0[i]) * u
      + (2 * p0[i] - 5 * p1[i] + 4 * p2[i] - p3[i]) * u2
      + (3 * p1[i] - p0[i] - 3 * p2[i] + p3[i]) * u3);
    return [axis(0), axis(1)];
  }

  // The point at a share of the path's length and the heading there, in degrees: equal steps of
  // `along` cover equal distances, so a part moves at an even speed unless its keys ease.
  function pathAt(points, along) {
    const samples = [points[0]];
    for (let span = 0; span < points.length - 1; span += 1) {
      for (let i = 1; i <= SAMPLES_PER_SPAN; i += 1) samples.push(splinePoint(points, span, i / SAMPLES_PER_SPAN));
    }
    const lengths = [0];
    for (let i = 1; i < samples.length; i += 1) {
      lengths.push(lengths[i - 1] + Math.hypot(samples[i][0] - samples[i - 1][0], samples[i][1] - samples[i - 1][1]));
    }
    const target = Math.min(Math.max(along, 0), 1) * lengths[lengths.length - 1];
    let i = 1;
    while (i < samples.length - 1 && lengths[i] < target) i += 1;
    const share = (target - lengths[i - 1]) / (lengths[i] - lengths[i - 1]);
    const [a, b] = [samples[i - 1], samples[i]];
    return {
      x: a[0] + (b[0] - a[0]) * share,
      y: a[1] + (b[1] - a[1]) * share,
      angle: Math.atan2(b[1] - a[1], b[0] - a[0]) * 180 / Math.PI,
    };
  }

  // The pivot sits at the position (x, y) in the parent's space, moved along the part's path if it
  // has one; the art turns and scales about the pivot. A squash of s scales y by s and x by 1/s,
  // so the area stays the same.
  function transformOf(part, values) {
    let x = values.x;
    let y = values.y;
    let angle = values.rotate;
    const size = values.scale;
    if (part.path) {
      const on = pathAt(part.path, values.along);
      x += on.x;
      y += on.y;
      if (part.orient) angle += on.angle;
    }
    return 'translate(' + x + ' ' + y + ') '
      + 'rotate(' + angle + ') '
      + 'scale(' + size * values.scale_x / values.squash + ' ' + size * values.scale_y * values.squash + ') '
      + 'translate(' + -part.pivot[0] + ' ' + -part.pivot[1] + ')';
  }

  // Flat colours keep only alpha, so a pixel counts by coverage whatever the art's colours are.
  const MASK_MATRIX = {
    white: '0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 1 0',
    black: '0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0',
  };

  // Panes of one page share a document, where `url(#id)` finds the first element with that id,
  // so a pane prefixes every id it defines and every reference to one.
  function scopeIds(svg, scope) {
    const ids = new Set(Array.from(svg.querySelectorAll('[id]'), (node) => node.id));
    const swap = (value) => value
      .replace(/url\(#([^)]+)\)/g, (whole, id) => (ids.has(id) ? 'url(#' + scope + id + ')' : whole))
      .replace(/^#(.+)$/, (whole, id) => (ids.has(id) ? '#' + scope + id : whole));
    for (const node of svg.querySelectorAll('*')) {
      for (const attribute of Array.from(node.attributes)) {
        const value = attribute.name === 'id' ? scope + attribute.value : swap(attribute.value);
        if (value !== attribute.value) {
          node.setAttributeNS(attribute.namespaceURI, attribute.name, value);
        }
      }
    }
  }

  // A filter region in percent of the element's box is empty for a lone horizontal line, whose box
  // has no height, so the art would vanish. A region in the part's own units, a few scene sizes
  // wide, has no such case.
  function wideRegion(filter, size) {
    filter.setAttribute('filterUnits', 'userSpaceOnUse');
    for (const [name, value] of [['x', -2 * size[0]], ['y', -2 * size[1]], ['width', 5 * size[0]], ['height', 5 * size[1]]]) {
      filter.setAttribute(name, value);
    }
  }

  function paintMask(doc, defs, scene, own, groups, mask) {
    for (const [name, values] of Object.entries(MASK_MATRIX)) {
      const filter = doc.createElementNS(SVG, 'filter');
      filter.setAttribute('id', 'mask-' + name);
      wideRegion(filter, scene.size);
      const matrix = doc.createElementNS(SVG, 'feColorMatrix');
      matrix.setAttribute('type', 'matrix');
      matrix.setAttribute('values', values);
      filter.appendChild(matrix);
      defs.appendChild(filter);
    }
    const lit = new Set(mask.pivot ? [] : [mask.target]);
    for (let grew = Boolean(mask.subtree); grew;) {
      grew = false;
      for (const part of scene.parts) {
        if (lit.has(part.parent) && !lit.has(part.id)) grew = Boolean(lit.add(part.id));
      }
    }
    for (const part of scene.parts) {
      for (const node of own[part.id]) {
        if (lit.has(part.id)) node.setAttribute('filter', 'url(#mask-white)');
        else if (mask.solo) node.setAttribute('visibility', 'hidden');
        else node.setAttribute('filter', 'url(#mask-black)');
      }
    }
    if (mask.pivot) {
      // A dot on the target's pivot shows where its joint is on screen, a shoulder for an arm.
      const part = scene.parts.find((p) => p.id === mask.target);
      const dot = doc.createElementNS(SVG, 'circle');
      dot.setAttribute('cx', part.pivot[0]);
      dot.setAttribute('cy', part.pivot[1]);
      dot.setAttribute('r', mask.pivot);
      dot.setAttribute('fill', '#fff');
      groups[part.id].appendChild(dot);
    }
  }

  // A layer at depth d pans at 1/d of the camera and grows by d / (d - z) as the camera dollies in;
  // the lens zoom scales every layer about the centre of the frame.
  function layerTransform(camera, depth, size) {
    const distance = depth - camera.z;
    const scale = camera.zoom * depth / distance;
    const cx = size[0] / 2;
    const cy = size[1] / 2;
    return 'translate(' + (cx - camera.zoom * camera.x / distance) + ' '
      + (cy - camera.zoom * camera.y / distance) + ') scale(' + scale + ') '
      + 'translate(' + -cx + ' ' + -cy + ')';
  }

  // Blur grows with the gap between the layer and the plane in focus, as 1/depth, like a lens.
  function blurOf(camera, depth) {
    return camera.aperture * Math.abs(1 / depth - 1 / camera.focus);
  }

  // Below this many pixels a morph's outline is cut into segments; finer reads smoother (flubber).
  // mulberry32: seeded phases, so a shake is the same on every render and at any seek order.
  function seededPhases(seed, count) {
    let state = seed >>> 0;
    const phases = [];
    for (let i = 0; i < count; i += 1) {
      state = (state + 0x6d2b79f5) >>> 0;
      let r = Math.imul(state ^ (state >>> 15), state | 1);
      r ^= r + Math.imul(r ^ (r >>> 7), r | 61);
      phases.push((((r ^ (r >>> 14)) >>> 0) / 4294967296) * 2 * Math.PI);
    }
    return phases;
  }

  // Three sines at unrelated ratios read as a hand-held tremble; their weights sum to 1, so the
  // offset never passes the amplitude.
  const SHAKE_PARTIALS = [[1, 0.6], [1.73, 0.3], [2.91, 0.1]];

  function shakeAt(shake, amplitude, t) {
    if (!shake || !(amplitude > 0)) return [0, 0];
    const phases = seededPhases(shake.seed, 2 * SHAKE_PARTIALS.length);
    const along = (offset) => SHAKE_PARTIALS.reduce(
      (sum, [ratio, weight], i) => sum + weight * Math.sin(2 * Math.PI * shake.speed * ratio * t + phases[offset + i]),
      0,
    );
    return [amplitude * along(0), amplitude * along(SHAKE_PARTIALS.length)];
  }

  // Aerial haze: nothing on the focal plane, the full amount far behind it.
  function hazeOf(haze, camera, depth) {
    if (!haze) return 0;
    return haze.amount * Math.min(1, Math.max(0, 1 - 1 / (depth - camera.z)));
  }

  function hazeMatrix(color, amount) {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16) / 255);
    const keep = 1 - amount;
    return [keep, 0, 0, 0, amount * r, 0, keep, 0, 0, amount * g, 0, 0, keep, 0, amount * b, 0, 0, 0, 1, 0].join(' ');
  }

  function grainSeed(grain, t, fps) {
    return grain.seed * 7919 + Math.floor(t * fps + 1e-6);
  }

  const MORPH_SEGMENT = 4;

  // One interpolator per neighbouring pair of shapes; flubber gives back the shape itself at 0 and 1.
  function morphs(shapes) {
    const pairs = [];
    for (let i = 0; i < shapes.length - 1; i += 1) {
      pairs.push(flubber.interpolate(shapes[i], shapes[i + 1], { maxSegmentLength: MORPH_SEGMENT }));
    }
    return pairs;
  }

  function morphAt(pairs, shape) {
    const s = Math.min(Math.max(shape, 0), pairs.length);
    const i = Math.min(Math.floor(s), pairs.length - 1);
    return pairs[i](s - i);
  }

  // Letters one by one, or words with the space after each, so the line keeps its spacing.
  function splitText(content, by) {
    return by === 'word' ? content.match(/\S+\s*|\s+/g) : Array.from(content);
  }

  // Unit i of n enters over `span` units of the reveal, so neighbours overlap; at 0 none shows and
  // at 1 all have arrived.
  function unitProgress(reveal, index, count, span) {
    const total = count - 1 + span;
    return Math.min(Math.max(reveal * total - index, 0), span) / span;
  }

  // How far below its place a unit sits and how opaque it is, at its own progress u.
  function unitLook(mode, u, size) {
    if (mode === 'type') return { opacity: u > 0 ? 1 : 0, drop: 0 };
    if (mode === 'fade') return { opacity: u, drop: 0 };
    return { opacity: u, drop: (1 - motion.ease('cubic-out')(u)) * size * 0.6 };
  }

  // Which of a boil's noise drawings shows on the frame at t: each holds `frames` frames, in a cycle.
  function boilDrawing(boil, t, fps) {
    return Math.floor(Math.round(t * fps) / boil.frames) % boil.drawings;
  }

  const DRAWABLE = 'path, line, polyline, polygon, circle, ellipse, rect';

  // With pathLength 1 a dash of 1 and a gap of 1, offset by 1 - draw, shows that share of the stroke;
  // a stroke drawn in full keeps no dash, so its caps and joins stay as drawn.
  function drawDash(draw) {
    if (draw >= 1) return null;
    return { array: '1 1', offset: String(1 - Math.max(draw, 0)) };
  }

  function artNode(doc, markup) {
    const parsed = new DOMParser().parseFromString(
      '<g xmlns="' + SVG + '" xmlns:xlink="http://www.w3.org/1999/xlink">' + markup + '</g>',
      'image/svg+xml');
    return doc.importNode(parsed.documentElement, true);
  }

  // Each part is a group: children with z below 0, its own art, then the rest of its children.
  // A mask, {target, solo, subtree, pivot}, paints the target's own drawing white (with subtree,
  // its children's too) and every other part's black, or with solo hides the others, so the
  // target's pixels can be counted; pivot instead draws only a white dot of that radius at its pivot.
  // A scope prefixes the ids of a pane that shares its page with others.
  function mount(svg, scene, doc, mask) {
    const [width, height] = scene.size;
    svg.setAttribute('width', width);
    svg.setAttribute('height', height);
    svg.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
    if (scene.background && !mask) {
      const back = doc.createElementNS(SVG, 'rect');
      back.setAttribute('width', width);
      back.setAttribute('height', height);
      back.setAttribute('fill', scene.background);
      svg.appendChild(back);
    }
    // Everything but the background and the grain, so a shake moves the picture as one.
    const world = doc.createElementNS(SVG, 'g');
    svg.appendChild(world);
    // A mask measures where parts are, so it takes none of the effects.
    const effects = mask ? {} : (scene.effects || {});
    const groups = {};
    const swaps = {};
    const arts = {};
    const shaped = {};
    const typed = {};
    const own = {};
    const loads = [];
    for (const part of scene.parts) {
      const group = doc.createElementNS(SVG, 'g');
      group.setAttribute('data-part', part.id);
      groups[part.id] = group;
    }
    // A part with draw_in hangs in that ancestor's group inside proxies that repeat the transforms
    // of the ancestors between, so it moves with its parent but sorts by z among the ancestor's children.
    const byId = Object.fromEntries(scene.parts.map((p) => [p.id, p]));
    const proxies = {};
    const holders = {};
    for (const part of scene.parts) {
      holders[part.id] = groups[part.id];
      if (!part.draw_in) continue;
      for (let up = part.parent; up !== part.draw_in; up = byId[up].parent) {
        const proxy = doc.createElementNS(SVG, 'g');
        proxy.setAttribute('data-proxy', up);
        proxy.appendChild(holders[part.id]);
        holders[part.id] = proxy;
        (proxies[up] = proxies[up] || []).push(proxy);
      }
    }
    const byZ = (a, b) => a.z - b.z;
    const childrenOf = (id) => scene.parts.filter((p) => (p.draw_in || p.parent) === id).sort(byZ);
    const fill = (group, part) => {
      const children = childrenOf(part.id);
      own[part.id] = [];
      children.filter((c) => c.z < 0).forEach((c) => group.appendChild(holders[c.id]));
      if (part.image) {
        // A painted layer, drawn under the part's own vector art at its own pixel size.
        const node = doc.createElementNS(SVG, 'image');
        node.setAttribute('width', part.image.width);
        node.setAttribute('height', part.image.height);
        node.setAttribute('preserveAspectRatio', 'none');
        loads.push(new Promise((loaded, failed) => {
          node.addEventListener('load', () => loaded(), { once: true });
          node.addEventListener('error', () => failed(new Error(part.image.url + ' did not load')), { once: true });
        }));
        node.setAttribute('href', part.image.url);
        group.appendChild(node);
        own[part.id].push(node);
      }
      if (part.art) {
        arts[part.id] = artNode(doc, part.art);
        group.appendChild(arts[part.id]);
        own[part.id].push(arts[part.id]);
      }
      if (part.text) {
        const spec = part.text;
        const line = doc.createElementNS(SVG, 'text');
        const attributes = {
          'font-family': spec.family, 'font-size': spec.size, 'font-weight': spec.weight,
          fill: spec.fill, 'text-anchor': spec.anchor, style: 'white-space: pre',
        };
        for (const [name, value] of Object.entries(attributes)) line.setAttribute(name, value);
        const units = splitText(spec.content, spec.by).map((unit) => {
          const span = doc.createElementNS(SVG, 'tspan');
          span.appendChild(doc.createTextNode(unit));
          line.appendChild(span);
          return span;
        });
        group.appendChild(line);
        own[part.id].push(line);
        typed[part.id] = units;
      }
      if (part.morph) {
        const node = doc.createElementNS(SVG, 'path');
        node.setAttribute('fill', part.morph.fill || 'none');
        if (part.morph.stroke) {
          node.setAttribute('stroke', part.morph.stroke);
          node.setAttribute('stroke-width', part.morph.stroke_width);
          node.setAttribute('stroke-linejoin', 'round');
        }
        group.appendChild(node);
        own[part.id].push(node);
        shaped[part.id] = { node, pairs: morphs(part.morph.shapes) };
      }
      const shown = {};
      for (const [label, markup] of Object.entries(part.swaps)) {
        const node = artNode(doc, markup);
        node.setAttribute('data-swap', label);
        group.appendChild(node);
        own[part.id].push(node);
        shown[label] = node;
      }
      swaps[part.id] = shown;
      children.filter((c) => c.z >= 0).forEach((c) => group.appendChild(holders[c.id]));
      children.forEach((c) => fill(groups[c.id], c));
    };
    const layers = [];
    const defs = doc.createElementNS(SVG, 'defs');
    svg.appendChild(defs);
    for (const part of childrenOf(null)) {
      if (part.depth === null || part.depth === undefined) {
        world.appendChild(groups[part.id]);
      } else {
        const wrap = doc.createElementNS(SVG, 'g');
        wrap.setAttribute('data-layer', part.id);
        const filter = doc.createElementNS(SVG, 'filter');
        filter.setAttribute('id', 'blur-' + part.id);
        wideRegion(filter, scene.size);
        const blur = doc.createElementNS(SVG, 'feGaussianBlur');
        blur.setAttribute('stdDeviation', 0);
        filter.appendChild(blur);
        let tint = null;
        if (effects.haze) {
          tint = doc.createElementNS(SVG, 'feColorMatrix');
          tint.setAttribute('type', 'matrix');
          // Mixed in sRGB, as the haze colour is written; filters default to linear light.
          tint.setAttribute('color-interpolation-filters', 'sRGB');
          filter.appendChild(tint);
        }
        defs.appendChild(filter);
        wrap.appendChild(groups[part.id]);
        world.appendChild(wrap);
        layers.push({ part, wrap, blur, tint });
      }
      fill(groups[part.id], part);
    }
    // A boil displaces the part's art by fractal noise; changing the noise seed redraws the wobble.
    const boils = [];
    for (const part of scene.parts) {
      if (!part.boil) continue;
      const filter = doc.createElementNS(SVG, 'filter');
      filter.setAttribute('id', 'boil-' + part.id);
      wideRegion(filter, scene.size);
      const noise = doc.createElementNS(SVG, 'feTurbulence');
      noise.setAttribute('type', 'fractalNoise');
      noise.setAttribute('baseFrequency', part.boil.grain);
      noise.setAttribute('numOctaves', '2');
      noise.setAttribute('result', 'noise');
      const shift = doc.createElementNS(SVG, 'feDisplacementMap');
      shift.setAttribute('in', 'SourceGraphic');
      shift.setAttribute('in2', 'noise');
      shift.setAttribute('scale', part.boil.amount * 2);
      shift.setAttribute('xChannelSelector', 'R');
      shift.setAttribute('yChannelSelector', 'G');
      filter.appendChild(noise);
      filter.appendChild(shift);
      defs.appendChild(filter);
      for (const node of [groups[part.id], ...(proxies[part.id] || [])]) {
        node.setAttribute('filter', 'url(#boil-' + part.id + ')');
      }
      boils.push({ part, noise });
    }
    let grainNoise = null;
    if (effects.grain) {
      const filter = doc.createElementNS(SVG, 'filter');
      filter.setAttribute('id', 'grain');
      grainNoise = doc.createElementNS(SVG, 'feTurbulence');
      grainNoise.setAttribute('type', 'fractalNoise');
      grainNoise.setAttribute('baseFrequency', '0.9');
      grainNoise.setAttribute('numOctaves', '2');
      const grey = doc.createElementNS(SVG, 'feColorMatrix');
      grey.setAttribute('type', 'matrix');
      grey.setAttribute('values', '1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 0 0 0 0 ' + effects.grain.amount);
      filter.appendChild(grainNoise);
      filter.appendChild(grey);
      defs.appendChild(filter);
      const sheet = doc.createElementNS(SVG, 'rect');
      sheet.setAttribute('width', width);
      sheet.setAttribute('height', height);
      sheet.setAttribute('filter', 'url(#grain)');
      sheet.setAttribute('style', 'mix-blend-mode: overlay');
      svg.appendChild(sheet);
    }
    // The picture is enlarged just enough that the largest shake never shows its edge.
    const cover = effects.shake ? 1 + (2 * effects.shake.reach) / Math.min(width, height) : 1;
    if (mask) paintMask(doc, defs, scene, own, groups, mask);
    const scope = (mask && mask.scope) || '';
    if (scope) scopeIds(svg, scope);
    // Strokes of a part with a draw track are measured as length 1, so a dash draws them on.
    const strokes = {};
    for (const track of scene.tracks) {
      if (track.prop !== 'draw' || !arts[track.part]) continue;
      strokes[track.part] = Array.from(arts[track.part].querySelectorAll(DRAWABLE));
      for (const node of strokes[track.part]) node.setAttribute('pathLength', '1');
    }
    return {
      // Resolves once every painted layer has loaded, so no frame is taken before its pixels are.
      ready: Promise.all(loads).then(() => undefined),
      draw(t) {
        const pose = poseAt(scene, t);
        for (const { part, noise } of boils) {
          noise.setAttribute('seed', part.boil.seed * 16 + boilDrawing(part.boil, t, scene.fps) + 1);
        }
        if (effects.shake) {
          const [dx, dy] = shakeAt(effects.shake, pose.camera.shake, t);
          world.setAttribute('transform', 'translate(' + (width / 2 + dx) + ' ' + (height / 2 + dy) + ') scale('
            + cover + ') translate(' + -width / 2 + ' ' + -height / 2 + ')');
        }
        if (grainNoise) grainNoise.setAttribute('seed', grainSeed(effects.grain, t, scene.fps));
        for (const layer of layers) {
          layer.wrap.setAttribute('transform', layerTransform(pose.camera, layer.part.depth, scene.size));
          const amount = blurOf(pose.camera, layer.part.depth);
          const haze = hazeOf(effects.haze, pose.camera, layer.part.depth);
          layer.blur.setAttribute('stdDeviation', amount > 0.01 ? amount : 0);
          if (layer.tint) layer.tint.setAttribute('values', hazeMatrix(effects.haze.color, haze));
          if (amount > 0.01 || haze > 0.002) {
            layer.wrap.setAttribute('filter', 'url(#' + scope + 'blur-' + layer.part.id + ')');
          } else {
            layer.wrap.removeAttribute('filter');
          }
        }
        for (const part of scene.parts) {
          const values = pose[part.id];
          const transform = transformOf(part, values);
          for (const group of [groups[part.id], ...(proxies[part.id] || [])]) {
            group.setAttribute('transform', transform);
            group.setAttribute('opacity', values.opacity);
          }
          if (shaped[part.id]) shaped[part.id].node.setAttribute('d', morphAt(shaped[part.id].pairs, values.shape));
          if (typed[part.id]) {
            // dy moves the rest of the line too, so each unit carries only the change from the last.
            let before = 0;
            typed[part.id].forEach((node, i, units) => {
              const u = unitProgress(values.reveal, i, units.length, part.text.span);
              const look = unitLook(part.text.mode, u, part.text.size);
              node.setAttribute('fill-opacity', look.opacity);
              node.setAttribute('dy', look.drop - before);
              before = look.drop;
            });
          }
          for (const node of strokes[part.id] || []) {
            const dash = drawDash(values.draw);
            if (dash) {
              node.setAttribute('stroke-dasharray', dash.array);
              node.setAttribute('stroke-dashoffset', dash.offset);
            } else {
              node.removeAttribute('stroke-dasharray');
              node.removeAttribute('stroke-dashoffset');
            }
          }
          for (const [label, node] of Object.entries(swaps[part.id])) {
            node.setAttribute('display', label === values.swap ? 'inline' : 'none');
          }
        }
      },
    };
  }

  const Stage = {
    steppedTime, valueAt, poseAt, pathAt, transformOf, drawDash, morphs, morphAt, splitText,
    unitProgress, unitLook, boilDrawing, layerTransform, blurOf, shakeAt, hazeOf, hazeMatrix, grainSeed,
    mount,
  };
  if (typeof module === 'object' && module.exports) module.exports = Stage;
  else root.animkitStage = Stage;
})(typeof window !== 'undefined' ? window : globalThis);
