export interface Point {
  x: number;
  y: number;
}
export type Stroke = Point[];

export const LINE_WIDTH = 3;
const MARGIN = 16;
/** The API accepts a maximum of 1024 pixels for each side. */
const MAX_SIDE = 1024;
const EXPORT_SCALE = 2;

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
  let [left, top, right, bottom] = [Infinity, Infinity, 0, 0];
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

export function exportSize({
  width,
  height
}: {
  width: number;
  height: number;
}) {
  const scale = Math.min(EXPORT_SCALE, MAX_SIDE / Math.max(width, height));
  return {
    scale,
    width: Math.floor(width * scale),
    height: Math.floor(height * scale)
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
