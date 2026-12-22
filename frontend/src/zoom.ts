import type { Point } from "@/tree-layout";

/** The scale of a picture, and the distance of its center from the center of the screen. */
export interface View extends Point {
  scale: number;
}

export interface Size {
  width: number;
  height: number;
}

const MAX_ZOOM = 8;

/** The largest scale that shows the full picture. */
export const fitScale = (picture: Size, screen: Size) =>
  Math.min(screen.width / picture.width, screen.height / picture.height);

/**
 * Changes the scale by a factor and moves the point `from` of the picture to `to`. The
 * points start at the center of the screen. The picture does not become smaller than the
 * full view, and its edges do not go into the screen.
 */
export function moveView(
  { scale, x, y }: View,
  picture: Size,
  screen: Size,
  { factor = 1, from, to = from }: { factor?: number; from: Point; to?: Point }
): View {
  const fit = fitScale(picture, screen);
  const next = Math.min(fit * MAX_ZOOM, Math.max(fit, scale * factor));
  const place = (
    old: number,
    start: number,
    end: number,
    side: "width" | "height"
  ) => {
    const limit = Math.max(0, (picture[side] * next - screen[side]) / 2);
    const position = end - ((start - old) * next) / scale;
    return Math.min(limit, Math.max(-limit, position));
  };
  return {
    scale: next,
    x: place(x, from.x, to.x, "width"),
    y: place(y, from.y, to.y, "height")
  };
}

/** The middle of one or two pointers, and the distance between them. */
export function measurePointers([first, second = first]: [Point, Point?]) {
  return {
    center: { x: (first.x + second.x) / 2, y: (first.y + second.y) / 2 },
    distance: Math.hypot(first.x - second.x, first.y - second.y)
  };
}
