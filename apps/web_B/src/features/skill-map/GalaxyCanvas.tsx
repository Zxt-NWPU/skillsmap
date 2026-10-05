import { useEffect, useRef } from 'react';
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  Color,
  Group,
  Mesh,
  OrthographicCamera,
  PlaneGeometry,
  Points,
  Scene,
  ShaderMaterial,
  SRGBColorSpace,
  Vector2,
  WebGLRenderer,
} from 'three';

export interface GalaxyCanvasProps {
  zoom: number;
  focus: { x: number; y: number } | null;
  /** Screen anchor in 0–1 viewport fractions; defaults to the overview-map anchor. */
  center?: { x: number; y: number };
  /** Viewport coordinates: x rightwards, y downwards, one unit = half the viewport. */
  pan?: { x: number; y: number };
  paused?: boolean;
  reducedMotion?: boolean;
  /** A brief camera orbit accompanying entry into a skill, rather than continuous rotation. */
  travelling?: boolean;
  className?: string;
}

interface ViewState {
  zoom: number;
  focus: { x: number; y: number } | null;
  center: { x: number; y: number } | undefined;
  pan: { x: number; y: number };
  paused: boolean;
  reducedMotion: boolean;
  travelling: boolean;
}

const DISC_TILT = Math.PI * 0.18;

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
  uniform vec2 uPointer;
  uniform float uBlackHole;
  varying vec3 vColor;
  varying float vOpacity;
  varying float vPhase;

  void main() {
    vec3 p = position;
    float angle = uTime * (0.004 + (1.0 - aRadius) * 0.009);
    float c = cos(angle);
    float s = sin(angle);
    p.xy = mat2(c, -s, s, c) * p.xy;
    p.z += sin(uTime * 0.11 + aPhase) * 0.028;
    vec4 worldPosition = modelMatrix * vec4(p, 1.0);
    vec2 offset = worldPosition.xy - uPointer;
    float distanceToHole = length(offset);
    vec2 direction = offset / max(distanceToHole, 0.0001);
    float lens = exp(-distanceToHole * distanceToHole * 1.65) * uBlackHole;
    // Stable, bounded displacement: no per-particle integration or accumulating drift.
    vec2 tangent = vec2(-direction.y, direction.x);
    worldPosition.xy += (-direction * 0.18 + tangent * 0.22) * lens;
    gl_Position = projectionMatrix * viewMatrix * worldPosition;
    gl_PointSize = aSize * uPixelRatio * mix(1.0, sqrt(uScale), 0.55);
    float rimDistance = (distanceToHole - 0.36) * 8.0;
    float rim = exp(-rimDistance * rimDistance) * uBlackHole;
    vColor = aColor + vec3(0.05, 0.27, 0.4) * rim;
    vOpacity = aOpacity;
    vPhase = aPhase;
  }
