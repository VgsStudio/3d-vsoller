import { Box3, Vector3, type BufferGeometry } from "three";

export const CAMERA = { fov: 23.9, direction: new Vector3(0.484, 0.407, 0.775), distance: 6.1 };

/** Stands an STL (Z up) on the table, centered, with a diagonal of 2. Returns its height. */
export function place(geometry: BufferGeometry): number {
  geometry.rotateX(-Math.PI / 2);
  geometry.computeBoundingBox();
  const box = geometry.boundingBox ?? new Box3();
  const size = box.getSize(new Vector3());
  const middle = box.getCenter(new Vector3());
  const scale = 2 / size.length();
  geometry.translate(-middle.x, -box.min.y, -middle.z).scale(scale, scale, scale);
  geometry.computeVertexNormals(); // some slicers and CAD tools write empty normals
  return size.y * scale;
}
