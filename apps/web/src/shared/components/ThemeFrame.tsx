import { createFrameOctagonClip } from "@arwes/frames";

// Vanilla Arwes needs no React 18 adapter. These frames decorate panels, never nodes.
const clipPath = createFrameOctagonClip({ squareSize: 16 });
const innerClip = createFrameOctagonClip({ squareSize: 15 });
export default function ThemeFrame() {
  return (
    <span className="theme-frame" aria-hidden="true" style={{ clipPath }}>
      <span style={{ clipPath: innerClip }} />
    </span>
  );
}
