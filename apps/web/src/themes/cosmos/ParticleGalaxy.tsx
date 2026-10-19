import { useEffect, useRef } from "react";
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  Color,
  Group,
  OrthographicCamera,
  Points,
  Scene,
  ShaderMaterial,
  SRGBColorSpace,
  WebGLRenderer,
} from "three";

export interface GalaxyCanvasProps {
  zoom: number;
  focus: { x: number; y: number } | null;
  /** Screen anchor in 0–1 viewport fractions; defaults to the overview-map anchor. */
  center?: { x: number; y: number };
  /** Pixel anchor relative to the map background; independent of canvas width. */
  anchorPixels?: { x: number; y: number };
  /** Graph-linked centre must not lag behind camera motion or pointer parallax. */
  lockCenter?: boolean;
  /** Viewport coordinates: x rightwards, y downwards, one unit = half the viewport. */
  pan?: { x: number; y: number };
  paused?: boolean;
  reducedMotion?: boolean;
  economy?: boolean;
  className?: string;
}

interface ViewState {
  zoom: number;
  focus: { x: number; y: number } | null;
  center: { x: number; y: number } | undefined;
  anchorPixels: { x: number; y: number } | undefined;
  lockCenter: boolean;
  pan: { x: number; y: number };
  paused: boolean;
  reducedMotion: boolean;
}

// Tilt the disc into the reference's roughly horizontal, oblique ellipse.
const GALAXY_TILT = Math.PI / 3;

const vertexShader = /* glsl */ `
  attribute float aSize;
  attribute float aRadius;
  attribute float aPhase;
  attribute float aOpacity;
  attribute vec3 aColor;
  uniform float uTime;
  uniform float uPixelRatio;
  uniform float uScale;
  uniform float uDust;
  varying vec3 vColor;
  varying float vOpacity;
  varying float vPhase;

  void main() {
    vec3 p = position;
    float angle = uTime * (0.004 + (1.0 - aRadius) * 0.009) * 1.68;
    float c = cos(angle);
    float s = sin(angle);
    p.xy = mat2(c, -s, s, c) * p.xy;
    p.z += sin(uTime * 0.11 + aPhase) * 0.028;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
    gl_PointSize = aSize * uPixelRatio * mix(1.0, sqrt(uScale), 0.55);
    vColor = aColor;
    vOpacity = aOpacity;
    vPhase = aPhase;
  }
`;

const fragmentShader = /* glsl */ `
  uniform float uDust;
  varying vec3 vColor;
  varying float vOpacity;
  varying float vPhase;

  void main() {
    vec2 p = gl_PointCoord * 2.0 - 1.0;
    float radius = length(p);
    if (radius > 1.0) discard;
    float gaussian = exp(-radius * radius * mix(5.7, 3.3, uDust));
    float edge = 1.0 - smoothstep(0.72, 1.0, radius);
    float cloud = 0.82 + 0.18 * sin(p.x * 5.0 + vPhase) * cos(p.y * 4.0 - vPhase);
    float alpha = gaussian * edge * vOpacity * mix(1.0, cloud, uDust);
    gl_FragColor = vec4(vColor, alpha);
    #include <colorspace_fragment>
  }
`;

function seededRandom(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let value = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    value = (value + Math.imul(value ^ (value >>> 7), 61 | value)) ^ value;
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
  };
}

function gaussian(random: () => number) {
  return (
    Math.sqrt(-2 * Math.log(Math.max(0.00001, random()))) *
    Math.cos(random() * Math.PI * 2)
  );
}

