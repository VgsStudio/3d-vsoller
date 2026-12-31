import { Box3, Vector3, type BufferGeometry } from "three";

export const CAMERA = { fov: 23.9, direction: new Vector3(0.484, 0.407, 0.775), distance: 6.1 };

/** Stands STLs (Z up) on the table as one, centered, with a diagonal of 2. Returns the height. */
export function place(...geometries: BufferGeometry[]): number {
  const box = new Box3();
  for (const geometry of geometries) {
    geometry.rotateX(-Math.PI / 2);
    geometry.computeBoundingBox();
    if (geometry.boundingBox) box.union(geometry.boundingBox);
  }
  const size = box.getSize(new Vector3());
  const middle = box.getCenter(new Vector3());
  const scale = 2 / size.length();
  for (const geometry of geometries) {
    geometry.translate(-middle.x, -box.min.y, -middle.z).scale(scale, scale, scale);
    geometry.computeVertexNormals(); // some slicers and CAD tools write empty normals
  }
  return size.y * scale;
}
