import {
  AmbientLight, Color, DirectionalLight, Mesh, MeshStandardMaterial, PCFSoftShadowMap, PerspectiveCamera, PlaneGeometry, Scene,
  ShadowMaterial, Vector3, WebGLRenderer,
} from "three";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import { CAMERA, place } from "./place";

// One renderer for every still: browsers allow only ~16 WebGL canvases on a page.
let renderer: WebGLRenderer | undefined;
let queue: Promise<unknown> = Promise.resolve();
const done = new Map<string, Promise<string>>();

// A phone should not pull a 70 MB model just to draw a card.
const MAX_BYTES = 8_000_000;

/** Same table, camera and light direction as nuvem/estudio/render.py, which makes the good stills. */
async function render(url: string, color: string): Promise<string> {
  const abort = new AbortController();
  const res = await fetch(url, { signal: abort.signal });
  if (!res.ok || Number(res.headers.get("content-length")) > MAX_BYTES) {
    abort.abort();
    throw new Error(`No still for ${url}`);
  }
  const geometry = new STLLoader().parse(await res.arrayBuffer());
  const height = place(geometry);

  if (!renderer) {
    renderer = new WebGLRenderer({ alpha: true, antialias: true, preserveDrawingBuffer: true });
    renderer.setSize(560, 560);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = PCFSoftShadowMap;
  }
  const material = new MeshStandardMaterial({ color: new Color(color), roughness: 0.5 });
  const mesh = new Mesh(geometry, material);
  mesh.castShadow = mesh.receiveShadow = true;
  const table = new Mesh(new PlaneGeometry(20, 20).rotateX(-Math.PI / 2), new ShadowMaterial({ opacity: 0.22 }));
  table.receiveShadow = true;
  const key = new DirectionalLight(0xffffff, 2.6);
  key.position.set(-2.2, 5, 1.6);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.radius = 12;
  key.shadow.normalBias = 0.02;
  Object.assign(key.shadow.camera, { left: -2.5, right: 2.5, top: 2.5, bottom: -2.5 });
  const fill = new DirectionalLight(0xffffff, 0.6);
  fill.position.set(3.5, 2, 3);
  const scene = new Scene();
  scene.add(mesh, table, key, fill, new AmbientLight(0xffffff, 1.5));

  const camera = new PerspectiveCamera(CAMERA.fov, 1, 0.1, 50);
  const target = new Vector3(0, height / 2, 0);
  camera.position.copy(target).add(CAMERA.direction.clone().multiplyScalar(CAMERA.distance));
  camera.lookAt(target);
  renderer.render(scene, camera);
  geometry.dispose();
  material.dispose();
  return renderer.domElement.toDataURL("image/webp", 0.9);
}

export function snapshot(url: string, color: string): Promise<string> {
  const id = `${color} ${url}`;
  let result = done.get(id);
  if (!result) {
    result = queue.then(() => render(url, color));
    queue = result.catch(() => undefined);
    done.set(id, result);
  }
  return result;
}
