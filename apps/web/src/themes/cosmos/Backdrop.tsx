import { lazy, Suspense } from "react";
const ParticleGalaxy = lazy(() =>
  import("./ParticleGalaxy").then((module) => ({
    default: module.GalaxyCanvas,
  })),
);
export default function Backdrop({
  reduced,
  economy = false,
  anchor,
}: {
  reduced: boolean;
  economy?: boolean;
  anchor?: { x: number; y: number };
}) {
  return (
    <Suspense fallback={<div className="particle-galaxy" aria-hidden="true" />}>
      <ParticleGalaxy
        zoom={1}
        focus={null}
        center={{ x: 0.5, y: 0.5 }}
        anchorPixels={anchor}
        lockCenter={Boolean(anchor)}
        paused={reduced}
        reducedMotion={reduced}
        economy={economy}
        className="particle-galaxy"
      />
    </Suspense>
  );
}
