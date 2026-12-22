import { expect, test } from "vitest";

import { hueColor, linearRgb, themeHue } from "@/colors";

const luminance = ([r, g, b]: readonly number[]) =>
  0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
const parse = (hex: string) =>
  [1, 3, 5].map(index => {
    const value = Number.parseInt(hex.slice(index, index + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
const contrast = (a: readonly number[], b: readonly number[]) => {
  const [dark, light] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (light! + 0.05) / (dark! + 0.05);
};

const positions = Array.from({ length: 30 }, (_, index) => index);

test("the hues start at 0, increase by the golden angle, and do not repeat", () => {
  expect(positions.slice(0, 4).map(themeHue)).toEqual([
    0,
    expect.closeTo(137.508, 2),
    expect.closeTo(275.016, 2),
    expect.closeTo(52.523, 2)
  ]);
  const hues = positions.map(themeHue).sort((a, b) => a - b);
  const gaps = hues.map((hue, index) => (hues[index + 1] ?? 360) - hue);
  expect(Math.min(...gaps)).toBeGreaterThan(5);
});

// The surfaces of app.scss, and the text on a filled shape.
test.each([
  ["light", ["#e8ecef", "#eff3f5", "#ffffff"]],
  ["dark", ["#171217", "#231c25", "#302733", "#0e101b", "#14101a"]]
] as const)(
  "each color is in sRGB and has enough contrast in %s mode",
  (mode, others) => {
    for (const position of positions) {
      const { lightness, chroma, hue } = hueColor(themeHue(position), mode);
      const color = linearRgb(lightness, chroma, hue);
      expect(Math.min(...color)).toBeGreaterThanOrEqual(0);
      expect(Math.max(...color)).toBeLessThanOrEqual(1);
      for (const other of others) {
        expect(contrast(color, parse(other))).toBeGreaterThanOrEqual(4.5);
      }
    }
  }
);
