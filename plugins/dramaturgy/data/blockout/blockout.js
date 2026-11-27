// Draws one view of a blockout scene that dramakit's blockout_scene.py built, and hands back a PNG.
import * as THREE from 'three';

const SKY = 0xdfe6ee;
const FLOOR = 0xcfcfc8;
const GRID = 0xa9a9a2;
const EDGE = 0x1d1d1f;
const FRONT = 0x222222;

function floor(group, plan) {
  const plane = new THREE.Mesh(
    new THREE.PlaneGeometry(plan.width_m, plan.depth_m),
    new THREE.MeshLambertMaterial({ color: FLOOR }),
  );
  plane.rotation.x = -Math.PI / 2;
  plane.position.set(plan.width_m / 2, 0, -plan.depth_m / 2);
  group.add(plane);
  // A line every metre, so sizes and distances can be read off the picture.
  const points = [];
  for (let x = 0; x <= plan.width_m + 1e-9; x += 1) {
    points.push(new THREE.Vector3(x, 0.002, 0), new THREE.Vector3(x, 0.002, -plan.depth_m));
  }
  for (let y = 0; y <= plan.depth_m + 1e-9; y += 1) {
    points.push(new THREE.Vector3(0, 0.002, -y), new THREE.Vector3(plan.width_m, 0.002, -y));
  }
  group.add(new THREE.LineSegments(
    new THREE.BufferGeometry().setFromPoints(points),
    new THREE.LineBasicMaterial({ color: GRID }),
  ));
}

function piece(group, box) {
  const [width, height, depth] = box.size;
  const geometry = new THREE.BoxGeometry(width, height, depth);
  const solid = new THREE.Mesh(geometry, new THREE.MeshLambertMaterial({ color: box.colour }));
  const holder = new THREE.Group();
  holder.add(solid);
  holder.add(new THREE.LineSegments(
    new THREE.EdgesGeometry(geometry),
    new THREE.LineBasicMaterial({ color: EDGE }),
  ));
  if (box.marks_front) {
    // A dark band on the north face before the turn, which is the front the plan's facing turns.
    const band = new THREE.Mesh(
      new THREE.BoxGeometry(width * 0.6, height * 0.15, 0.02),
      new THREE.MeshLambertMaterial({ color: FRONT }),
    );
    band.position.set(0, height * 0.3, -depth / 2 - 0.011);
    holder.add(band);
  }
  holder.position.set(...box.centre);
  holder.rotation.y = THREE.MathUtils.degToRad(box.turn_deg);
  group.add(holder);
}

function camera(view) {
  const aspect = view.width / view.height;
  const made = view.half_height_m === null
    ? new THREE.PerspectiveCamera(view.vertical_fov_deg, aspect, 0.05, 500)
    : new THREE.OrthographicCamera(
      -view.half_height_m * aspect, view.half_height_m * aspect,
      view.half_height_m, -view.half_height_m, 0.05, 1000,
    );
  made.up.set(...view.up);
  made.position.set(...view.position);
  made.lookAt(...view.target);
  return made;
}

window.renderView = (plan, view) => {
  // A fresh canvas for each view: a disposed renderer leaves its context on the old one.
  const canvas = document.createElement('canvas');
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(view.width, view.height, false);
  renderer.setClearColor(SKY);
  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8a8a, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 1.4);
  sun.position.set(-0.6, 1.0, 0.8);
  scene.add(sun);
  const group = new THREE.Group();
  floor(group, plan.floor);
  plan.boxes.forEach((box) => piece(group, box));
  scene.add(group);
  renderer.render(scene, camera(view));
  const png = canvas.toDataURL('image/png');
  renderer.dispose();
  return png;
};
window.blockoutReady = true;
