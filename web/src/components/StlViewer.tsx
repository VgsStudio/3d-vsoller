import { Suspense } from "react";
import { Canvas, useLoader } from "@react-three/fiber";
import { OrbitControls, Center, Bounds } from "@react-three/drei";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";

function Model({ url }: { url: string }) {
  const geometry = useLoader(STLLoader, url);
  return (
    <mesh geometry={geometry} rotation={[-Math.PI / 2, 0, 0]}>
      <meshStandardMaterial color="#5bc0de" roughness={0.45} metalness={0.1} />
    </mesh>
  );
}

interface Props {
  url: string;
  /** Full drag/zoom controls + hint text. false = auto-rotate only, no
   * pointer interaction — for small in-card previews inside a scrollable
   * list, where drag-to-orbit would fight the page scroll. */
  interactive?: boolean;
  /** Drag to spin, without zoom or hint (grid cards). */
  rotatable?: boolean;
  /** Whether the model spins on its own. Default true; pass false and flip
   * it on hover (see TimelineEntry) so a page full of cards doesn't spin
   * all at once. */
  autoRotate?: boolean;
  className?: string;
}

export function StlViewer({ url, interactive = true, rotatable = interactive, autoRotate = true, className }: Props) {
  return (
    <div className={`stl-viewer ${className ?? ""}`}>
      <Canvas camera={{ position: [60, 60, 60], fov: 40 }}>
        {/* Self-contained lighting only — no external HDR/environment fetch,
            which is a hard dependency for a public site (a rate-limited or
            offline CDN would blank the whole page, as it did once here). */}
        <ambientLight intensity={0.7} />
        <directionalLight position={[40, 60, 30]} intensity={1.1} />
        <directionalLight position={[-30, -20, -40]} intensity={0.3} />
        <Suspense fallback={null}>
          <Bounds fit clip observe margin={1.55}>
            <Center>
              <Model url={url} />
            </Center>
          </Bounds>
        </Suspense>
        <OrbitControls
          makeDefault
          autoRotate={autoRotate}
          autoRotateSpeed={1.2}
          enableZoom={interactive}
          enablePan={false}
          enableRotate={rotatable}
        />
      </Canvas>
      {interactive && <div className="stl-viewer-hint">arraste pra girar · scroll pra zoom</div>}
    </div>
  );
}
