import {
  fitScale,
  placeView,
  type Size,
  type View,
  type ViewChange
} from "./zoom";

export interface Point {
  x: number;
  y: number;
}
export type Stroke = Point[];

export const LINE_WIDTH = 3;
const MARGIN = 16;
/** The API accepts a maximum of 2048 pixels for each side. */
const MAX_SIDE = 2048;
/** An image is enlarged only up to this side. */
const ENLARGED_SIDE = 1024;
const EXPORT_SCALE = 2;
const MIN_ZOOM = 0.1;
const MAX_ZOOM = 4;
const GRID = 24;

const at = ({ x, y }: Point) => `${x.toFixed(1)} ${y.toFixed(1)}`;

/** The SVG path of a smooth line through the points. */
export function strokePath(stroke: Stroke): string {
  const [first, ...others] = stroke;
  if (!first) return "";
  const last = others.pop();
  // A line without a length is not visible.
  if (!last) return `M${at(first)}h.01`;
  const curves = others.map((point, index) => {
    const next = others[index + 1] ?? last;
    const middle = { x: (point.x + next.x) / 2, y: (point.y + next.y) / 2 };
    return `Q${at(point)} ${at(middle)}`;
  });
  return `M${at(first)}${curves.join("")}L${at(last)}`;
}

/** The part of the canvas that contains the lines, with a margin. */
export function drawingBox(strokes: Stroke[]) {
  let [left, top, right, bottom] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const { x, y } of strokes.flat()) {
    left = Math.min(left, x);
    top = Math.min(top, y);
    right = Math.max(right, x);
    bottom = Math.max(bottom, y);
  }
  return {
    x: left - MARGIN,
    y: top - MARGIN,
    width: right - left + 2 * MARGIN,
    height: bottom - top + 2 * MARGIN
  };
}

/** The view at 100%, with the start of the canvas in the corner. */
const startView = ({ width, height }: Size): View => ({
  scale: 1,
  x: -width / 2,
  y: -height / 2
});

/** All of the drawing in the center, at a maximum of 100%. */
export function fullView(strokes: Stroke[], area: Size): View {
  if (!strokes.length) return startView(area);
  const box = drawingBox(strokes);
  const scale = Math.min(1, fitScale(box, area));
  return {
    scale,
    x: -(box.x + box.width / 2) * scale,
    y: -(box.y + box.height / 2) * scale
  };
}

/** All of the drawing. The lines stay in their place if they are in the area. */
export function padView(strokes: Stroke[], area: Size): View {
  const isInside = strokes
    .flat()
    .every(
      ({ x, y }) => x >= 0 && y >= 0 && x <= area.width && y <= area.height
    );
  return isInside ? startView(area) : fullView(strokes, area);
}

/** Pans and zooms without edges. The view of a large drawing can start below the limit. */
export function moveCanvas(
  view: View,
  { factor = 1, from, to }: ViewChange
): View {
  const scale = Math.max(
    Math.min(MIN_ZOOM, view.scale),
    Math.min(MAX_ZOOM, view.scale * factor)
  );
  return placeView(view, scale, from, to);
}

/** The part of the canvas that the area shows. */
export const canvasBox = ({ scale, x, y }: View, { width, height }: Size) =>
  [-width / 2 - x, -height / 2 - y, width, height]
    .map(value => value / scale)
    .join(" ");

/** The CSS background of the grid. In a small view, it has fewer lines. */
export function gridStyle({ scale, x, y }: View, { width, height }: Size) {
  const step = GRID * scale * 2 ** Math.max(0, Math.ceil(-Math.log2(scale)));
  return {
    backgroundPosition: `${width / 2 + x}px ${height / 2 + y}px`,
    backgroundSize: `${step}px ${step}px`
  };
}

export function exportSize({ width, height }: Size) {
  const side = Math.max(width, height);
  const scale = Math.min(
    EXPORT_SCALE,
    Math.max(1, ENLARGED_SIDE / side),
    MAX_SIDE / side
  );
  return {
    scale,
    width: Math.max(1, Math.floor(width * scale)),
    height: Math.max(1, Math.floor(height * scale))
  };
}

/**
 * A WebP image in base64 with dark lines on a transparent background, for the API.
 * A browser that cannot write WebP, such as Safari, gives a PNG image.
 */
export function drawingImage(strokes: Stroke[]): string {
  const box = drawingBox(strokes);
  const { scale, width, height } = exportSize(box);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d")!;
  context.scale(scale, scale);
  context.translate(-box.x, -box.y);
  context.lineWidth = LINE_WIDTH;
  context.lineCap = context.lineJoin = "round";
  context.strokeStyle = "#000";
  for (const stroke of strokes) {
    context.stroke(new Path2D(strokePath(stroke)));
  }
  return canvas.toDataURL("image/webp", 1).split(",")[1]!;
}