/** Original procedural geometry; the reference informs the additive point-cloud technique. */
function createGalaxyGeometry(count: number, dust: boolean) {
  const random = seededRandom(dust ? 7239 : 1588);
  const position = new Float32Array(count * 3);
  const colors = new Float32Array(count * 3);
  const size = new Float32Array(count);
  const radius = new Float32Array(count);
  const opacity = new Float32Array(count);
  const phase = new Float32Array(count);
  const cobalt = new Color("#497cff");
  const violet = new Color("#a067ff");
  const cyan = new Color("#64cffe");
  const blue = new Color("#4665d4");
  const color = new Color();

  for (let index = 0; index < count; index += 1) {
    // Broad arms, detached wisps, and a hollowed centre retain visible negative space.
    const halo = random() > 0.83;
    const normalizedRadius = Math.pow(random(), halo ? 0.52 : 0.73);
    const distance = 0.14 + normalizedRadius * 4.45;
    const arm = Math.floor(random() * 3);
    const spread = halo ? 1.65 : 0.22 + normalizedRadius * 0.43;
    const angle =
      (arm * Math.PI * 2) / 3 + distance * 1.35 + gaussian(random) * spread;
    const scatter = gaussian(random) * (0.035 + normalizedRadius * 0.16);
    position[index * 3] = Math.cos(angle) * (distance + scatter) * 1.12;
    position[index * 3 + 1] = Math.sin(angle) * (distance + scatter) * 0.89;
    position[index * 3 + 2] =
      gaussian(random) * (0.09 + normalizedRadius * 0.17);
    radius[index] = normalizedRadius;
    phase[index] = random() * Math.PI * 2;

    const hue = Math.sin(angle - 0.7) * 0.5 + 0.5;
    color.copy(cobalt);
    if (hue > 0.52) color.lerp(violet, (hue - 0.52) * 1.75);
    else color.lerp(cyan, (0.52 - hue) * 1.42);
    color.lerp(blue, Math.max(0, normalizedRadius - 0.63) * 1.5);
    color.multiplyScalar(dust ? 0.73 : 0.72 + random() * 0.65);
    colors[index * 3] = color.r;
    colors[index * 3 + 1] = color.g;
    colors[index * 3 + 2] = color.b;

    const edgeFade = 1 - Math.pow(normalizedRadius, 3.0) * 0.79;
    const coreFade = 0.36 + Math.min(1, normalizedRadius * 5) * 0.64;
    opacity[index] =
      (dust ? 0.025 + random() * 0.052 : 0.24 + random() * 0.55) *
      edgeFade *
      coreFade;
    size[index] = dust
      ? 14 + random() * 36
      : 0.7 + Math.pow(random(), 3.1) * 3.6;
    if (!dust && random() > 0.991) {
      size[index] = 5 + random() * 5;
      opacity[index] *= 0.74;
    }
  }

  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(position, 3));
  geometry.setAttribute("aColor", new BufferAttribute(colors, 3));
  geometry.setAttribute("aSize", new BufferAttribute(size, 1));
  geometry.setAttribute("aRadius", new BufferAttribute(radius, 1));
  geometry.setAttribute("aPhase", new BufferAttribute(phase, 1));
  geometry.setAttribute("aOpacity", new BufferAttribute(opacity, 1));
  return geometry;
}

function createStarfieldGeometry(count: number, aspect: number) {
  const random = seededRandom(4459);
  const positions = new Float32Array(count * 3);
  const colors = new Float32Array(count * 3);
  const sizes = new Float32Array(count);
  const opacities = new Float32Array(count);
  const phases = new Float32Array(count);
  const radii = new Float32Array(count);
  const color = new Color("#a9c4ed");
  for (let index = 0; index < count; index += 1) {
    positions[index * 3] = (random() - 0.5) * Math.max(22, aspect * 18);
    positions[index * 3 + 1] = (random() - 0.5) * 18;
    positions[index * 3 + 2] = -1 - random() * 3;
    colors.set([color.r, color.g, color.b], index * 3);
    sizes[index] = 0.6 + Math.pow(random(), 4) * 3;
    opacities[index] = 0.1 + random() * 0.43;
    phases[index] = random() * Math.PI * 2;
    radii[index] = 1;
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(positions, 3));
  geometry.setAttribute("aColor", new BufferAttribute(colors, 3));
  geometry.setAttribute("aSize", new BufferAttribute(sizes, 1));
  geometry.setAttribute("aRadius", new BufferAttribute(radii, 1));
  geometry.setAttribute("aPhase", new BufferAttribute(phases, 1));
  geometry.setAttribute("aOpacity", new BufferAttribute(opacities, 1));
  return geometry;
}

function createMaterial(dust: boolean, pixelRatio: number) {
  return new ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uPixelRatio: { value: pixelRatio },
      uScale: { value: 1 },
      uDust: { value: dust ? 1 : 0 },
    },
    vertexShader,
    fragmentShader,
    transparent: true,
    depthWrite: false,
    depthTest: false,
    blending: AdditiveBlending,
    toneMapped: false,
  });
}

