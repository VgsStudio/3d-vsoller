import { Suspense, useMemo } from "react";
import { Canvas, useLoader } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import { CAMERA, place } from "../utils/place";

function Piece({ url, color }: { url: string; color: string }) {
  const loaded = useLoader(STLLoader, url);
  const [geometry, height] = useMemo(() => {
    const copy = loaded.clone(); // the loader caches the original
    return [copy, place(copy)] as const;
  }, [loaded]);
  return (
    <>
      <mesh geometry={geometry} castShadow receiveShadow>
        <meshStandardMaterial color={color} roughness={0.5} />
      </mesh>
      <OrbitControls makeDefault target={[0, height / 2, 0]} autoRotate autoRotateSpeed={0.8} enablePan={false} minDistance={2.5} maxDistance={9} maxPolarAngle={Math.PI / 2 - 0.02} />
    </>
  );
}

/** The live model on the studio table, in the filament's color. */
export function StlViewer({ url, color }: { url: string; color: string }) {
  const [x, y, z] = CAMERA.direction.toArray().map((n) => n * CAMERA.distance * 0.92);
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
          <Piece url={url} color={color} />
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
