/** The anchor follows graph geometry exactly; artwork animates inside it. */
export default function FocusBackdrop({
  nodeId,
  point,
}: {
  nodeId: string;
  point: { x: number; y: number };
}) {
  return (
    <div
      className="game-focus-field"
      aria-hidden="true"
      data-focus-node={nodeId}
    >
      <div
        className="game-focus-anchor"
        style={{ transform: `translate(${point.x}px, ${point.y}px)` }}
      >
        <div className="game-focus-art" key={nodeId}>
          <div className="game-focus-light" />
          <div className="game-focus-seal" />
          <svg
            className="game-focus-astrolabe"
            viewBox="0 0 800 800"
            fill="none"
          >
            <circle className="astrolabe-orbit" cx="400" cy="400" r="333" />
            <circle className="astrolabe-ticks" cx="400" cy="400" r="343" />
            <circle className="astrolabe-arc" cx="400" cy="400" r="365" />
            <path d="M400 18v20m0 724v20M18 400h20m724 0h20" />
            <path d="m400 50 4 7-4 7-4-7zM750 400l-7 4-7-4 7-4zM400 750l-4-7 4-7 4 7zM50 400l7-4 7 4-7 4z" />
          </svg>
        </div>
      </div>
    </div>
  );
}
