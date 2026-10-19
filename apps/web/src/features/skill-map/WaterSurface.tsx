import { useEffect, useRef } from "react";

/** Original Canvas2D caustics and pointer ripples; no remote assets or WebGL dependency. */
export default function WaterSurface({ reduced }: { reduced: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const host = canvas?.closest<HTMLElement>(".map-region,.server-map") ?? canvas?.parentElement?.parentElement;
    const ctx = canvas?.getContext("2d", { alpha: true });
    if (!canvas || !host || !ctx) return;
    const texture = document.createElement("canvas");
    let textureWidth = 256,
      textureHeight = 160;
    texture.width = textureWidth;
    texture.height = textureHeight;
    const tc = texture.getContext("2d");
    if (!tc) return;
    let pixels = tc.createImageData(textureWidth, textureHeight);
    let width = 1,
      height = 1,
      frame = 0,
      lastFrame = -100,
      lastPointer = 0;
    let ripples: { x: number; y: number; birth: number; force: number }[] = [];
    let disposed = false;
    const resize = () => {
      width = host.clientWidth;
      height = host.clientHeight;
      const compact = width < 700;
      textureWidth = compact ? 160 : 256;
      textureHeight = compact ? 100 : 160;
      texture.width = textureWidth;
      texture.height = textureHeight;
      pixels = tc.createImageData(textureWidth, textureHeight);
      canvas.dataset.quality = compact ? "compact" : "full";
      const dpr = Math.min(devicePixelRatio, compact ? 1 : 1.5);
      canvas.width = width * dpr;
      canvas.height = height * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (reduced) draw(0);
    };
    function draw(now: number) {
      if (!ctx || !tc || !canvas) return;
      const t = now / 12000;
      for (let y = 0; y < textureHeight; y++) {
        for (let x = 0; x < textureWidth; x++) {
          const u = x / textureWidth,
            v = y / textureHeight;
          const wx = u * 23 + Math.sin(v * 12 + t * 1.5) * 1.7;
          const wy = v * 17 + Math.sin(u * 15 - t) * 1.7;
          const field =
            Math.sin(wx + t) +
            Math.sin(wy - t * 0.7) +
            0.45 * Math.sin(wx + wy + t * 0.5);
          const light = Math.exp(-Math.abs(field) * 10);
          const shade = Math.exp(-Math.abs(field + 0.55) * 5);
          const i = (y * textureWidth + x) * 4;
          pixels.data[i] = 218 + light * 37 - shade * 18;
          pixels.data[i + 1] = 242 + light * 13 - shade * 6;
          pixels.data[i + 2] = 227 + light * 28 - shade * 4;
          pixels.data[i + 3] = 90 + light * 75;
        }
      }
      tc.putImageData(pixels, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(texture, 0, 0, width, height);
      // Slow, refracted bands of light across the water surface.
      ctx.save();
      for (let i = 0; i < 5; i++) {
        const cx = width * (0.12 + i * 0.22) + Math.sin(t + i) * 70;
        const glow = ctx.createRadialGradient(
          cx,
          height * 0.45,
          0,
          cx,
          height * 0.45,
          height * 0.75,
        );
        glow.addColorStop(0, "rgba(255,255,238,.17)");
        glow.addColorStop(1, "rgba(255,255,238,0)");
        ctx.fillStyle = glow;
        ctx.fillRect(0, 0, width, height);
      }
      // A few drifting light motes add depth without DOM animation layers.
      for (let i = 0; i < (width < 700 ? 6 : 12); i++) {
        const x = width * ((i * 0.618 + 0.08) % 1) + Math.sin(t * 0.7 + i) * 24;
        const y =
          height * ((i * 0.381 + 0.14) % 1) + Math.cos(t * 0.6 + i) * 30;
        ctx.beginPath();
        ctx.arc(x, y, 1.4 + (i % 3) * 0.6, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(255,255,232,${0.28 + Math.sin(t + i) * 0.16})`;
        ctx.fill();
      }
      ripples = ripples.filter((r) => now - r.birth < 2600);
      for (const r of ripples) {
        const progress = (now - r.birth) / 2600;
        for (let ring = 0; ring < 3; ring++) {
          const radius = Math.max(0, progress * 145 - ring * 18);
          if (!radius) continue;
          ctx.beginPath();
          ctx.ellipse(
            r.x * width,
            r.y * height,
            radius,
            radius * 0.66,
            -0.15,
            0,
            Math.PI * 2,
          );
          ctx.strokeStyle = `rgba(255,255,255,${(1 - progress) * 0.65 * r.force})`;
          ctx.lineWidth = 2 - progress;
          ctx.stroke();
          ctx.beginPath();
          ctx.ellipse(
            r.x * width,
            r.y * height + 2,
            radius + 2,
            radius * 0.66,
            -0.15,
            0,
            Math.PI * 2,
          );
          ctx.strokeStyle = `rgba(62,135,104,${(1 - progress) * 0.13 * r.force})`;
          ctx.lineWidth = 1;
          ctx.stroke();
        }
      }
      ctx.restore();
      canvas.dataset.frames = String(Number(canvas.dataset.frames ?? 0) + 1);
      canvas.dataset.ripples = String(ripples.length);
    }
    const tick = (now: number) => {
      if (disposed || document.hidden) return;
      if (now - lastFrame >= (width < 700 ? 100 : 65)) {
        draw(now);
        lastFrame = now;
      }
      frame = requestAnimationFrame(tick);
    };
    const pointer = (event: PointerEvent) => {
      if (reduced) return;
      if (
        (event.target as Element)?.closest(
          "button, input, a, .detail-panel, .map-empty",
        )
      )
        return;
      const now = performance.now();
      if (
        event.type === "pointermove" &&
        (now - lastPointer < 160 || event.pointerType === "touch")
      )
        return;
      lastPointer = now;
      const box = host.getBoundingClientRect();
      ripples.push({
        x: (event.clientX - box.left) / width,
        y: (event.clientY - box.top) / height,
        birth: now,
        force: event.type === "pointerdown" ? 1 : 0.5,
      });
      if (ripples.length > 18) ripples.shift();
    };
    const visibility = () => {
      cancelAnimationFrame(frame);
      if (!document.hidden && !reduced) frame = requestAnimationFrame(tick);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    resize();
    host.addEventListener("pointermove", pointer, {
      passive: true,
      capture: true,
    });
    host.addEventListener("pointerdown", pointer, {
      passive: true,
      capture: true,
    });
    document.addEventListener("visibilitychange", visibility);
    if (!reduced) frame = requestAnimationFrame(tick);
    return () => {
      disposed = true;
      cancelAnimationFrame(frame);
      observer.disconnect();
      host.removeEventListener("pointermove", pointer, true);
      host.removeEventListener("pointerdown", pointer, true);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [reduced]);
  return (
    <div className="water-surface" aria-hidden="true">
      <canvas ref={ref} className="water-caustics" />
      <div className="water-shimmer" />
      <div className="water-light-ray" />
    </div>
  );
}
