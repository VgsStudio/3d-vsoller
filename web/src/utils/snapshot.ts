import {
  AmbientLight, Box3, DirectionalLight, Mesh, MeshStandardMaterial, PerspectiveCamera, Scene, Sphere, Vector3, WebGLRenderer,
} from "three";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";

// One renderer for every still: browsers allow only ~16 WebGL canvases on a page.
let renderer: WebGLRenderer | undefined;
let queue: Promise<unknown> = Promise.resolve();
const done = new Map<string, Promise<string>>();

// A phone should not pull a 70 MB model just to draw a card.
const MAX_BYTES = 8_000_000;

async function render(url: string): Promise<string> {
  const abort = new AbortController();
  const res = await fetch(url, { signal: abort.signal });
  if (!res.ok || Number(res.headers.get("content-length")) > MAX_BYTES) {
    abort.abort();
    throw new Error(`No still for ${url}`);
  }
  const geometry = new STLLoader().parse(await res.arrayBuffer());
  renderer ??= new WebGLRenderer({ alpha: true, antialias: true, preserveDrawingBuffer: true });
  renderer.setSize(640, 480);
  const material = new MeshStandardMaterial({ color: 0xffffff, roughness: 0.6 });
  const mesh = new Mesh(geometry, material);
  mesh.rotation.x = -Math.PI / 2;
  const scene = new Scene();
  const key = new DirectionalLight(0xffffff, 2.1);
  key.position.set(40, 60, 30);
  const fill = new DirectionalLight(0xffffff, 0.45);
  fill.position.set(-30, 20, 40);
  scene.add(mesh, new AmbientLight(0xffffff, 0.95), key, fill);

  const sphere = new Box3().setFromObject(mesh).getBoundingSphere(new Sphere());
  const camera = new PerspectiveCamera(30, 640 / 480, sphere.radius / 100, sphere.radius * 20);
  const distance = (sphere.radius * 1.12) / Math.sin((15 * Math.PI) / 180);
  camera.position.copy(sphere.center).addScaledVector(new Vector3(1, 0.85, 1).normalize(), distance);
  camera.lookAt(sphere.center);
  renderer.render(scene, camera);
  geometry.dispose();
  material.dispose();
  return renderer.domElement.toDataURL("image/webp", 0.9);
}

/** A white still on a transparent background. The page tints it with the filament's color. */
export function snapshot(url: string): Promise<string> {
  let result = done.get(url);
  if (!result) {
    result = queue.then(() => render(url));
    queue = result.catch(() => undefined);
    done.set(url, result);
  }
  return result;
}
