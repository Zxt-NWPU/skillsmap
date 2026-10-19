import { memo, useEffect, useRef } from "react";

type Point = { x: number; y: number };
type Props = {
  point?: Point;
  nodeId?: string;
  reduced: boolean;
  economy: boolean;
};

/** Decorative light has no relationship to mastery or model progress. */
function KnowledgeField({ point, nodeId, reduced, economy }: Props) {
  const root = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const live = useRef({ point, nodeId });
  const repaint = useRef<(() => void) | undefined>(undefined);
  live.current = { point, nodeId };
  const still = reduced || economy;

  useEffect(() => {
    const element = canvas.current;
    const surface = root.current;
    if (!element || !surface) return;
    const ctx = element.getContext("2d", { alpha: true });
    if (!ctx) {
      surface.dataset.fallback = "true";
      return;
    }
    let width = 1,
      height = 1,
      frame = 0,
      last = 0,
      phase = 0;
    let seed = 271828,
      painted = 0,
      activeNode = live.current.nodeId;
    let burst = -2000;
    const pointer = { x: -1000, y: -1000 };
    const random = () => {
      seed = (seed * 16807) % 2147483647;
      return (seed - 1) / 2147483646;
    };
    const dust = Array.from({ length: still ? 72 : 190 }, () => ({
      x: random(),
      y: random(),
      size: 0.45 + random() * 1.1,
      opacity: 0.16 + random() * 0.52,
      phase: random() * Math.PI * 2,
    }));
    const streams = Array.from({ length: still ? 70 : 210 }, (_, i) => ({
      angle: random() * Math.PI * 2,
      band: i % 7,
      size: 0.45 + random() * 1.3,
      drift: 0.035 + random() * 0.055,
      warm: i % 5 === 0,
    }));
    const glow = document.createElement("canvas");
    glow.width = glow.height = 128;
    const paint = glow.getContext("2d");
    if (paint) {
      const gradient = paint.createRadialGradient(64, 64, 0, 64, 64, 64);
      gradient.addColorStop(0, "rgba(172,216,226,.22)");
      gradient.addColorStop(0.32, "rgba(110,166,186,.10)");
      gradient.addColorStop(1, "rgba(110,166,186,0)");
      paint.fillStyle = gradient;
      paint.fillRect(0, 0, 128, 128);
    }
    const render = (time: number, force = false) => {
      if (!force && time - last < 22) {
        frame = requestAnimationFrame(render);
        return;
      }
      const dt = last ? Math.min(50, time - last) : 0;
      if (!still) phase += dt * 0.001;
      last = time;
      if (activeNode !== live.current.nodeId) {
        activeNode = live.current.nodeId;
        burst = phase;
      }
      const centre = live.current.point ?? { x: width * 0.52, y: height * 0.5 };
      const radius = Math.max(160, Math.min(width * 0.37, height * 0.44, 370));
      ctx.clearRect(0, 0, width, height);
      ctx.globalCompositeOperation = "source-over";
      for (const p of dust) {
        const alpha =
          p.opacity *
          (still ? 0.6 : 0.5 + 0.22 * Math.sin(phase * 0.65 + p.phase));
        ctx.fillStyle = `rgba(177,204,222,${alpha})`;
        ctx.beginPath();
        ctx.arc(p.x * width, p.y * height, p.size, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalCompositeOperation = "screen";
      ctx.globalAlpha = 0.55;
      ctx.drawImage(
        glow,
        centre.x - radius * 1.6,
        centre.y - radius * 1.1,
        radius * 3.2,
        radius * 2.2,
      );
      ctx.globalAlpha = 1;
      ctx.save();
      ctx.translate(centre.x, centre.y);
      ctx.rotate(-0.32);
      ctx.scale(1, 0.58);
      for (let band = 0; band < 7; band++) {
        const r = radius * (0.63 + band * 0.081);
        ctx.beginPath();
        for (let i = 0; i <= 96; i++) {
          const a = (i / 96) * Math.PI * 2;
          const wobble =
            Math.sin(a * 3 + phase * 0.12 + band * 0.3) * (5 + band * 0.4);
          const x = Math.cos(a) * (r + wobble),
            y = Math.sin(a) * (r + wobble);
          if (!i) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.strokeStyle =
          band === 2 ? "rgba(223,188,131,.17)" : "rgba(147,197,212,.075)";
        ctx.lineWidth = 0.75;
        ctx.stroke();
      }
      ctx.restore();
      const cos = Math.cos(-0.32),
        sin = Math.sin(-0.32);
      for (const p of streams) {
        const a = p.angle + phase * p.drift;
        const r =
          radius * (0.63 + p.band * 0.081) +
          Math.sin(a * 3 + phase * 0.12 + p.band * 0.3) * (5 + p.band * 0.4);
        const x = Math.cos(a) * r,
          y = Math.sin(a) * r * 0.58;
        let px = centre.x + x * cos - y * sin,
          py = centre.y + x * sin + y * cos;
        const distance = Math.hypot(pointer.x - px, pointer.y - py);
        if (!still && distance < 145) {
          const pull = (1 - distance / 145) * 0.045;
          px += (pointer.x - px) * pull;
          py += (pointer.y - py) * pull;
        }
        const depth = 0.2 + (Math.sin(a) + 1) * 0.28;
        const color = p.warm
          ? `rgba(232,202,156,${depth})`
          : `rgba(174,221,232,${depth})`;
        ctx.strokeStyle = color;
        ctx.lineWidth = p.size * 0.65;
        ctx.beginPath();
        ctx.moveTo(px, py);
        ctx.lineTo(px - Math.sin(a) * 3.2, py + Math.cos(a) * 1.8);
        ctx.stroke();
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(px, py, p.size * 0.65, 0, Math.PI * 2);
        ctx.fill();
      }
      const age = phase - burst;
      if (!still && age >= 0 && age < 1.6) {
        const ease = 1 - Math.pow(1 - age / 1.6, 3);
        ctx.globalAlpha = (1 - age / 1.6) * 0.4;
        ctx.strokeStyle = "#dfbc83";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(centre.x, centre.y, 35 + ease * 145, 0, Math.PI * 2);
        ctx.stroke();
        for (let i = 0; i < 18; i++) {
          const a = (i / 18) * Math.PI * 2 + 0.15;
          const r = 45 + ease * (90 + (i % 4) * 18);
          ctx.fillStyle = i % 3 ? "#bfe7ef" : "#f3d5a7";
          ctx.beginPath();
          ctx.arc(
            centre.x + Math.cos(a) * r,
            centre.y + Math.sin(a) * r,
            1,
            0,
            Math.PI * 2,
          );
          ctx.fill();
        }
        ctx.globalAlpha = 1;
      }
      ctx.globalCompositeOperation = "source-over";
      if (++painted % 15 === 0 || force)
        surface.dataset.frames = String(painted);
      if (!still && !document.hidden) frame = requestAnimationFrame(render);
    };
    const resize = () => {
      width = surface.clientWidth || 1;
      height = surface.clientHeight || 1;
      const ratio = Math.min(
        devicePixelRatio || 1,
        1.5,
        Math.sqrt(2800000 / (width * height)),
      );
      element.width = Math.round(width * ratio);
      element.height = Math.round(height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      cancelAnimationFrame(frame);
      last = 0;
      render(performance.now(), true);
    };
    const visibility = () => {
      cancelAnimationFrame(frame);
      last = 0;
      surface.dataset.paused = String(document.hidden);
      if (!document.hidden) render(performance.now(), true);
    };
    repaint.current = () => render(performance.now(), true);
    const move = (event: PointerEvent) => {
      const bounds = surface.getBoundingClientRect();
      pointer.x = event.clientX - bounds.left;
      pointer.y = event.clientY - bounds.top;
    };
    const leave = () => {
      pointer.x = pointer.y = -1000;
    };
    const map = surface.closest(".map-region");
    if (!still) {
      map?.addEventListener("pointermove", move as EventListener, {
        passive: true,
      });
      map?.addEventListener("pointerleave", leave);
    }
    const observer = new ResizeObserver(resize);
    observer.observe(surface);
    document.addEventListener("visibilitychange", visibility);
    resize();
    return () => {
      repaint.current = undefined;
      cancelAnimationFrame(frame);
      observer.disconnect();
      document.removeEventListener("visibilitychange", visibility);
      map?.removeEventListener("pointermove", move as EventListener);
      map?.removeEventListener("pointerleave", leave);
    };
  }, [still]);

  // Static quality still follows camera/focus changes, without an animation loop.
  useEffect(() => {
    if (still && !document.hidden) repaint.current?.();
  }, [still, point?.x, point?.y, nodeId]);

  return (
    <div
      className="lumen-atmosphere"
      ref={root}
      aria-hidden="true"
      data-motion={still ? "still" : "flow"}
      data-focus-node={nodeId}
    >
      <div className="lumen-volume" />
      <canvas className="lumen-light-field" ref={canvas} />
      {point && (
        <div
          className="lumen-focus-anchor"
          style={{ transform: `translate(${point.x}px, ${point.y}px)` }}
        >
          <div className="lumen-lens" key={nodeId}>
            <div className="lumen-caustic" />
            <svg className="lumen-engraving" viewBox="0 0 800 800" fill="none">
              <circle className="lumen-calibration" cx="400" cy="400" r="324" />
              <circle className="lumen-minor-ticks" cx="400" cy="400" r="335" />
              <circle className="lumen-aperture" cx="400" cy="400" r="357" />
              <path d="M400 30v17m0 706v17M30 400h17m706 0h17" />
            </svg>
          </div>
        </div>
      )}
      <div className="lumen-vignette" />
    </div>
  );
}

export default memo(KnowledgeField);
