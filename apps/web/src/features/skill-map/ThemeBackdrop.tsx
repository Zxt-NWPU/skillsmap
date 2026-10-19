import { getTheme } from "../../themes/registry";
import { memo, useEffect, useRef } from "react";
import { useTheme } from "../../app/ThemeProvider";
import WaterSurface from "./WaterSurface";
import ParticleBackdrop from "../../themes/cosmos/Backdrop";
import FocusBackdrop from "../../themes/game/FocusBackdrop";
import KnowledgeField from "../../themes/lumen/Backdrop";
import useMapAnchor from "./useMapAnchor";

function Stars({ reduced, warm }: { reduced: boolean; warm: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const context = canvas.getContext("2d");
    if (!context) return;
    let width = 0,
      height = 0,
      frame = 0,
      last = 0,
      seed = 8721;
    const random = () => {
      seed = (seed * 16807) % 2147483647;
      return (seed - 1) / 2147483646;
    };
    const stars = Array.from({ length: 300 }, () => ({
      x: random(),
      y: random(),
      r: random() * 1.3 + 0.25,
      phase: random() * 6.28,
      alpha: 0.12 + random() * 0.7,
    }));
    const draw = (time: number) => {
      if (time - last > 45 || reduced || !last) {
        last = time;
        context.clearRect(0, 0, width, height);
        for (const star of stars) {
          const alpha =
            star.alpha *
            (reduced ? 0.8 : 0.7 + 0.3 * Math.sin(time * 0.00065 + star.phase));
          context.fillStyle = warm
            ? `rgba(230,210,157,${alpha * 0.48})`
            : `rgba(214,226,255,${alpha})`;
          context.beginPath();
          context.arc(star.x * width, star.y * height, star.r, 0, Math.PI * 2);
          context.fill();
        }
      }
      if (!reduced && !document.hidden) frame = requestAnimationFrame(draw);
    };
    const resize = () => {
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      const ratio = Math.min(devicePixelRatio, width < 760 ? 1 : 1.5);
      canvas.width = width * ratio;
      canvas.height = height * ratio;
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      cancelAnimationFrame(frame);
      draw(performance.now());
    };
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    const resume = () => {
      cancelAnimationFrame(frame);
      if (!document.hidden) draw(performance.now());
    };
    document.addEventListener("visibilitychange", resume);
    resize();
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      document.removeEventListener("visibilitychange", resume);
    };
  }, [reduced, warm]);
  return <canvas ref={ref} className="theme-stars" />;
}

function ThemeBackdrop({
  reduced,
  economy = false,
  nodeId,
  geometryKey = "",
}: {
  reduced: boolean;
  economy?: boolean;
  nodeId?: string;
  geometryKey?: string;
}) {
  const field = useRef<HTMLDivElement>(null);
  const anchor = useMapAnchor(nodeId, geometryKey, field);
  const { theme } = useTheme();
  const definition = getTheme(theme);
  const skin = definition.base;
  const backdrop =
    definition.backdrop ?? (skin === "water" ? "water" : "stars");
  return (
    <div
      ref={field}
      className="map-ambient"
      aria-hidden="true"
      data-focus-node={anchor.point ? nodeId : undefined}
    >
      {backdrop === "knowledge-field" ? (
        <KnowledgeField point={anchor.point} nodeId={nodeId} reduced={reduced} economy={economy}/>
      ) : backdrop === "particle-galaxy" ? (
        <ParticleBackdrop
          reduced={reduced}
          economy={economy}
          anchor={anchor.point}
        />
      ) : backdrop === "water" ? (
        <WaterSurface reduced={reduced} />
      ) : (
        <>
          <div
            className="theme-backdrop"
            aria-hidden="true"
            data-reduced={reduced}
          >
            <Stars reduced={reduced} warm={skin === "game"} />
            <div className="theme-nebula" />
            {theme !== "game" && (
              <div
                className="theme-seal"
                style={
                  anchor.point
                    ? { left: anchor.point.x, top: anchor.point.y }
                    : undefined
                }
              />
            )}
          </div>
          {theme === "game" && anchor.point && nodeId && (
            <FocusBackdrop nodeId={nodeId} point={anchor.point} />
          )}
        </>
      )}
    </div>
  );
}
export default memo(ThemeBackdrop);