/** A decorative stellar field; all interactive map content lives in the DOM above it. */
export function GalaxyCanvas({
  zoom,
  focus,
  center,
  anchorPixels,
  lockCenter = false,
  pan = { x: 0, y: 0 },
  paused = false,
  reducedMotion = false,
  economy = false,
  className = "",
}: GalaxyCanvasProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const wakeRef = useRef<(() => void) | null>(null);
  const viewRef = useRef<ViewState>({
    zoom,
    focus,
    center,
    anchorPixels,
    lockCenter,
    pan,
    paused,
    reducedMotion,
  });

  useEffect(() => {
    viewRef.current = {
      zoom,
      focus,
      center,
      anchorPixels,
      lockCenter,
      pan,
      paused,
      reducedMotion,
    };
    wakeRef.current?.();
  }, [
    zoom,
    focus,
    center,
    anchorPixels,
    lockCenter,
    pan,
    paused,
    reducedMotion,
  ]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const motionPreference = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    );
    const mobile = window.matchMedia("(max-width: 760px)").matches;
    const lowPower =
      navigator.hardwareConcurrency > 0 && navigator.hardwareConcurrency <= 4;
    let width = Math.max(1, host.clientWidth);
    let height = Math.max(1, host.clientHeight);
    const webglCanvas = document.createElement("canvas");
    webglCanvas.setAttribute("aria-hidden", "true");
    webglCanvas.style.cssText = "display:block;width:100%;height:100%;";
    host.appendChild(webglCanvas);

    let renderer: WebGLRenderer | null = null;
    try {
      renderer = new WebGLRenderer({
        canvas: webglCanvas,
        alpha: true,
        antialias: false,
        powerPreference: "low-power",
      });
      renderer.setPixelRatio(
        Math.min(
          window.devicePixelRatio || 1,
          economy ? 1 : mobile || lowPower ? 1.35 : 1.75,
        ),
      );
      renderer.setSize(width, height, false);
      renderer.setClearColor(0x000000, 0);
      renderer.outputColorSpace = SRGBColorSpace;
    } catch {
      webglCanvas.style.display = "none";
    }

    const fallbackCanvas = document.createElement("canvas");
    fallbackCanvas.setAttribute("aria-hidden", "true");
    fallbackCanvas.style.cssText =
      "display:none;position:absolute;inset:0;width:100%;height:100%;";
    host.appendChild(fallbackCanvas);
    const fallbackContext = fallbackCanvas.getContext("2d");
    let usingFallback = renderer === null;
    let disposed = false;
    let frame = 0;
    let previousTime = 0;
    let elapsed = 0;
    let currentZoom = viewRef.current.zoom;
    const initialAnchor = viewRef.current.anchorPixels
      ? {
          x: viewRef.current.anchorPixels.x / width,
          y: viewRef.current.anchorPixels.y / height,
        }
      : (viewRef.current.center ?? {
          x: width < 700 ? 0.5 : 0.59,
          y: 0.49,
        });
    let currentX =
      (initialAnchor.x * 2 - 1 + viewRef.current.pan.x) * (width / height) * 5;
    let currentY = -(initialAnchor.y * 2 - 1 + viewRef.current.pan.y) * 5;
    let pointerX = 0;
    let pointerY = 0;
    const pointerTarget = { x: 0, y: 0 };

    const scene = new Scene();
    const camera = new OrthographicCamera(
      (-5 * width) / height,
      (5 * width) / height,
      5,
      -5,
      0.1,
      100,
    );
    camera.position.z = 20;
    const galaxy = new Group();
    galaxy.rotation.set(GALAXY_TILT, -0.1, 0);
    galaxy.scale.setScalar(currentZoom);
    scene.add(galaxy);

    const pixelRatio = renderer?.getPixelRatio() ?? 1;
    const particleCount = economy ? 12000 : mobile || lowPower ? 34000 : 57000;
    const galaxyGeometry = createGalaxyGeometry(particleCount, false);
    const cloudGeometry = createGalaxyGeometry(
      economy ? 1500 : mobile || lowPower ? 4400 : 8400,
      true,
    );
    const galaxyMaterial = createMaterial(false, pixelRatio);
    const cloudMaterial = createMaterial(true, pixelRatio);
    const starfieldGeometry = createStarfieldGeometry(
      economy ? 300 : mobile ? 650 : 1300,
      width / height,
    );
    const starfieldMaterial = createMaterial(false, pixelRatio);
    const stars = new Points(galaxyGeometry, galaxyMaterial);
    const dust = new Points(cloudGeometry, cloudMaterial);
    const background = new Points(starfieldGeometry, starfieldMaterial);
    stars.frustumCulled = false;
    dust.frustumCulled = false;
    background.frustumCulled = false;
    galaxy.add(dust, stars);
    scene.add(background);

    const fallbackRandom = seededRandom(8712);
    const fallbackParticles = Array.from(
      { length: economy ? 800 : 3400 },
      () => {
        const radius = Math.pow(fallbackRandom(), 0.71);
        const angle =
          (Math.floor(fallbackRandom() * 3) * Math.PI * 2) / 3 +
          radius * 6.1 +
          gaussian(fallbackRandom) * (0.25 + radius * 0.5);
        return {
          x: Math.cos(angle) * radius,
          y: Math.sin(angle) * radius,
          size: 0.4 + fallbackRandom() * 1.15,
          alpha: 0.1 + fallbackRandom() * 0.6,
          color: fallbackRandom() > 0.5 ? "140,111,255" : "81,163,255",
        };
      },
    );

    function drawFallback() {
      if (!fallbackContext) return;
      fallbackCanvas.style.display = "block";
      const ratio = Math.min(window.devicePixelRatio || 1, 1.5);
      if (
        fallbackCanvas.width !== Math.round(width * ratio) ||
        fallbackCanvas.height !== Math.round(height * ratio)
      ) {
        fallbackCanvas.width = Math.round(width * ratio);
        fallbackCanvas.height = Math.round(height * ratio);
      }
      fallbackContext.setTransform(ratio, 0, 0, ratio, 0, 0);
      fallbackContext.clearRect(0, 0, width, height);
      const centerX = width / 2 + (currentX * height) / 10;
      const centerY = height / 2 - (currentY * height) / 10;
      const radius = height * 0.44 * currentZoom;
      const gradient = fallbackContext.createRadialGradient(
        centerX,
        centerY,
        0,
        centerX,
        centerY,
        radius,
      );
      gradient.addColorStop(0, "rgba(83,89,230,0.035)");
      gradient.addColorStop(0.32, "rgba(91,71,210,0.11)");
      gradient.addColorStop(0.68, "rgba(35,88,211,0.045)");
      gradient.addColorStop(1, "rgba(17,30,80,0)");
      fallbackContext.fillStyle = gradient;
      fallbackContext.fillRect(0, 0, width, height);
      fallbackContext.save();
      fallbackContext.translate(centerX, centerY);
      fallbackContext.globalCompositeOperation = "lighter";
      for (const particle of fallbackParticles) {
        fallbackContext.fillStyle = `rgba(${particle.color},${particle.alpha})`;
        fallbackContext.beginPath();
        fallbackContext.arc(
          particle.x * radius * 1.12,
          particle.y * radius * 0.85 * Math.cos(GALAXY_TILT),
          particle.size,
          0,
          Math.PI * 2,
        );
        fallbackContext.fill();
      }
      fallbackContext.restore();
    }

    function scheduleFrame() {
      if (!frame && !disposed && !document.hidden)
        frame = requestAnimationFrame(animate);
    }

    function animate(timestamp: number) {
      frame = 0;
      if (disposed || document.hidden) return;
      const delta = previousTime
        ? Math.min((timestamp - previousTime) / 1000, 0.06)
        : 1 / 60;
      previousTime = timestamp;
      const view = viewRef.current;
      const quiet = view.reducedMotion || motionPreference.matches;
      const activeMotion = !view.paused && !quiet;
      if (activeMotion) elapsed += delta;
      const targetZoom = Math.max(0.4, Math.min(3.4, view.zoom));
      const anchor = view.anchorPixels
        ? { x: view.anchorPixels.x / width, y: view.anchorPixels.y / height }
        : (view.center ?? { x: width < 700 ? 0.5 : 0.59, y: 0.49 });
      const targetX =
        (anchor.x * 2 -
          1 +
          view.pan.x -
          (view.focus?.x ?? 0) * targetZoom * 0.25) *
        (width / height) *
        5;
      const targetY =
        -(
          anchor.y * 2 -
          1 +
          view.pan.y -
          (view.focus?.y ?? 0) * targetZoom * 0.25
        ) * 5;
      const easing = quiet ? 1 : 1 - Math.exp(-delta * 5.2);
      currentZoom += (targetZoom - currentZoom) * easing;
      currentX += (targetX - currentX) * (view.lockCenter ? 1 : easing);
      currentY += (targetY - currentY) * (view.lockCenter ? 1 : easing);
      pointerX += ((activeMotion ? pointerTarget.x : 0) - pointerX) * easing;
      pointerY += ((activeMotion ? pointerTarget.y : 0) - pointerY) * easing;
      galaxy.position.set(
        currentX + (view.lockCenter ? 0 : pointerX * 0.035),
        currentY - (view.lockCenter ? 0 : pointerY * 0.035),
        0,
      );
      const renderedX = String(
          0.5 + (galaxy.position.x * height) / (width * 10),
        ),
        renderedY = String(0.5 - galaxy.position.y / 10);
      if (host!.dataset.centerX !== renderedX)
        host!.dataset.centerX = renderedX;
      if (host!.dataset.centerY !== renderedY)
        host!.dataset.centerY = renderedY;
      galaxy.scale.setScalar(currentZoom);
      galaxy.rotation.x = GALAXY_TILT + pointerY * 0.017;
      galaxy.rotation.y = -0.1 + pointerX * 0.017;
      galaxyMaterial.uniforms.uTime.value = elapsed;
      cloudMaterial.uniforms.uTime.value = elapsed;
      galaxyMaterial.uniforms.uScale.value = currentZoom;
      cloudMaterial.uniforms.uScale.value = currentZoom;
      if (usingFallback) drawFallback();
      else renderer?.render(scene, camera);
      const transitioning =
        Math.abs(targetZoom - currentZoom) +
          Math.abs(targetX - currentX) +
          Math.abs(targetY - currentY) +
          (!activeMotion ? Math.abs(pointerX) + Math.abs(pointerY) : 0) >
        0.001;
      if ((activeMotion && !usingFallback) || transitioning) scheduleFrame();
    }

    function onResize() {
      width = Math.max(1, host!.clientWidth);
      height = Math.max(1, host!.clientHeight);
      camera.left = (-5 * width) / height;
      camera.right = (5 * width) / height;
      camera.updateProjectionMatrix();
      renderer?.setSize(width, height, false);
      scheduleFrame();
    }

    function onPointer(event: PointerEvent) {
      const bounds = host!.getBoundingClientRect();
      pointerTarget.x = Math.max(
        -1,
        Math.min(1, ((event.clientX - bounds.left) / bounds.width) * 2 - 1),
      );
      pointerTarget.y = Math.max(
        -1,
        Math.min(1, ((event.clientY - bounds.top) / bounds.height) * 2 - 1),
      );
    }

    function onPointerLeave() {
      pointerTarget.x = 0;
      pointerTarget.y = 0;
    }

    function onVisibility() {
      if (document.hidden) {
        cancelAnimationFrame(frame);
        frame = 0;
        previousTime = 0;
      } else scheduleFrame();
    }

    function onContextLost(event: Event) {
      event.preventDefault();
      usingFallback = true;
      webglCanvas.style.display = "none";
      scheduleFrame();
    }

    function onContextRestored() {
      usingFallback = false;
      webglCanvas.style.display = "block";
      fallbackCanvas.style.display = "none";
      scheduleFrame();
    }

    const resizeObserver = new ResizeObserver(onResize);
    resizeObserver.observe(host);
    window.addEventListener("pointermove", onPointer, { passive: true });
    document.addEventListener("pointerleave", onPointerLeave);
    document.addEventListener("visibilitychange", onVisibility);
    motionPreference.addEventListener("change", scheduleFrame);
    webglCanvas.addEventListener("webglcontextlost", onContextLost);
    webglCanvas.addEventListener("webglcontextrestored", onContextRestored);
    wakeRef.current = scheduleFrame;
    scheduleFrame();

    return () => {
      disposed = true;
      wakeRef.current = null;
      cancelAnimationFrame(frame);
      resizeObserver.disconnect();
      window.removeEventListener("pointermove", onPointer);
      document.removeEventListener("pointerleave", onPointerLeave);
      document.removeEventListener("visibilitychange", onVisibility);
      motionPreference.removeEventListener("change", scheduleFrame);
      webglCanvas.removeEventListener("webglcontextlost", onContextLost);
      webglCanvas.removeEventListener(
        "webglcontextrestored",
        onContextRestored,
      );
      galaxyGeometry.dispose();
      cloudGeometry.dispose();
      starfieldGeometry.dispose();
      galaxyMaterial.dispose();
      cloudMaterial.dispose();
      starfieldMaterial.dispose();
      renderer?.dispose();
      renderer?.forceContextLoss();
      webglCanvas.remove();
      fallbackCanvas.remove();
    };
  }, [economy]);

  return (
    <div
      ref={hostRef}
      className={`galaxy-canvas ${className}`.trim()}
      aria-hidden="true"
      data-quality={economy ? "economy" : "full"}
    />
  );
}
