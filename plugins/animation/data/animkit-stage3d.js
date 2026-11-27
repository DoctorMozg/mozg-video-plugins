// The 3D stage of an animkit take: a checked stage file (metres, relations, camera intent) turned
// into a three.js scene, drawn as a pure function of t so a seek to any frame draws the same
// picture. The maths runs under node for tests; mount() gets three.js from the page's module.
(function (root) {
  'use strict';

  const inNode = typeof module === 'object' && module.exports;
  const DEG = Math.PI / 180;
  const FILES_URL = '/scene-files/';
  const SHADOW_MAP = 2048;
  // AI meshes leave metal and roughness at the glTF default of 1 without maps: chrome, not paper.
  const MISSING_ROUGHNESS = 0.85;
  const CARD_ALPHA_TEST = 0.5;
  // A solid this close to a card's plane, in metres, counts as through its drawing (2 cm at 1:5).
  const CARD_MARGIN = 0.004;
  // three-mesh-bvh's NOT_INTERSECTED and INTERSECTED, which shapecast's bounds test answers with.
  const BVH_SKIP = 0;
  const BVH_ENTER = 1;
  // A cut through a card is walked about a texel a step, up to this many steps.
  const MAX_CUT_STEPS = 4096;
  const OUTLINE_COLOUR = '#1f1a1a';
  // A line wider than this share of an object's smallest side swamps it (9 cm cups, 2026-11-22).
  const OUTLINE_SHARE = 0.08;
  // Depth of field treats the view as a 24 mm high frame (full frame) behind a thin lens.
  const SENSOR_M = 0.024;
  const DEFAULT_F_STOP = 4;
  // The widest blur radius, as a share of the frame height; the gather's reach.
  const MAX_COC_SHARE = 0.025;
  // Each look is a tone map, a default sun, a material policy and an effect chain. Nothing in a
  // chain may carry state from frame to frame (no TAA, no accumulation): frames are seeked.
  const LOOKS = {
    miniature: {
      tone: 'NeutralToneMapping', exposure: 0.95, matte: 0.8,
      ao: { radius: 0.35, scale: 1.2, blend: 1.0 }, grain: 0.035, dof: { f_stop: 0.7, tilt: -45 },
      sun: { colour: '#fff1dc', intensity: 2.2, azimuth: 35, elevation: 50 },
    },
    realistic: {
      tone: 'AgXToneMapping', exposure: 1.0, matte: 0,
      ao: { radius: 0.25, scale: 1.0, blend: 0.8 }, grain: 0.015, dof: { f_stop: DEFAULT_F_STOP, tilt: 0 },
      sun: { colour: '#fff4e6', intensity: 3.0, azimuth: 40, elevation: 35 },
    },
    toon: {
      tone: 'NeutralToneMapping', exposure: 1.0, matte: 0,
      ao: null, grain: 0, dof: null, ramp: [90, 170, 255], outline: 0.025,
      sun: { colour: '#ffffff', intensity: 2.5, azimuth: 30, elevation: 55 },
    },
  };
  const GRAIN_SHADER = {
    uniforms: { tDiffuse: { value: null }, amount: { value: 0 }, seed: { value: 1 } },
    vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: [
      'uniform sampler2D tDiffuse; uniform float amount; uniform float seed; varying vec2 vUv;',
      'float hash(vec2 p) { p = fract(p * vec2(443.897, 441.423) + seed * 0.1031); p += dot(p, p.yx + 19.19); return fract((p.x + p.y) * p.x); }',
      'void main() { vec4 c = texture2D(tDiffuse, vUv); c.rgb += (hash(gl_FragCoord.xy) - 0.5) * amount * max(c.rgb, vec3(0.05)); gl_FragColor = c; }',
    ].join('\n'),
  };

  // The output step for a chained look. Three tone-maps premultiplied colour, which brightens
  // any half-covered pixel over the transparent background into a rim; this tone-maps the colour.
  const OUTPUT_SHADER = {
    uniforms: { tDiffuse: { value: null }, toneMappingExposure: { value: 1 } },
    vertexShader: GRAIN_SHADER.vertexShader,
    fragmentShader: [
      '#include <common>',
      '#include <tonemapping_pars_fragment>',
      'uniform sampler2D tDiffuse; varying vec2 vUv;',
      'vec3 tone(vec3 c) { return sRGBTransferOETF(vec4(TONE(c), 1.0)).rgb; }',
      'void main() {',
      '  vec4 c = texture2D(tDiffuse, vUv);',
      '  gl_FragColor = c.a > 0.0 && c.a < 1.0 ? vec4(tone(c.rgb / c.a) * c.a, c.a) : vec4(tone(c.rgb), c.a);',
      '}',
    ].join('\n'),
  };

  // A gather of the circle of confusion from scene depth. The plane of focus may tilt about the
  // camera's x axis, as a tilt lens does. A sample behind the pixel reaches it only as far as the
  // pixel's own blur, so a sharp subject takes no halo; one in front reaches it by its own blur.
  const DOF_SHADER = {
    uniforms: {
      tDiffuse: { value: null }, tDepth: { value: null }, near: { value: 0.05 }, far: { value: 1000 },
      spread: { value: 0 }, focal: { value: 0.05 }, focus: { value: 1 }, tilt: { value: 0 },
      tanHalf: { value: [1, 1] }, maxCoc: { value: 8 }, resolution: { value: [1, 1] },
    },
    vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: [
      'uniform sampler2D tDiffuse; uniform sampler2D tDepth; uniform float near; uniform float far;',
      'uniform float spread; uniform float focal; uniform float focus; uniform float tilt;',
      'uniform vec2 tanHalf; uniform float maxCoc; uniform vec2 resolution; varying vec2 vUv;',
      'float depthAt(vec2 uv) { float d = texture2D(tDepth, uv).x; return near * far / (far - (far - near) * d); }',
      'float planeAt(vec2 uv) { float dy = (uv.y * 2.0 - 1.0) * tanHalf.y; float den = cos(tilt) - dy * sin(tilt);',
      '  return den <= 1e-4 ? 1e6 : focus * cos(tilt) / den; }',
      // The blur radius: half the thin lens's circle of confusion.
      'float cocAt(vec2 uv, float z) { float p = planeAt(uv); return min(maxCoc, 0.5 * spread * abs(z - p) / (z * max(p - focal, 1e-4))); }',
      'void main() {',
      '  vec4 centre = texture2D(tDiffuse, vUv); float z0 = depthAt(vUv); float r0 = cocAt(vUv, z0);',
      // A pixel nearer than the plane of focus belongs to the near layer: what lies behind it is
      // rebuilt from the far taps around it, and its own layer comes in with the foreground below.
      '  bool nearField = z0 < planeAt(vUv) && r0 >= 1.0;',
      '  vec4 back = nearField ? vec4(0.0) : centre; float backWeight = nearField ? 0.0 : 1.0;',
      '  for (int i = 0; i < 48; i++) {',
      '    if (r0 < 0.5) break;',
      '    float r = sqrt((float(i) + 0.5) / 48.0) * r0; float a = float(i) * 2.3999632;',
      '    vec2 uv = vUv + r * vec2(cos(a), sin(a)) / resolution; float z = depthAt(uv); float w;',
      '    if (nearField) { if (z < planeAt(uv)) continue; w = 1.0; }',
      '    else { float rs = cocAt(uv, z); if (z < z0 && rs > r0) continue; w = clamp((z < z0 ? rs : min(rs, r0)) - r + 0.5, 0.0, 1.0); }',
      '    back += texture2D(tDiffuse, uv) * w; backWeight += w;',
      '  }',
      '  if (backWeight == 0.0) { back = centre; backWeight = 1.0; }',
      // A nearer tap blurrier than this pixel spreads its colour over its own blur disk, and the sum
      // of those densities is how much of this pixel the foreground covers; a nearer, sharper tap is
      // the same surface receding and joins the gather above. Each ring counts the blurs that fit it.
      '  vec4 front = vec4(0.0); float frontWeight = 0.0; float cover = 0.0;',
      '  for (int k = 0; k < 4; k++) {',
      '    float reach = maxCoc / exp2(float(3 - k)); float least = max(1.0, k == 0 ? 0.0 : reach * 0.5);',
      '    for (int i = 0; i < 24; i++) {',
      '      float r = sqrt((float(i) + 0.5) / 24.0) * reach; float a = float(i) * 2.3999632 + float(k) * 1.7;',
      '      vec2 uv = vUv + r * vec2(cos(a), sin(a)) / resolution; float z = depthAt(uv);',
      '      float rs = cocAt(uv, z);',
      '      if (nearField ? z >= planeAt(uv) : z >= z0 || rs <= r0) continue;',
      '      if (rs < least || rs > reach) continue;',
      '      float w = clamp(rs - r + 0.5, 0.0, 1.0) / (rs * rs);',
      '      front += texture2D(tDiffuse, uv) * w; frontWeight += w; cover += w * reach * reach / 24.0;',
      '    }',
      '  }',
      '  cover = min(cover, 1.0);',
      '  gl_FragColor = frontWeight > 0.0 ? mix(back / backWeight, front / frontWeight, cover) : back / backWeight;',
      '}',
    ].join('\n'),
  };

  // The lens behind a vertical field of view on a 24 mm frame: its focal length in metres and
  // the blur scale (aperture times focal length) in frame pixels.
  function lens(fovY, fStop, heightPx) {
    const focal = SENSOR_M / 2 / Math.tan((fovY * DEG) / 2);
    return { focal, spread: (focal / fStop) * focal * heightPx / SENSOR_M };
  }

  // The blur diameter in pixels of a point at depth z with the plane of focus at depth p.
  function cocPixels(optics, z, p) {
    return (optics.spread * Math.abs(z - p)) / (z * Math.max(p - optics.focal, 1e-4));
  }

  // Focus at t, or null with no depth of field. `depthOf(spec)` turns an object, a distance or
  // neither (the target) into a depth from the camera; keys pull the distance and the f-stop.
  function focusAt(camera, t, ease, depthOf, lookDof) {
    if (camera.focus === 'off' || (!camera.focus && !lookDof)) return null;
    const base = camera.focus || { on: null, distance: null, f_stop: null, tilt: null };
    const keys = camera.keys.filter((key) => key.focus).map((key) => ({
      t: key.t,
      ease: key.ease,
      distance: key.focus.on !== null || key.focus.distance !== null ? depthOf(key.focus) : null,
      f_stop: key.focus.f_stop,
    }));
    const fStop = base.f_stop !== null ? base.f_stop : lookDof ? lookDof.f_stop : DEFAULT_F_STOP;
    const tilt = base.tilt !== null ? base.tilt : lookDof ? lookDof.tilt : 0;
    return { distance: propertyAt(depthOf(base), keys, 'distance', t, ease), fStop: propertyAt(fStop, keys, 'f_stop', t, ease), tilt };
  }

  // Grain changes every frame and is the same on every render of that frame.
  function frameSeed(t, fps) {
    return Math.round(t * fps) + 1;
  }

  // Azimuth 0 lights from the camera's side (+z), 90 from the right (+x); elevation from the ground.
  function sunDirection(azimuth, elevation) {
    const a = azimuth * DEG;
    const e = elevation * DEG;
    return [Math.sin(a) * Math.cos(e), Math.sin(e), Math.cos(a) * Math.cos(e)];
  }

  // The turn about y that points an object's front (+z) from `from` towards `to`, in degrees.
  function yawTowards(from, to) {
    return Math.atan2(to[0] - from[0], to[2] - from[2]) / DEG;
  }

  // A card's drawing at t: one per frame of the take, or `rate` a second, from `start`; the first
  // drawing shows before it. `once` stops on the last drawing, `hold` keeps the first.
  function cardFrame(t, fps, count, play = null) {
    const from = play ? play.start : 0;
    const mode = play ? play.mode : 'loop';
    if (mode === 'hold' || t < from) return 0;
    const step = play && play.rate !== null ? Math.floor((t - from) * play.rate + 1e-6) : Math.round((t - from) * fps);
    if (mode === 'once') return Math.min(step, count - 1);
    return ((step % count) + count) % count;
  }

  // One camera property at t: the base value at 0, then each key that sets it, eased into.
  function propertyAt(base, keys, name, t, ease) {
    let from = { t: 0, v: base };
    for (const key of keys) {
      if (key[name] === null || key[name] === undefined) continue;
      if (t < key.t) {
        const p = ease(key.ease)((t - from.t) / (key.t - from.t));
        return mix(from.v, key[name], p);
      }
      from = { t: key.t, v: key[name] };
    }
    return from.v;
  }

  function mix(a, b, p) {
    if (typeof a === 'number') return a + (b - a) * p;
    return a.map((value, i) => value + (b[i] - value) * p);
  }

  // Where the camera is and looks at t; `point` turns an object id into the centre of that object.
  function cameraAt(camera, t, ease, point) {
    const resolve = (target) => (typeof target === 'string' ? point(target) : target);
    const keys = camera.keys.map((key) => Object.assign({}, key, { target: key.target === null ? null : resolve(key.target) }));
    return {
      position: propertyAt(camera.position, keys, 'position', t, ease),
      target: propertyAt(resolve(camera.target), keys, 'target', t, ease),
      fov: propertyAt(camera.fov_y, keys, 'fov_y', t, ease),
      roll: camera.roll,
    };
  }

  // An object's local channels at t, in its parent's frame: each keyed channel eased in.
  function poseAt(item, t, ease) {
    const keys = item.keys || [];
    const [x, y, z] = item.place.position;
    const [pitch, yaw, roll] = item.rotate;
    const base = {
      x, y, z, pitch, yaw, roll,
      scale: item.scale === undefined ? 1 : item.scale, opacity: item.opacity === undefined ? 1 : item.opacity,
    };
    const pose = {};
    for (const [name, value] of Object.entries(base)) pose[name] = keys.length ? propertyAt(value, keys, name, t, ease) : value;
    return pose;
  }

  function stillPose(item) {
    return poseAt(item, 0, null);
  }

  // Row-major 3x4 affine matrices: [r00 r01 r02 tx, r10 r11 r12 ty, r20 r21 r22 tz].
  const IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0];

  function multiply(a, b) {
    const out = [];
    for (let r = 0; r < 3; r += 1) {
      for (let c = 0; c < 4; c += 1) {
        let v = c === 3 ? a[r * 4 + 3] : 0;
        for (let k = 0; k < 3; k += 1) v += a[r * 4 + k] * b[k * 4 + c];
        out.push(v);
      }
    }
    return out;
  }

  function pointOf(m, [x, y, z]) {
    return [0, 1, 2].map((r) => m[r * 4] * x + m[r * 4 + 1] * y + m[r * 4 + 2] * z + m[r * 4 + 3]);
  }

  // The turn about y of a matrix, in degrees: where its +z axis points on the ground.
  function yawOf(m) {
    return Math.atan2(m[2], m[10]) / DEG;
  }

  // T(at) · Ry(yaw) · Rx(pitch) · Rz(roll) · S(scale) · T(-pivot): the node rule of animkit.nodes.
  function nodeMatrix(at, pose, pivot) {
    const [cy, sy] = [Math.cos(pose.yaw * DEG), Math.sin(pose.yaw * DEG)];
    const [cx, sx] = [Math.cos(pose.pitch * DEG), Math.sin(pose.pitch * DEG)];
    const [cz, sz] = [Math.cos(pose.roll * DEG), Math.sin(pose.roll * DEG)];
    const turn = [[cy, 0, sy, 0, 0, 1, 0, 0, -sy, 0, cy, 0], [1, 0, 0, 0, 0, cx, -sx, 0, 0, sx, cx, 0],
      [cz, -sz, 0, 0, sz, cz, 0, 0, 0, 0, 1, 0]].reduce(multiply);
    const s = pose.scale;
    const m = turn.map((v, i) => (i % 4 === 3 ? 0 : v * s));
    const shift = pointOf(m, pivot);
    return [0, 1, 2].flatMap((r) => [m[r * 4], m[r * 4 + 1], m[r * 4 + 2], at[r] - shift[r]]);
  }

  // Objects with every parent before its children, in file order otherwise.
  function nodeOrder(objects) {
    const byId = new Map(objects.map((item) => [item.id, item]));
    const done = new Set();
    const order = [];
    const visit = (item) => {
      if (done.has(item.id)) return;
      if (item.place.parent) visit(byId.get(item.place.parent));
      done.add(item.id);
      order.push(item);
    };
    objects.forEach(visit);
    return order;
  }

  // Where an object's pivot sits in its parent's frame: at its position, or for on and against
  // moved by it from where the bases touch, the pivot's own offset included so the base does.
  function anchorOf(item, under, own, pose, yaw) {
    const p = item.place;
    let [x, y, z] = [0, 0, 0];
    if (p.rests === 'on') y = under.h;
    if (p.rests === 'against') {
      const reachX = under.hx + own.hx * pose.scale;
      const reachZ = under.hz + own.hz * pose.scale;
      if (p.side === 'left') x = -reachX;
      if (p.side === 'right') x = reachX;
      if (p.side === 'back') z = -reachZ;
      if (p.side === 'front') z = reachZ;
    }
    if (p.rests) {
      const [px, py, pz] = own.pivot.map((v) => v * pose.scale);
      const [c, s] = [Math.cos(yaw * DEG), Math.sin(yaw * DEG)];
      [x, y, z] = [x + c * px + s * pz, y + py, z - s * px + c * pz];
    }
    return [x + pose.x, y + pose.y, z + pose.z];
  }

  function layoutPass(order, measure, poseOf, aims) {
    const placed = new Map();
    for (const item of order) {
      const pose = poseOf(item);
      const parent = item.place.parent ? placed.get(item.place.parent) : null;
      // An aimed object is measured unturned, and turns to its aim in the world, whatever its parent does.
      const aimed = Boolean(item.faces);
      const own = measure(item.id, aimed ? 0 : pose.yaw);
      const yaw = aimed ? (aims.get(item.id) || 0) - (parent ? yawOf(parent.world) : 0) : pose.yaw;
      const under = parent ? measure(item.place.parent, 0) : null;
      const local = nodeMatrix(anchorOf(item, under, own, pose, yaw), Object.assign({}, pose, { yaw }), own.pivot);
      const world = parent ? multiply(parent.world, local) : local;
      placed.set(item.id, { world, scale: pose.scale * (parent ? parent.scale : 1), opacity: pose.opacity });
    }
    return placed;
  }

  // Each object's world matrix for the pose `poseOf(item)` gives (the still place by default): its
  // box frame, base centre at the origin. `measure(id, yaw)` gives the box of an object turned by
  // yaw, {hx, hz, h} (half width, half depth, height), and its pivot as a point of that box.
  function solveLayout(objects, measure, cameraPosition, poseOf = stillPose) {
    const order = nodeOrder(objects);
    const first = layoutPass(order, measure, poseOf, new Map());
    if (!objects.some((item) => item.faces)) return first;
    const aims = new Map();
    for (const item of objects) {
      if (!item.faces) continue;
      const from = pointOf(first.get(item.id).world, [0, 0, 0]);
      const other = item.faces === 'camera' ? null : pointOf(first.get(item.faces).world, [0, 0, 0]);
      aims.set(item.id, yawTowards([from[0], 0, from[2]], other ? [other[0], 0, other[2]] : cameraPosition));
    }
    return layoutPass(order, measure, poseOf, aims);
  }

  function mount(three, canvas, stage, motion) {
    const { THREE, GLTFLoader, HDRLoader, RoomEnvironment, MeshBVH } = three;
    const [width, height] = stage.size;
    const look = LOOKS[stage.look];
    const focused = stage.camera.focus !== 'off' && Boolean(stage.camera.focus || look.dof);
    const chained = Boolean(look.ao || look.grain || focused);
    const renderer = new THREE.WebGLRenderer({
      canvas, antialias: true, alpha: true, preserveDrawingBuffer: true,
      outputBufferType: chained ? THREE.HalfFloatType : THREE.UnsignedByteType,
    });
    renderer.setPixelRatio(1);
    renderer.setSize(width, height, false);
    // A chained look tone-maps in its last pass, so three's own output step only copies.
    renderer.outputColorSpace = chained ? THREE.LinearSRGBColorSpace : THREE.SRGBColorSpace;
    renderer.toneMapping = chained ? THREE.NoToneMapping : THREE[look.tone];
    renderer.toneMappingExposure = look.exposure;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.setClearColor(0x000000, 0);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(stage.camera.fov_y, width / height, 0.05, 1000);
    const holders = new Map();
    const pivots = new Map();
    const cards = [];
    const centres = new Map();
    const chain = { grain: null, dof: null };
    const ramp = look.ramp ? rampTexture(look.ramp) : null;

    function rampTexture(steps) {
      const texture = new THREE.DataTexture(new Uint8Array(steps), steps.length, 1, THREE.RedFormat);
      texture.minFilter = texture.magFilter = THREE.NearestFilter;
      texture.needsUpdate = true;
      return texture;
    }

    // The look's material policy: paper is matte; toon swaps in a stepped ramp of the same colour.
    function styled(material) {
      if (!material.isMeshStandardMaterial) return material;
      if (ramp) {
        const toon = new THREE.MeshToonMaterial({
          color: material.color, map: material.map, gradientMap: ramp, alphaTest: material.alphaTest,
          side: material.side, transparent: material.transparent, opacity: material.opacity,
        });
        toon.shadowSide = material.shadowSide;
        toon.allowOverride = material.allowOverride;
        return toon;
      }
      if (look.matte) {
        material.metalness = 0;
        material.roughness = Math.max(material.roughness, look.matte);
      }
      return material;
    }

    async function environment() {
      const pmrem = new THREE.PMREMGenerator(renderer);
      const env = stage.environment;
      let texture;
      if (env.kind === 'room') {
        texture = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
      } else {
        const hdr = await new HDRLoader().loadAsync(FILES_URL + env.file);
        hdr.mapping = THREE.EquirectangularReflectionMapping;
        texture = pmrem.fromEquirectangular(hdr).texture;
        hdr.dispose();
      }
      pmrem.dispose();
      scene.environment = texture;
      scene.environmentIntensity = env.intensity;
      scene.environmentRotation.y = env.rotation * DEG;
      scene.backgroundRotation.y = env.rotation * DEG;
      // A colour background sits behind the canvas, out of the tone map, so it lands exact.
      if (stage.background === 'environment') scene.background = texture;
      else if (stage.background) canvas.style.backgroundColor = stage.background;
    }

    function ground() {
      const [w, d] = stage.ground.size;
      const material = stage.ground.colour
        ? styled(new THREE.MeshStandardMaterial({ color: stage.ground.colour, roughness: 0.95 }))
        : new THREE.ShadowMaterial({ opacity: 0.35 });
      const plane = new THREE.Mesh(new THREE.PlaneGeometry(w, d), material);
      plane.rotation.x = -Math.PI / 2;
      plane.receiveShadow = true;
      plane.name = 'ground';
      scene.add(plane);
    }

    function tame(material) {
      if (!material.isMeshStandardMaterial) return material;
      if (!material.metalnessMap && material.metalness === 1) material.metalness = 0;
      if (!material.roughnessMap && material.roughness === 1) material.roughness = MISSING_ROUGHNESS;
      // AI meshes are thin shells; both faces must cast, or light leaks through them.
      material.shadowSide = THREE.DoubleSide;
      return material;
    }

    async function meshObject(item) {
      const gltf = await new GLTFLoader().loadAsync(FILES_URL + item.file);
      const inner = gltf.scene;
      inner.traverse((node) => {
        if (!node.isMesh) return;
        // glTF draws a mesh without normals flat; GTAO's normal pass needs real ones, flat too.
        if (!node.geometry.attributes.normal) {
          node.geometry = node.geometry.index ? node.geometry.toNonIndexed() : node.geometry;
          node.geometry.computeVertexNormals();
        }
        node.castShadow = true;
        node.receiveShadow = true;
        const materials = (Array.isArray(node.material) ? node.material : [node.material]).map((m) => styled(tame(m)));
        node.material = Array.isArray(node.material) ? materials : materials[0];
      });
      const box = new THREE.Box3().setFromObject(inner);
      const size = box.getSize(new THREE.Vector3());
      const centre = box.getCenter(new THREE.Vector3());
      const scale = item.height / size.y;
      inner.scale.setScalar(scale);
      inner.position.set(-centre.x * scale, -box.min.y * scale, -centre.z * scale);
      const holder = new THREE.Group();
      holder.add(inner);
      return holder;
    }

    async function cardObject(item) {
      const loader = new THREE.TextureLoader();
      const textures = await Promise.all(item.frames.map((name) => loader.loadAsync(FILES_URL + name)));
      for (const texture of textures) texture.colorSpace = THREE.SRGBColorSpace;
      const image = textures[0].image;
      const geometry = new THREE.PlaneGeometry(item.height * (image.width / image.height), item.height);
      geometry.translate(0, item.height / 2, 0);
      const plain = new THREE.MeshStandardMaterial({
        map: textures[0], alphaTest: CARD_ALPHA_TEST, side: THREE.DoubleSide, roughness: 1, metalness: 0,
      });
      const material = styled(plain);
      const plane = new THREE.Mesh(geometry, material);
      // GTAO's normal pass draws with one override material that ignores alpha, and three's normal
      // material has no map to test, so a card draws there with its own silhouette shader.
      const normals = new THREE.ShaderMaterial({
        uniforms: { map: { value: textures[0] }, cut: { value: CARD_ALPHA_TEST } },
        vertexShader: 'varying vec2 vUv; varying vec3 vNormal; void main() { vUv = uv; vNormal = normalMatrix * normal;'
          + ' gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
        fragmentShader: 'uniform sampler2D map; uniform float cut; varying vec2 vUv; varying vec3 vNormal;'
          + ' void main() { if (texture2D(map, vUv).a < cut) discard;'
          + ' vec3 n = normalize(vNormal) * (gl_FrontFacing ? 1.0 : -1.0); gl_FragColor = vec4(n * 0.5 + 0.5, 1.0); }',
        side: THREE.DoubleSide,
      });
      normals.allowOverride = false;
      plane.castShadow = true;
      const holder = new THREE.Group();
      holder.add(plane);
      cards.push({ item, material, normals, plane, textures });
      return holder;
    }

    function primitiveObject(item) {
      const [w, h, d] = item.size;
      const unit = {
        box: () => new THREE.BoxGeometry(1, 1, 1),
        cylinder: () => new THREE.CylinderGeometry(0.5, 0.5, 1, 48),
        sphere: () => new THREE.SphereGeometry(0.5, 48, 24),
      }[item.kind]();
      unit.translate(0, 0.5, 0);
      unit.scale(w, h, d);
      const mesh = new THREE.Mesh(unit, styled(new THREE.MeshStandardMaterial({ color: item.colour, roughness: 0.8 })));
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      const holder = new THREE.Group();
      holder.add(mesh);
      return holder;
    }

    // The plane of focus at t, as a depth along the camera's axis.
    function aim(t, view) {
      camera.updateMatrixWorld(true);
      const axis = camera.getWorldDirection(new THREE.Vector3());
      const eye = camera.position.clone();
      const depth = (point) => Math.max(new THREE.Vector3(...point).sub(eye).dot(axis), camera.near);
      const depthOf = (spec) => (spec.on !== null ? depth(centres.get(spec.on)) : spec.distance !== null ? spec.distance : depth(view.target));
      const focus = focusAt(stage.camera, t, motion.ease, depthOf, look.dof);
      const optics = lens(view.fov, focus.fStop, height);
      const u = chain.dof.uniforms;
      u.near.value = camera.near;
      u.far.value = camera.far;
      u.spread.value = optics.spread;
      u.focal.value = optics.focal;
      u.focus.value = focus.distance;
      u.tilt.value = focus.tilt * DEG;
      const tanY = Math.tan((view.fov * DEG) / 2);
      u.tanHalf.value = [tanY * camera.aspect, tanY];
    }

    // Kept per object and turn, since a moving stage solves its layout every frame.
    const measured = new Map();
    function measure(id, yaw) {
      const key = id + ' ' + yaw;
      if (!measured.has(key)) {
        const holder = holders.get(id);
        holder.position.set(0, 0, 0);
        holder.rotation.set(0, yaw * DEG, 0);
        holder.scale.setScalar(1);
        holder.updateMatrixWorld(true);
        const box = new THREE.Box3().setFromObject(holder);
        measured.set(key, {
          hx: (box.max.x - box.min.x) / 2, hz: (box.max.z - box.min.z) / 2, h: box.max.y - box.min.y, pivot: pivots.get(id),
        });
      }
      return measured.get(key);
    }

    const moving = stage.objects.some((item) => item.keys.length > 0);

    function fade(holder, opacity) {
      holder.visible = opacity > 0;
      holder.traverse((node) => {
        if (!node.isMesh || node.userData.opacity === opacity) return;
        const material = node.material;
        if (node.userData.opacity === undefined) node.userData.authored = { opacity: material.opacity, transparent: material.transparent };
        const authored = node.userData.authored;
        const transparent = authored.transparent || opacity < 1;
        if (material.transparent !== transparent) material.needsUpdate = true;
        material.transparent = transparent;
        material.opacity = authored.opacity * opacity;
        node.userData.opacity = opacity;
      });
    }

    // Every object where its keys put it at t; a child moves, turns and scales with its parent.
    const matrix = new THREE.Matrix4();
    function place(t) {
      const placed = solveLayout(stage.objects, measure, stage.camera.position, (item) => poseAt(item, t, motion.ease));
      for (const item of stage.objects) {
        const where = placed.get(item.id);
        const holder = holders.get(item.id);
        const m = where.world;
        matrix.set(m[0], m[1], m[2], m[3], m[4], m[5], m[6], m[7], m[8], m[9], m[10], m[11], 0, 0, 0, 1);
        matrix.decompose(holder.position, holder.quaternion, holder.scale);
        fade(holder, where.opacity);
        holder.updateMatrixWorld(true);
        centres.set(item.id, boxOf(holder).getCenter(new THREE.Vector3()).toArray());
      }
    }

    function lights(bounds) {
      const sphere = bounds.getBoundingSphere(new THREE.Sphere());
      const radius = Math.max(sphere.radius, 0.5);
      const rig = stage.lights.length ? stage.lights : [Object.assign({ id: 'key', kind: 'sun', shadow: true }, look.sun)];
      for (const spec of rig) {
        let light;
        if (spec.kind === 'sun') {
          light = new THREE.DirectionalLight(spec.colour, spec.intensity);
          const [x, y, z] = sunDirection(spec.azimuth, spec.elevation);
          light.position.copy(sphere.center).add(new THREE.Vector3(x, y, z).multiplyScalar(radius * 3));
          light.target.position.copy(sphere.center);
          scene.add(light.target);
          // A shadow camera fitted to the objects keeps the map's texels on what casts.
          const shadowCamera = light.shadow.camera;
          shadowCamera.left = shadowCamera.bottom = -radius * 1.1;
          shadowCamera.right = shadowCamera.top = radius * 1.1;
          shadowCamera.near = 0.05;
          shadowCamera.far = radius * 6;
        } else if (spec.kind === 'point') {
          light = new THREE.PointLight(spec.colour, spec.intensity, 0, 2);
          light.position.set(...spec.at);
        } else {
          light = new THREE.SpotLight(spec.colour, spec.intensity, 0, spec.angle * DEG, 0.4, 2);
          light.position.set(...spec.at);
          const aim = spec.target === null ? sphere.center.toArray() : typeof spec.target === 'string' ? centres.get(spec.target) : spec.target;
          light.target.position.set(...aim);
          scene.add(light.target);
        }
        light.name = spec.id;
        light.castShadow = spec.shadow;
        if (spec.shadow) {
          light.shadow.mapSize.set(SHADOW_MAP, SHADOW_MAP);
          light.shadow.bias = -0.0003;
          light.shadow.normalBias = 0.02;
          light.shadow.intensity = 0.85;
        }
        scene.add(light);
      }
    }

    async function build() {
      await environment();
      ground();
      const made = await Promise.all(stage.objects.map((item) => {
        if (item.kind === 'mesh') return meshObject(item);
        if (item.kind === 'card') return cardObject(item);
        return primitiveObject(item);
      }));
      stage.objects.forEach((item, i) => {
        // The holder carries the object's world matrix from the layout; YXZ keeps rotation.y its yaw.
        const content = made[i];
        const box = new THREE.Box3().setFromObject(content);
        pivots.set(item.id, item.pivot.map((share, axis) => {
          const [low, high] = [box.min.getComponent(axis), box.max.getComponent(axis)];
          return low + share * (high - low);
        }));
        const holder = new THREE.Group();
        holder.rotation.order = 'YXZ';
        holder.add(content);
        holder.name = item.id;
        holders.set(item.id, holder);
      });
      stage.objects.forEach((item) => scene.add(holders.get(item.id)));
      // The sun's shadow box covers every place a key puts an object, not only the start.
      const times = [0, stage.duration_s, ...stage.objects.flatMap((item) => item.keys.map((key) => key.t))];
      const bounds = new THREE.Box3();
      for (const time of times) {
        place(time);
        for (const item of stage.objects) bounds.union(boxOf(holders.get(item.id)));
      }
      place(0);
      lights(bounds);
      if (look.outline) {
        for (const item of stage.objects) {
          if (item.kind === 'card') continue;
          const holder = holders.get(item.id);
          // At scale 1, since the hull scales with the holder and an entrance may start tiny.
          const size = unturnedBox(holder).getSize(new THREE.Vector3()).divideScalar(holder.scale.x);
          const width = Math.min(look.outline, OUTLINE_SHARE * Math.min(size.x, size.y, size.z));
          const solid = [];
          holder.traverse((node) => { if (node.isMesh) solid.push(node); });
          solid.forEach((mesh) => outline(mesh, width));
        }
      }
      effects();
      await renderer.compileAsync(scene, camera);
      scene.traverse((node) => {
        const material = node.material;
        if (material && material.map) renderer.initTexture(material.map);
      });
      for (const card of cards) card.textures.forEach((texture) => renderer.initTexture(texture));
      draw(0);
    }

    // A toon outline: the mesh's back faces pushed out along merged normals, so hard edges do not
    // crack, drawn in the same pass as everything else (an outline pass kept shadow state).
    function outline(mesh, width) {
      let shell = mesh.geometry.clone();
      for (const name of Object.keys(shell.attributes)) if (name !== 'position') shell.deleteAttribute(name);
      shell = three.mergeVertices(shell);
      shell.computeVertexNormals();
      const scale = mesh.getWorldScale(new THREE.Vector3()).x;
      const material = new THREE.MeshBasicMaterial({ color: OUTLINE_COLOUR, side: THREE.BackSide });
      material.onBeforeCompile = (shader) => {
        shader.vertexShader = shader.vertexShader.replace(
          '#include <begin_vertex>',
          '#include <begin_vertex>\ntransformed += normalize(normal) * ' + (width / scale).toFixed(6) + ';',
        );
      };
      const hull = new THREE.Mesh(shell, material);
      hull.name = 'outline';
      hull.userData.width = width;
      mesh.add(hull);
    }

    function effects() {
      const { GTAOPass, ShaderPass } = three;
      if (!chained) return;
      const passes = [];
      if (look.ao) {
        // _renderOverride is GTAOPass's normal pass in the pinned r187.
        class CardSafeGTAO extends GTAOPass {
          _renderOverride(...args) {
            for (const card of cards) card.plane.material = card.normals;
            super._renderOverride(...args);
            for (const card of cards) card.plane.material = card.material;
          }
        }
        const ao = new CardSafeGTAO(scene, camera, width, height);
        ao.updateGtaoMaterial({ radius: look.ao.radius, scale: look.ao.scale, distanceExponent: 1, thickness: 1 });
        ao.blendIntensity = look.ao.blend;
        passes.push(ao);
      }
      if (focused) {
        chain.dof = new ShaderPass(DOF_SHADER);
        chain.dof.needsDepthTexture = true;
        chain.dof.setDepthTexture = (texture) => { chain.dof.uniforms.tDepth.value = texture; };
        chain.dof.uniforms.resolution.value = [width, height];
        chain.dof.uniforms.maxCoc.value = MAX_COC_SHARE * height;
        passes.push(chain.dof);
      }
      if (look.grain) {
        chain.grain = new ShaderPass(GRAIN_SHADER);
        chain.grain.uniforms.amount.value = look.grain;
        passes.push(chain.grain);
      }
      const output = new ShaderPass(OUTPUT_SHADER);
      output.material.defines.TONE = look.tone;
      output.uniforms.toneMappingExposure.value = look.exposure;
      passes.push(output);
      renderer.setEffects(passes);
    }

    let drawn = 0;
    function draw(t) {
      drawn = t;
      if (moving) place(t);
      const view = cameraAt(stage.camera, t, motion.ease, (id) => centres.get(id));
      camera.position.set(...view.position);
      camera.fov = view.fov;
      camera.updateProjectionMatrix();
      camera.up.set(0, 1, 0);
      camera.lookAt(...view.target);
      camera.rotateZ(view.roll * DEG);
      for (const card of cards) {
        const drawing = card.textures[cardFrame(t, stage.fps, card.textures.length, card.item.play)];
        card.material.map = drawing;
        card.normals.uniforms.map.value = drawing;
        if (card.item.faces === 'camera') {
          const holder = holders.get(card.item.id);
          holder.rotation.y = yawTowards(holder.position.toArray(), view.position) * DEG;
        }
      }
      if (chain.dof) aim(t, view);
      if (chain.grain) chain.grain.uniforms.seed.value = frameSeed(t, stage.fps);
      renderer.render(scene, camera);
    }

    function boxOf(holder) {
      // From each mesh's own bounds, so an outline hull (a child mesh) does not grow the box.
      const box = new THREE.Box3();
      holder.updateMatrixWorld(true);
      holder.traverse((node) => {
        if (!node.isMesh || node.name === 'outline') return;
        if (!node.geometry.boundingBox) node.geometry.computeBoundingBox();
        box.union(node.geometry.boundingBox.clone().applyMatrix4(node.matrixWorld));
      });
      return box;
    }

    // The box before the holder's yaw, so a turned object is measured where it stands.
    function unturnedBox(holder) {
      const yaw = holder.rotation.y;
      holder.rotation.y = 0;
      const box = boxOf(holder);
      holder.rotation.y = yaw;
      holder.updateMatrixWorld(true);
      return box;
    }

    function idMaterial(code, map) {
      return new THREE.ShaderMaterial({
        uniforms: { code: { value: code / 255 }, map: { value: map }, cut: { value: map ? CARD_ALPHA_TEST : -1 } },
        vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
        fragmentShader: 'uniform float code; uniform sampler2D map; uniform float cut; varying vec2 vUv;'
          + ' void main() { if (cut >= 0.0 && texture2D(map, vUv).a < cut) discard; gl_FragColor = vec4(code, 0.0, 0.0, 1.0); }',
        side: THREE.DoubleSide,
      });
    }

    // What the probe reads at frame t: each object's box, whether the view holds it and how many
    // pixels show. The ID pass draws into a target, where neither the tone map nor effects apply.
    function inspect(t = drawn) {
      draw(t);
      const swapped = [];
      const hidden = [];
      stage.objects.forEach((item, i) => {
        holders.get(item.id).traverse((node) => {
          if (!node.isMesh) return;
          if (node.name === 'outline') {
            hidden.push(node);
            return;
          }
          swapped.push([node, node.material]);
          node.material = idMaterial(i + 1, item.kind === 'card' ? node.material.map : null);
        });
      });
      scene.traverse((node) => { if (node.name === 'ground') hidden.push(node); });
      hidden.forEach((node) => { node.visible = false; });
      const background = scene.background;
      scene.background = null;
      const target = new THREE.WebGLRenderTarget(width, height);
      renderer.setRenderTarget(target);
      renderer.setClearColor(0x000000, 0);
      renderer.clear();
      renderer.render(scene, camera);
      const pixels = new Uint8Array(width * height * 4);
      renderer.readRenderTargetPixels(target, 0, 0, width, height, pixels);
      renderer.setRenderTarget(null);
      target.dispose();
      scene.background = background;
      hidden.forEach((node) => { node.visible = true; });
      for (const [node, material] of swapped) {
        node.material.dispose();
        node.material = material;
      }
      const counts = new Array(stage.objects.length + 1).fill(0);
      for (let at = 0; at < pixels.length; at += 4) if (pixels[at + 3] > 0) counts[pixels[at]] += 1;

      camera.updateMatrixWorld(true);
      const frustum = new THREE.Frustum().setFromProjectionMatrix(
        new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse),
      );
      const objects = stage.objects.map((item, i) => {
        const holder = holders.get(item.id);
        const box = boxOf(holder);
        const unturned = unturnedBox(holder);
        return {
          id: item.id,
          box: [...unturned.min.toArray(), ...unturned.max.toArray()],
          yaw: holder.rotation.y / DEG,
          pivot: [holder.position.x, holder.position.z],
          in_view: frustum.intersectsBox(box),
          pixels: counts[i + 1],
          world: [...box.min.toArray(), ...box.max.toArray()],
        };
      });
      const ray = new THREE.Raycaster();
      ray.setFromCamera(new THREE.Vector2(0, 0), camera);
      const solid = stage.objects.map((item) => holders.get(item.id));
      const hit = ray.intersectObjects(solid, true).find((each) => each.object.name !== 'outline');
      let centre = null;
      if (hit) {
        let node = hit.object;
        while (node.parent && !holders.has(node.name)) node = node.parent;
        centre = { id: node.name, distance: hit.distance };
      }
      const crossing = crossings(stage.objects);
      const card_crossing = cardCrossings(stage.objects);
      const eye = camera.position.clone();
      const camera_in = stage.objects
        .filter((item) => item.kind !== 'card' && boxOf(holders.get(item.id)).expandByScalar(camera.near).containsPoint(eye))
        .map((item) => Object.assign({ id: item.id }, cameraIn(holders.get(item.id), eye)));
      draw(t);
      return {
        t, near: camera.near, camera: camera.position.toArray(), centre, objects, frame_px: width * height, crossing, card_crossing, camera_in,
      };
    }

    // The camera against a solid whose box holds it: shut in when a ray along each of the six axes
    // first meets a face from behind, so an open-topped box lets the upward ray out.
    const AXES = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]];
    function cameraIn(holder, eye) {
      const meshes = surfaces(holder).map((mesh) => ({
        mesh, inverse: mesh.matrixWorld.clone().invert(), normals: new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld),
      }));
      let clearance = Infinity;
      for (const { mesh, inverse } of meshes) {
        const found = mesh.geometry.boundsTree.closestPointToPoint(eye.clone().applyMatrix4(inverse));
        if (found) clearance = Math.min(clearance, found.point.applyMatrix4(mesh.matrixWorld).distanceTo(eye));
      }
      const inside = AXES.every((axis) => {
        const direction = new THREE.Vector3(...axis);
        let first = null;
        for (const { mesh, inverse, normals } of meshes) {
          const hit = mesh.geometry.boundsTree.raycastFirst(new THREE.Ray(eye.clone(), direction.clone()).applyMatrix4(inverse), THREE.DoubleSide);
          if (!hit) continue;
          const distance = hit.point.applyMatrix4(mesh.matrixWorld).distanceTo(eye);
          if (first === null || distance < first.distance) {
            first = { distance, back: hit.face.normal.clone().applyMatrix3(normals).dot(direction) > 0 };
          }
        }
        return first !== null && first.back;
      });
      return { inside, clearance: Number.isFinite(clearance) ? clearance : null };
    }

    // The solid meshes of an object, each with a triangle tree built the first time it is asked.
    function surfaces(holder) {
      const found = [];
      holder.updateMatrixWorld(true);
      holder.traverse((node) => {
        if (!node.isMesh || node.name === 'outline') return;
        if (!node.geometry.boundsTree) node.geometry.boundsTree = new MeshBVH(node.geometry);
        found.push(node);
      });
      return found;
    }

    function meshesCross(a, b) {
      const relative = new THREE.Matrix4();
      for (const mine of surfaces(a)) {
        for (const theirs of surfaces(b)) {
          relative.copy(mine.matrixWorld).invert().multiply(theirs.matrixWorld);
          if (mine.geometry.boundsTree.intersectsGeometry(theirs.geometry, relative)) return true;
        }
      }
      return false;
    }

    // Pairs of solids whose world boxes meet and whose triangles cross; cards keep the box test.
    function crossings(objects) {
      const solids = objects.filter((item) => item.kind !== 'card').map((item) => [item.id, holders.get(item.id), boxOf(holders.get(item.id))]);
      const found = [];
      solids.forEach(([id, holder, box], i) => {
        for (const [other, theirs, otherBox] of solids.slice(i + 1)) {
          if (box.intersectsBox(otherBox) && meshesCross(holder, theirs)) found.push([id, other]);
        }
      });
      return found;
    }

    // The alpha of a card's drawing, read once per texture.
    const alphas = new Map();
    function alphaOf(texture) {
      if (!alphas.has(texture)) {
        const { image } = texture;
        const canvas2d = document.createElement('canvas');
        [canvas2d.width, canvas2d.height] = [image.width, image.height];
        const context = canvas2d.getContext('2d', { willReadFrequently: true });
        context.drawImage(image, 0, 0);
        alphas.set(texture, { data: context.getImageData(0, 0, image.width, image.height).data, width: image.width, height: image.height });
      }
      return alphas.get(texture);
    }

    // A card's plane as drawn now: its feet centre, unit axes across, up and out, size and drawing.
    function cardPlane(card) {
      card.plane.updateMatrixWorld(true);
      const m = card.plane.matrixWorld;
      const across = new THREE.Vector3().setFromMatrixColumn(m, 0);
      const up = new THREE.Vector3().setFromMatrixColumn(m, 1);
      const scale = across.length();
      across.normalize();
      up.normalize();
      const { width, height } = card.plane.geometry.parameters;
      return {
        origin: new THREE.Vector3().setFromMatrixPosition(m), across, up,
        normal: new THREE.Vector3().crossVectors(across, up).normalize(),
        width: width * scale, height: height * scale, drawing: alphaOf(card.material.map),
      };
    }

    // The card pixel at a point of its plane if the drawing is opaque there; the feet rest on
    // their support, so a point within the margin of the card's bottom edge is no crossing.
    function opaqueAt(card, point) {
      const rel = point.clone().sub(card.origin);
      const [x, y] = [rel.dot(card.across), rel.dot(card.up)];
      if (y < CARD_MARGIN || y >= card.height || Math.abs(x) >= card.width / 2) return null;
      const { data, width, height } = card.drawing;
      const col = Math.min(width - 1, Math.floor((x / card.width + 0.5) * width));
      const row = Math.min(height - 1, Math.floor((1 - y / card.height) * height));
      return data[(row * width + col) * 4 + 3] >= CARD_ALPHA_TEST * 255 ? [col, row] : null;
    }

    // Where a world triangle meets the card's drawing: a corner within the margin of its plane, or
    // the cut through the plane walked about a texel a step.
    function triangleHit(card, corners) {
      const d = corners.map((p) => p.clone().sub(card.origin).dot(card.normal));
      if (Math.min(...d) > CARD_MARGIN || Math.max(...d) < -CARD_MARGIN) return null;
      const points = corners.filter((p, i) => Math.abs(d[i]) <= CARD_MARGIN);
      const cut = corners.filter((p, i) => d[i] === 0);
      for (const [i, j] of [[0, 1], [1, 2], [2, 0]]) {
        if (d[i] * d[j] < 0) cut.push(corners[i].clone().lerp(corners[j], d[i] / (d[i] - d[j])));
      }
      if (cut.length >= 2) {
        const texel = Math.min(card.width / card.drawing.width, card.height / card.drawing.height);
        const steps = Math.max(1, Math.min(MAX_CUT_STEPS, Math.ceil(cut[0].distanceTo(cut[1]) / texel)));
        for (let k = 0; k <= steps; k += 1) points.push(cut[0].clone().lerp(cut[1], k / steps));
      }
      for (const point of points) {
        const pixel = opaqueAt(card, point);
        if (pixel) return { pixel, point: point.toArray() };
      }
      return null;
    }

    // The first place a solid's triangles pass through a card's drawing, or null.
    function throughCard(card, holder) {
      const corner = new THREE.Vector3();
      for (const mesh of surfaces(holder)) {
        const toWorld = mesh.matrixWorld;
        let hit = null;
        mesh.geometry.boundsTree.shapecast({
          intersectsBounds: (box) => {
            let [above, below] = [0, 0];
            for (let k = 0; k < 8; k += 1) {
              corner.set(k & 1 ? box.max.x : box.min.x, k & 2 ? box.max.y : box.min.y, k & 4 ? box.max.z : box.min.z);
              const d = corner.applyMatrix4(toWorld).sub(card.origin).dot(card.normal);
              if (d > CARD_MARGIN) above += 1;
              else if (d < -CARD_MARGIN) below += 1;
            }
            return above === 8 || below === 8 ? BVH_SKIP : BVH_ENTER;
          },
          intersectsTriangle: (triangle) => {
            hit = triangleHit(card, [triangle.a, triangle.b, triangle.c].map((p) => p.clone().applyMatrix4(toWorld)));
            return hit !== null;
          },
        });
        if (hit) return hit;
      }
      return null;
    }

    // Each shown card a solid passes through where the card is drawn. The object a card stands
    // against touches its back by design, so it is left out.
    function cardCrossings(objects) {
      const found = [];
      for (const card of cards) {
        const holder = holders.get(card.item.id);
        if (!holder.visible) continue;
        const plane = cardPlane(card);
        const reach = new THREE.Box3().setFromObject(card.plane).expandByScalar(CARD_MARGIN);
        const place = card.item.place || {};
        for (const item of objects) {
          if (item.kind === 'card' || (place.rests === 'against' && place.parent === item.id)) continue;
          const theirs = holders.get(item.id);
          if (!theirs.visible || !reach.intersectsBox(boxOf(theirs))) continue;
          const hit = throughCard(plane, theirs);
          if (hit) found.push({ card: card.item.id, object: item.id, ...hit });
        }
      }
      return found;
    }

    // The probe and the tests read the built scene through this handle.
    const state = { scene, camera, renderer, holders, centres, cards, chain };
    // The card crossings alone at t, for a check of every frame without the probe's id render.
    function crossCards(t = drawn) {
      draw(t);
      return cardCrossings(stage.objects);
    }

    return { ready: build(), draw, inspect, crossCards, state };
  }

  const api = {
    LOOKS, sunDirection, yawTowards, cardFrame, frameSeed, propertyAt, cameraAt, poseAt, lens, cocPixels, focusAt, nodeOrder, solveLayout, multiply, pointOf, yawOf, nodeMatrix, mount,
  };
  if (inNode) module.exports = api;
  else root.animkitStage3d = api;
})(this);
