import { useStore } from "@xyflow/react";
import { useLayoutEffect, useRef, useState, type RefObject } from "react";
import type { FlowSkillNode } from "./SkillNode";
import { orbOffset } from "./map-focus-geometry";

/** Only this backdrop subscriber renders on camera changes, not the whole app. */
export default function useMapAnchor(
  nodeId: string | undefined,
  geometryKey: string,
  field: RefObject<HTMLDivElement | null>,
) {
  const root = useStore((state) => state.domNode);
  const camera = useStore<readonly number[]>(
    (state) => {
      const node = nodeId ? state.nodeLookup.get(nodeId) : undefined;
      const kind = (node?.data as FlowSkillNode["data"] | undefined)?.skill
        .kind;
      return [
        node ? 1 : 0,
        node?.internals.positionAbsolute.x ?? 0,
        node?.internals.positionAbsolute.y ?? 0,
        node?.measured.width ?? 180,
        node?.measured.height ?? 166,
        kind === "goal"
          ? 44
          : kind === "detail"
            ? 18
            : kind === "application"
              ? 29
              : 28,
        ...state.transform,
        state.width,
        state.height,
      ];
    },
    (a, b) => a.every((value, index) => value === b[index]),
  );
  const [
    exists,
    x,
    y,
    width,
    height,
    fallbackY,
    tx,
    ty,
    zoom,
    canvasWidth,
    canvasHeight,
  ] = camera;
  const [geometry, setGeometry] = useState({ x: 0, y: 0, width: 1, height: 1 });
  const offsets = useRef(new Map<string, { x: number; y: number }>());
  const [measured, setMeasured] = useState<{
    id: string;
    x: number;
    y: number;
  }>();
  useLayoutEffect(() => {
    const layer = field.current;
    if (!root || !layer) return;
    const measure = () => {
      const flow = root.getBoundingClientRect(),
        background = layer.getBoundingClientRect();
      const next = {
        x: flow.x - background.x,
        y: flow.y - background.y,
        width: background.width,
        height: background.height,
      };
      setGeometry((old) =>
        Object.keys(next).every(
          (key) =>
            old[key as keyof typeof old] === next[key as keyof typeof next],
        )
          ? old
          : next,
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(root);
    observer.observe(layer);
    window.addEventListener("resize", measure);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [root, exists, canvasWidth, canvasHeight, geometryKey, field]);
  useLayoutEffect(() => {
    if (!nodeId) return;
    const node = root?.querySelector<HTMLElement>(
      `.react-flow__node[data-id="${CSS.escape(nodeId)}"]`,
    );
    const orb = node?.querySelector<HTMLElement>(".node-orb");
    if (!node || !orb) return;
    const measure = () => {
      const next = { id: nodeId, ...orbOffset(node, orb) };
      offsets.current.set(nodeId, next);
      setMeasured((old) =>
        old?.id === next.id &&
        Math.abs(old.x - next.x) < 0.1 &&
        Math.abs(old.y - next.y) < 0.1
          ? old
          : next,
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(orb);
    observer.observe(node);
    return () => observer.disconnect();
  }, [nodeId, exists, width, height, root]);
  const offset =
    measured?.id === nodeId
      ? measured
      : nodeId
        ? offsets.current.get(nodeId)
        : undefined;
  return {
    point: exists
      ? {
          x: geometry.x + tx + (x + (offset?.x ?? width / 2)) * zoom,
          y: geometry.y + ty + (y + (offset?.y ?? fallbackY)) * zoom,
        }
      : undefined,
    width: geometry.width,
    height: geometry.height,
  };
}
