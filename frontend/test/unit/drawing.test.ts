import { expect, test } from "vitest";

import { drawingBox, exportSize, strokePath } from "@/drawing";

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
});

test.each([
  [
    { width: 300, height: 200 },
    { scale: 2, width: 600, height: 400 }
  ],
  [
    { width: 4096, height: 1000 },
    { scale: 0.25, width: 1024, height: 250 }
  ],
  [
    { width: 33.3, height: 3000 },
    { scale: 1024 / 3000, width: 11, height: 1024 }
  ]
])("the image of %o has a maximum of 1024 pixels", (box, size) => {
  expect(exportSize(box)).toEqual(size);
});
