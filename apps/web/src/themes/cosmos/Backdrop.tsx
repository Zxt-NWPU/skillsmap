import { lazy, Suspense } from "react";
const ParticleGalaxy = lazy(() =>
  import("./ParticleGalaxy").then((module) => ({
    default: module.GalaxyCanvas,
  })),
);
export default function Backdrop({ reduced }: { reduced: boolean }) {
  return (
    <Suspense fallback={<div className="particle-galaxy" aria-hidden="true" />}>
      <ParticleGalaxy
        zoom={1}
        focus={null}
        center={{ x: 0.59, y: 0.49 }}
        paused={reduced}
        reducedMotion={reduced}
        className="particle-galaxy"
      />
    </Suspense>
  );
}
