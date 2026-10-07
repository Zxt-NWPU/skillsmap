import { lazy, Suspense } from "react";
const ParticleGalaxy = lazy(() =>
  import("./ParticleGalaxy").then((module) => ({
    default: module.GalaxyCanvas,
  })),
);
export default function Backdrop({
  reduced,
  economy = false,
}: {
  reduced: boolean;
  economy?: boolean;
}) {
  return (
    <Suspense fallback={<div className="particle-galaxy" aria-hidden="true" />}>
      <ParticleGalaxy
        zoom={1}
        focus={null}
        center={{ x: 0.5, y: 0.5 }}
        paused={reduced}
        reducedMotion={reduced}
        economy={economy}
        className="particle-galaxy"
      />
    </Suspense>
  );
}
