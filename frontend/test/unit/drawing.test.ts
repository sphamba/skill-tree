import { expect, test } from "vitest";

import {
  canvasBox,
  drawingBox,
  exportSize,
  fullView,
  moveCanvas,
  padView,
  strokePath
} from "@/drawing";

test("a path goes smoothly from the first to the last point", () => {
  expect(strokePath([])).toBe("");
  expect(strokePath([{ x: 1, y: 2 }])).toBe("M1.0 2.0h.01");
  expect(
    strokePath([
      { x: 0, y: 0 },
      { x: 10, y: 0 },
      { x: 10, y: 10 }
    ])
  ).toBe("M0.0 0.0Q10.0 0.0 10.0 5.0L10.0 10.0");
});

test("the box contains all lines and a margin", () => {
  expect(
    drawingBox([
      [
        { x: 100, y: 50 },
        { x: 20, y: 60 }
      ],
      [{ x: 40, y: 90 }]
    ])
  ).toEqual({ x: 4, y: 34, width: 112, height: 72 });
  expect(
    drawingBox([
      [
        { x: -100, y: -50 },
        { x: -20, y: -60 }
      ]
    ])
  ).toEqual({ x: -116, y: -76, width: 112, height: 42 });
});

test.each([
  [
    { width: 300, height: 200 },
    { scale: 2, width: 600, height: 400 }
  ],
  [
    { width: 800, height: 100 },
    { scale: 1.28, width: 1024, height: 128 }
  ],
  [
    { width: 1024, height: 1000 },
    { scale: 1, width: 1024, height: 1000 }
  ],
  [
    { width: 700, height: 2048 },
    { scale: 1, width: 700, height: 2048 }
  ],
  [
    { width: 4096, height: 1000 },
    { scale: 0.5, width: 2048, height: 500 }
  ],
  [
    { width: 2 ** 17, height: 32 },
    { scale: 2 ** -6, width: 2048, height: 1 }
  ]
])("the image of %o has a maximum of 2048 pixels", (box, size) => {
  expect(exportSize(box)).toEqual(size);
});

const area = { width: 400, height: 300 };
const start = { scale: 1, x: -200, y: -150 };
const lineTo = (x: number, y: number) => [
  [
    { x: 0, y: 0 },
    { x, y }
  ]
];

test("the first view shows all of the drawing in the center, at a maximum of 100%", () => {
  expect(fullView([], area)).toEqual(start);
  expect(fullView(lineTo(-100, 100), area)).toEqual({
    scale: 1,
    x: 50,
    y: -50
  });
  expect(fullView(lineTo(6368, 100), area)).toEqual({
    scale: 0.0625,
    x: -199,
    y: -3.125
  });
});

test("the lines stay in their place on a pad that contains them", () => {
  expect(padView([], area)).toEqual(start);
  expect(padView(lineTo(400, 300), area)).toEqual(start);
  for (const strokes of [lineTo(-1, 10), lineTo(10, 301)]) {
    expect(padView(strokes, area)).toEqual(fullView(strokes, area));
  }
});

test("the canvas moves without edges and zooms from 10% to 400%", () => {
  const from = { x: 100, y: 0 };
  const far = moveCanvas(start, { from, to: { x: 9100, y: -500 } });
  expect(far).toEqual({ scale: 1, x: 8800, y: -650 });
  expect(canvasBox(far, area)).toBe("-9000 500 400 300");
  const scale = (old: number, factor: number) =>
    moveCanvas({ ...start, scale: old }, { factor, from }).scale;
  expect(scale(1, 100)).toBe(4);
  expect(scale(1, 0.001)).toBe(0.1);
  expect(moveCanvas(start, { factor: 2, from })).toEqual({
    scale: 2,
    x: -500,
    y: -300
  });
  // The view of a very large drawing does not jump to the limit.
  expect(scale(0.05, 0.9)).toBe(0.05);
  expect(scale(0.05, 1.2)).toBeCloseTo(0.06);
});
