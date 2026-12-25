import type { Point } from "@/tree-layout";

/** The scale of a picture, and the distance of its center from the center of the screen. */
export interface View extends Point {
  scale: number;
}

export interface Size {
  width: number;
  height: number;
}

/** The points start at the center of the screen. */
export interface ViewChange {
  factor?: number;
  from: Point;
  to?: Point;
}

const MAX_ZOOM = 8;

/** The largest scale that shows the full picture. */
export const fitScale = (picture: Size, screen: Size) =>
  Math.min(screen.width / picture.width, screen.height / picture.height);

/** Sets the scale and moves the point `from` of the picture to `to`. */
export function placeView(
  { scale, x, y }: View,
  next: number,
  from: Point,
  to = from
): View {
  return {
    scale: next,
    x: to.x - ((from.x - x) * next) / scale,
    y: to.y - ((from.y - y) * next) / scale
  };
}

/**
 * Changes the scale by a factor and moves the point `from` of the picture to `to`. The
 * picture does not become smaller than the full view, and its edges do not go into the
 * screen.
 */
export function moveView(
  view: View,
  picture: Size,
  screen: Size,
  { factor = 1, from, to }: ViewChange
): View {
  const fit = fitScale(picture, screen);
  const next = Math.min(fit * MAX_ZOOM, Math.max(fit, view.scale * factor));
  const { x, y } = placeView(view, next, from, to);
  const limit = (position: number, side: "width" | "height") => {
    const most = Math.max(0, (picture[side] * next - screen[side]) / 2);
    return Math.min(most, Math.max(-most, position));
  };
  return { scale: next, x: limit(x, "width"), y: limit(y, "height") };
}

/** The middle of one or two pointers, and the distance between them. */
export function measurePointers([first, second = first]: [Point, Point?]) {
  return {
    center: { x: (first.x + second.x) / 2, y: (first.y + second.y) / 2 },
    distance: Math.hypot(first.x - second.x, first.y - second.y)
  };
}

/** Moves one of the pointers, and gives the change of the view that follows them. */
export function movePointer(
  pointers: Map<number, Point>,
  id: number,
  point: Point
): ViewChange {
  const measure = () =>
    measurePointers([...pointers.values()] as [Point, Point?]);
  const before = measure();
  pointers.set(id, point);
  const after = measure();
  return {
    factor: before.distance ? after.distance / before.distance : 1,
    from: before.center,
    to: after.center
  };
}
