import { BaseEdge, getBezierPath, type EdgeProps } from "@xyflow/react";
export default function LuminousEdge(props: EdgeProps) {
  const [path, labelX, labelY] = getBezierPath({...props, curvature: 0.12});
  return (
    <>
      <BaseEdge
        id={props.id}
        path={path}
        style={props.style}
        className={[props.data?.active ? "edge-focused" : "", props.data?.arrival && props.data?.motion !== false ? "edge-arriving" : ""].filter(Boolean).join(" ") || undefined}
        markerEnd={props.markerEnd}
        label={props.label}
        labelX={labelX}
        labelY={labelY}
        labelStyle={props.labelStyle}
        labelBgStyle={props.labelBgStyle}
        labelBgPadding={props.labelBgPadding}
        labelBgBorderRadius={props.labelBgBorderRadius}
      />
      {props.data?.active && props.data?.motion !== false && (
        <g className="path-glimmer" aria-hidden="true">
          <circle
            r="6"
            fill={props.style?.stroke ?? "var(--theme-accent)"}
            opacity=".3"
          >
            <animateMotion dur="3.8s" repeatCount="indefinite" path={path} />
          </circle>
          <circle r="2.3" fill="var(--theme-heading)">
            <animateMotion dur="3.8s" repeatCount="indefinite" path={path} />
          </circle>
        </g>
      )}
    </>
  );
}