`;

const holeVertexShader = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const holeFragmentShader = /* glsl */ `
  uniform float uStrength;
  varying vec2 vUv;
  void main() {
    vec2 p = vUv * 2.0 - 1.0;
    float radius = length(p);
    float aperture = 1.0 - smoothstep(0.31, 0.44, radius);
    float ringDistance = (radius - 0.48) * 52.0;
    float haloDistance = (radius - 0.48) * 9.0;
    float ring = exp(-ringDistance * ringDistance);
    float halo = exp(-haloDistance * haloDistance);
    float sweep = 0.56 + 0.44 * (p.y * cos(0.7) + p.x * sin(0.7)) / max(radius, 0.0001);
    vec3 cyan = vec3(0.3, 0.82, 1.0);
    vec3 violet = vec3(0.44, 0.3, 0.93);
    vec3 color = mix(violet, cyan, sweep) * (ring * 0.88 + halo * 0.2);
    float alpha = max(aperture * 0.96, ring * 0.67 + halo * 0.11) * uStrength;
    if (alpha < 0.002) discard;
    gl_FragColor = vec4(color, alpha);
    #include <colorspace_fragment>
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
  return Math.sqrt(-2 * Math.log(Math.max(0.00001, random()))) * Math.cos(random() * Math.PI * 2);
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
  const cobalt = new Color('#497cff');
  const violet = new Color('#a067ff');
  const cyan = new Color('#64cffe');
  const blue = new Color('#4665d4');
  const color = new Color();

  for (let index = 0; index < count; index += 1) {
    // Broad arms, detached wisps, and a hollowed centre retain visible negative space.
    const halo = random() > 0.83;
    const normalizedRadius = Math.pow(random(), halo ? 0.52 : 0.73);
    const distance = 0.14 + normalizedRadius * 4.45;
    const arm = Math.floor(random() * 3);
    const spread = halo ? 1.65 : 0.22 + normalizedRadius * 0.43;
    const angle = (arm * Math.PI * 2) / 3 + distance * 1.35 + gaussian(random) * spread;
    const scatter = gaussian(random) * (0.035 + normalizedRadius * 0.16);
    position[index * 3] = Math.cos(angle) * (distance + scatter) * 1.12;
    position[index * 3 + 1] = Math.sin(angle) * (distance + scatter) * 0.89;
    position[index * 3 + 2] = gaussian(random) * (0.09 + normalizedRadius * 0.17);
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
    opacity[index] = (dust ? 0.025 + random() * 0.052 : 0.24 + random() * 0.55) * edgeFade * coreFade;
    size[index] = dust ? 14 + random() * 36 : 0.7 + Math.pow(random(), 3.1) * 3.6;
    if (!dust && random() > 0.991) {
      size[index] = 5 + random() * 5;
      opacity[index] *= 0.74;
    }
  }

  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(position, 3));
  geometry.setAttribute('aColor', new BufferAttribute(colors, 3));
  geometry.setAttribute('aSize', new BufferAttribute(size, 1));
  geometry.setAttribute('aRadius', new BufferAttribute(radius, 1));
  geometry.setAttribute('aPhase', new BufferAttribute(phase, 1));
  geometry.setAttribute('aOpacity', new BufferAttribute(opacity, 1));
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
  const color = new Color('#a9c4ed');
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
  geometry.setAttribute('position', new BufferAttribute(positions, 3));
  geometry.setAttribute('aColor', new BufferAttribute(colors, 3));
  geometry.setAttribute('aSize', new BufferAttribute(sizes, 1));
  geometry.setAttribute('aRadius', new BufferAttribute(radii, 1));
  geometry.setAttribute('aPhase', new BufferAttribute(phases, 1));
  geometry.setAttribute('aOpacity', new BufferAttribute(opacities, 1));
  return geometry;
}

