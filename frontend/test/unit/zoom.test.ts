import { expect, test } from "vitest";

import { fitScale, measurePointers, moveView } from "@/zoom";

const picture = { width: 200, height: 100 };
const screen = { width: 400, height: 800 };
const full = { scale: 2, x: 0, y: 0 };
const center = { x: 0, y: 0 };

test("the full picture is on the screen first, and never smaller", () => {
  expect(fitScale(picture, screen)).toBe(2);
  expect(
    moveView(full, picture, screen, { factor: 0.1, from: { x: 50, y: 0 } })
  ).toEqual(full);
  expect(
    moveView(full, picture, screen, { factor: 100, from: center }).scale
  ).toBe(16);
});

test("the point below the fingers stays there", () => {
  const from = { x: 100, y: 0 };
  expect(moveView(full, picture, screen, { factor: 3, from })).toEqual({
    scale: 6,
    x: -200,
    y: 0
  });
});

test("the edges of the picture do not go into the screen", () => {
  const large = { scale: 6, x: 0, y: 0 };
  expect(
    moveView(large, picture, screen, { from: center, to: { x: 900, y: 50 } })
  ).toEqual({ scale: 6, x: 400, y: 0 });
});

test("two pointers have a middle and a distance", () => {
  expect(
    measurePointers([
      { x: 0, y: 0 },
      { x: 30, y: 40 }
    ])
  ).toEqual({
    center: { x: 15, y: 20 },
    distance: 50
  });
  expect(measurePointers([{ x: 3, y: 4 }]).distance).toBe(0);
});
