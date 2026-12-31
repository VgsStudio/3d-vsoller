import { Suspense, useMemo, useRef } from "react";
import { Canvas, useFrame, useLoader } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import { MathUtils, Vector3, type Mesh } from "three";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import { CAMERA, place } from "../utils/place";

export interface ViewerPart {
  url: string;
  color: string;
  /** The way this piece comes out of the set, in the STL's axes (Z up). */
  out?: [number, number, number];
}

const APART = 0.6; // the whole set has a diagonal of 2

function Pieces({ parts, apart }: { parts: ViewerPart[]; apart: boolean }) {
  const loaded = useLoader(STLLoader, parts.map((p) => p.url));
  const [geometries, height] = useMemo(() => {
    const copies = loaded.map((g) => g.clone()); // the loader caches the originals
    return [copies, place(...copies)] as const;
  }, [loaded]);
  const meshes = useRef<(Mesh | null)[]>([]);
  const ways = useMemo(() => parts.map(({ out: [x, y, z] = [0, 0, 0] }) => new Vector3(x, z, -y)), [parts]);
  const open = useRef(apart ? 1 : 0);

  useFrame((_, delta) => {
    const goal = apart ? 1 : 0;
    if (open.current === goal) return;
    const next = MathUtils.damp(open.current, goal, 4, Math.min(delta, 0.05));
    open.current = Math.abs(next - goal) < 0.001 ? goal : next;
    meshes.current.forEach((mesh, i) => mesh?.position.copy(ways[i]).multiplyScalar(open.current * APART));
  });

  return (
    <>
      {geometries.map((geometry, i) => (
        <mesh
          key={parts[i].url}
          ref={(mesh) => {
            meshes.current[i] = mesh;
            mesh?.position.copy(ways[i]).multiplyScalar(open.current * APART);
          }}
          geometry={geometry}
          castShadow
          receiveShadow
        >
          <meshStandardMaterial color={parts[i].color} roughness={0.5} />
        </mesh>
      ))}
      <OrbitControls makeDefault target={[0, height / 2, 0]} autoRotate autoRotateSpeed={0.8} enablePan={false} minDistance={2.5} maxDistance={9} maxPolarAngle={Math.PI / 2 - 0.02} />
    </>
  );
}

/** The live model on the studio table, in the filament's color. With more than one part, they can come apart. */
export function StlViewer({ parts, apart = false }: { parts: ViewerPart[]; apart?: boolean }) {
  const [x, y, z] = CAMERA.direction.toArray().map((n) => n * CAMERA.distance * (parts.length > 1 ? 1.12 : 0.92));
  return (
    <div className="stl-viewer">
      <Canvas shadows camera={{ position: [x, y + 0.5, z], fov: CAMERA.fov + 2 }}>
        {/* Self-contained lighting only — no external HDR/environment fetch,
            which is a hard dependency for a public site (a rate-limited or
            offline CDN would blank the whole page, as it did once here). */}
        <ambientLight intensity={1.5} />
        <directionalLight position={[-2.2, 5, 1.6]} intensity={2.6} castShadow shadow-mapSize={[2048, 2048]} shadow-radius={12} shadow-normalBias={0.02}>
          <orthographicCamera attach="shadow-camera" args={[-2.5, 2.5, 2.5, -2.5]} />
        </directionalLight>
        <directionalLight position={[3.5, 2, 3]} intensity={0.6} />
        <Suspense fallback={null}>
          <Pieces parts={parts} apart={apart} />
        </Suspense>
        <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
          <planeGeometry args={[30, 30]} />
          <shadowMaterial opacity={0.2} />
        </mesh>
      </Canvas>
      <div className="stl-viewer-hint">Arraste para girar, role para aproximar</div>
    </div>
  );
}