function createMaterial(dust: boolean, pixelRatio: number) {
  return new ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uPixelRatio: { value: pixelRatio },
      uScale: { value: 1 },
      uDust: { value: dust ? 1 : 0 },
      uPointer: { value: new Vector2() },
      uBlackHole: { value: 0 },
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
  pan = { x: 0, y: 0 },
  paused = false,
  reducedMotion = false,
  travelling = false,
  className = '',
}: GalaxyCanvasProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const wakeRef = useRef<(() => void) | null>(null);
  const viewRef = useRef<ViewState>({ zoom, focus, center, pan, paused, reducedMotion, travelling });

  useEffect(() => {
    viewRef.current = { zoom, focus, center, pan, paused, reducedMotion, travelling };
    wakeRef.current?.();
  }, [zoom, focus, center, pan, paused, reducedMotion, travelling]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)');
    const finePointer = window.matchMedia('(hover: hover) and (pointer: fine)');
    const mobile = window.matchMedia('(max-width: 760px)').matches;
    const lowPower = navigator.hardwareConcurrency > 0 && navigator.hardwareConcurrency <= 4;
    let width = Math.max(1, host.clientWidth);
    let height = Math.max(1, host.clientHeight);
    const webglCanvas = document.createElement('canvas');
    webglCanvas.setAttribute('aria-hidden', 'true');
    webglCanvas.style.cssText = 'display:block;width:100%;height:100%;';
    host.appendChild(webglCanvas);

    let renderer: WebGLRenderer | null = null;
    try {
      renderer = new WebGLRenderer({ canvas: webglCanvas, alpha: true, antialias: false, powerPreference: 'low-power' });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, mobile || lowPower ? 1.35 : 1.75));
      renderer.setSize(width, height, false);
      renderer.setClearColor(0x000000, 0);
      renderer.outputColorSpace = SRGBColorSpace;
    } catch {
      webglCanvas.style.display = 'none';
    }

    const fallbackCanvas = document.createElement('canvas');
    fallbackCanvas.setAttribute('aria-hidden', 'true');
    fallbackCanvas.style.cssText = 'display:none;position:absolute;inset:0;width:100%;height:100%;';
    host.appendChild(fallbackCanvas);
    const fallbackContext = fallbackCanvas.getContext('2d');
    let usingFallback = renderer === null;
    let disposed = false;
    let frame = 0;
    let previousTime = 0;
    let elapsed = 0;
    let currentZoom = viewRef.current.zoom;
    const initialAnchor = viewRef.current.center ?? { x: width < 700 ? 0.5 : 0.59, y: 0.49 };
    let currentX = (initialAnchor.x * 2 - 1 + viewRef.current.pan.x) * (width / height) * 5;
    let currentY = -(initialAnchor.y * 2 - 1 + viewRef.current.pan.y) * 5;
    let pointerX = 0;
    let pointerY = 0;
    let pointerPresent = false;
    let holeStrength = 0;
    let travelAmount = 0;
    const pointerTarget = { x: 0, y: 0 };

    const scene = new Scene();
    const camera = new OrthographicCamera(-5 * width / height, 5 * width / height, 5, -5, 0.1, 100);
    camera.position.z = 20;
    const galaxy = new Group();
    galaxy.rotation.set(DISC_TILT, -0.1, 0);
    galaxy.scale.setScalar(currentZoom);
    scene.add(galaxy);

    const pixelRatio = renderer?.getPixelRatio() ?? 1;
    const particleCount = mobile || lowPower ? 34000 : 57000;
    const galaxyGeometry = createGalaxyGeometry(particleCount, false);
    const cloudGeometry = createGalaxyGeometry(mobile || lowPower ? 4400 : 8400, true);
    const galaxyMaterial = createMaterial(false, pixelRatio);
    const cloudMaterial = createMaterial(true, pixelRatio);
    const starfieldGeometry = createStarfieldGeometry(mobile ? 650 : 1300, width / height);
    const starfieldMaterial = createMaterial(false, pixelRatio);
    const pointerMaterials = [galaxyMaterial, cloudMaterial, starfieldMaterial];
    const stars = new Points(galaxyGeometry, galaxyMaterial);
    const dust = new Points(cloudGeometry, cloudMaterial);
    const background = new Points(starfieldGeometry, starfieldMaterial);
    stars.frustumCulled = false;
    dust.frustumCulled = false;
    background.frustumCulled = false;
    galaxy.add(dust, stars);
    scene.add(background);

    const holeGeometry = new PlaneGeometry(1.4, 1.4);
    const holeMaterial = new ShaderMaterial({
      uniforms: { uStrength: { value: 0 } },
      vertexShader: holeVertexShader,
      fragmentShader: holeFragmentShader,
      transparent: true,
      depthWrite: false,
      depthTest: false,
      toneMapped: false,
    });
    const hole = new Mesh(holeGeometry, holeMaterial);
    hole.position.z = 8;
    hole.renderOrder = 10;
    hole.frustumCulled = false;
    scene.add(hole);

    const fallbackRandom = seededRandom(8712);
    const fallbackParticles = Array.from({ length: 3400 }, () => {
      const radius = Math.pow(fallbackRandom(), 0.71);
      const angle = Math.floor(fallbackRandom() * 3) * Math.PI * 2 / 3 + radius * 6.1 + gaussian(fallbackRandom) * (0.25 + radius * 0.5);
      return {
        x: Math.cos(angle) * radius,
        y: Math.sin(angle) * radius,
        size: 0.4 + fallbackRandom() * 1.15,
        alpha: 0.1 + fallbackRandom() * 0.6,
        color: fallbackRandom() > 0.5 ? '140,111,255' : '81,163,255',
      };
    });

    function drawFallback() {
      if (!fallbackContext) return;
      fallbackCanvas.style.display = 'block';
      const ratio = Math.min(window.devicePixelRatio || 1, 1.5);
      if (fallbackCanvas.width !== Math.round(width * ratio) || fallbackCanvas.height !== Math.round(height * ratio)) {
        fallbackCanvas.width = Math.round(width * ratio);
        fallbackCanvas.height = Math.round(height * ratio);
      }
      fallbackContext.setTransform(ratio, 0, 0, ratio, 0, 0);
      fallbackContext.clearRect(0, 0, width, height);
      const centerX = width / 2 + currentX * height / 10;
      const centerY = height / 2 - currentY * height / 10;
      const radius = height * 0.44 * currentZoom;
      const gradient = fallbackContext.createRadialGradient(centerX, centerY, 0, centerX, centerY, radius);
      gradient.addColorStop(0, 'rgba(83,89,230,0.035)');
      gradient.addColorStop(0.32, 'rgba(91,71,210,0.11)');
      gradient.addColorStop(0.68, 'rgba(35,88,211,0.045)');
      gradient.addColorStop(1, 'rgba(17,30,80,0)');
      fallbackContext.fillStyle = gradient;
      fallbackContext.fillRect(0, 0, width, height);
      fallbackContext.save();
      fallbackContext.translate(centerX, centerY);
      fallbackContext.rotate(-travelAmount * 0.09);
      fallbackContext.globalCompositeOperation = 'lighter';
      for (const particle of fallbackParticles) {
        fallbackContext.fillStyle = `rgba(${particle.color},${particle.alpha})`;
        fallbackContext.beginPath();
        fallbackContext.arc(particle.x * radius * 1.12, particle.y * radius * 0.85 * Math.cos(DISC_TILT), particle.size, 0, Math.PI * 2);
        fallbackContext.fill();
      }
      fallbackContext.restore();
    }

    function scheduleFrame() {
      if (!frame && !disposed && !document.hidden) frame = requestAnimationFrame(animate);
    }

    function animate(timestamp: number) {
      frame = 0;
      if (disposed || document.hidden) return;
      const delta = previousTime ? Math.min((timestamp - previousTime) / 1000, 0.06) : 1 / 60;
      previousTime = timestamp;
      const view = viewRef.current;
      const quiet = view.reducedMotion || motionPreference.matches;
      const activeMotion = !view.paused && !quiet;
      if (activeMotion) elapsed += delta;
      const targetZoom = Math.max(0.4, Math.min(3.4, view.zoom));
      const anchor = view.center ?? { x: width < 700 ? 0.5 : 0.59, y: 0.49 };
      const targetX = (anchor.x * 2 - 1 + view.pan.x - (view.focus?.x ?? 0) * targetZoom * 0.25) * (width / height) * 5;
      const targetY = -(anchor.y * 2 - 1 + view.pan.y - (view.focus?.y ?? 0) * targetZoom * 0.25) * 5;
      const easing = quiet ? 1 : 1 - Math.exp(-delta * (view.travelling ? 3.7 : 5.2));
      currentZoom += (targetZoom - currentZoom) * easing;
      currentX += (targetX - currentX) * easing;
      currentY += (targetY - currentY) * easing;
      const cursorEnabled = activeMotion && finePointer.matches && pointerPresent && !usingFallback;
      pointerX += ((cursorEnabled ? pointerTarget.x : 0) - pointerX) * easing;
      pointerY += ((cursorEnabled ? pointerTarget.y : 0) - pointerY) * easing;
      holeStrength += ((cursorEnabled ? 1 : 0) - holeStrength) * (quiet ? 1 : 1 - Math.exp(-delta * 8));
      const targetTravel = activeMotion && view.travelling ? 1 : 0;
      travelAmount += (targetTravel - travelAmount) * (quiet ? 1 : 1 - Math.exp(-delta * 5));
      galaxy.position.set(currentX + pointerX * 0.035, currentY - pointerY * 0.035, 0);
      galaxy.scale.setScalar(currentZoom);
      galaxy.rotation.x = DISC_TILT + pointerY * 0.017 - travelAmount * 0.055;
      galaxy.rotation.y = -0.1 + pointerX * 0.017;
      galaxy.rotation.z = -travelAmount * 0.09;
      galaxyMaterial.uniforms.uTime.value = elapsed;
      cloudMaterial.uniforms.uTime.value = elapsed;
      galaxyMaterial.uniforms.uScale.value = currentZoom;
      cloudMaterial.uniforms.uScale.value = currentZoom;
      const holeX = pointerX * width / height * 5;
      const holeY = -pointerY * 5;
      for (const material of pointerMaterials) {
        material.uniforms.uPointer.value.set(holeX, holeY);
        material.uniforms.uBlackHole.value = holeStrength;
      }
      hole.position.set(holeX, holeY, 8);
      holeMaterial.uniforms.uStrength.value = holeStrength;
      hole.visible = holeStrength > 0.002;
      if (usingFallback) drawFallback();
      else renderer?.render(scene, camera);
      const transitioning = Math.abs(targetZoom - currentZoom) + Math.abs(targetX - currentX) + Math.abs(targetY - currentY)
        + Math.abs(targetTravel - travelAmount) + (!activeMotion ? Math.abs(pointerX) + Math.abs(pointerY) + holeStrength : 0) > 0.001;
      if ((activeMotion && !usingFallback) || transitioning) scheduleFrame();
    }

    function onResize() {
      width = Math.max(1, host!.clientWidth);
      height = Math.max(1, host!.clientHeight);
      camera.left = -5 * width / height;
      camera.right = 5 * width / height;
      camera.updateProjectionMatrix();
      renderer?.setSize(width, height, false);
      scheduleFrame();
    }

    function onPointer(event: PointerEvent) {
      if (event.pointerType !== 'mouse' || !finePointer.matches) return;
      const bounds = host!.getBoundingClientRect();
      pointerPresent = event.clientX >= bounds.left && event.clientX <= bounds.right
        && event.clientY >= bounds.top && event.clientY <= bounds.bottom;
      pointerTarget.x = Math.max(-1, Math.min(1, (event.clientX - bounds.left) / bounds.width * 2 - 1));
      pointerTarget.y = Math.max(-1, Math.min(1, (event.clientY - bounds.top) / bounds.height * 2 - 1));
    }

    function onPointerLeave() {
      pointerTarget.x = 0;
      pointerTarget.y = 0;
      pointerPresent = false;
      scheduleFrame();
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
      webglCanvas.style.display = 'none';
      scheduleFrame();
    }

    function onContextRestored() {
      usingFallback = false;
      webglCanvas.style.display = 'block';
      fallbackCanvas.style.display = 'none';
      scheduleFrame();
    }

    const resizeObserver = new ResizeObserver(onResize);
    resizeObserver.observe(host);
    window.addEventListener('pointermove', onPointer, { passive: true });
    window.addEventListener('blur', onPointerLeave);
    document.addEventListener('pointerleave', onPointerLeave);
    document.addEventListener('visibilitychange', onVisibility);
    motionPreference.addEventListener('change', scheduleFrame);
    finePointer.addEventListener('change', scheduleFrame);
    webglCanvas.addEventListener('webglcontextlost', onContextLost);
    webglCanvas.addEventListener('webglcontextrestored', onContextRestored);
    wakeRef.current = scheduleFrame;
    scheduleFrame();

    return () => {
      disposed = true;
      wakeRef.current = null;
      cancelAnimationFrame(frame);
      resizeObserver.disconnect();
      window.removeEventListener('pointermove', onPointer);
      window.removeEventListener('blur', onPointerLeave);
      document.removeEventListener('pointerleave', onPointerLeave);
      document.removeEventListener('visibilitychange', onVisibility);
      motionPreference.removeEventListener('change', scheduleFrame);
      finePointer.removeEventListener('change', scheduleFrame);
      webglCanvas.removeEventListener('webglcontextlost', onContextLost);
      webglCanvas.removeEventListener('webglcontextrestored', onContextRestored);
      galaxyGeometry.dispose();
      cloudGeometry.dispose();
      starfieldGeometry.dispose();
      galaxyMaterial.dispose();
      cloudMaterial.dispose();
      starfieldMaterial.dispose();
      holeGeometry.dispose();
      holeMaterial.dispose();
      renderer?.dispose();
      renderer?.forceContextLoss();
      webglCanvas.remove();
      fallbackCanvas.remove();
    };
  }, []);

  return <div ref={hostRef} className={`galaxy-canvas ${className}`.trim()} aria-hidden="true" />;
}
