import { expect, test } from "vitest";

import { conceptBox, measureText } from "@/tree";
import { layoutTree, type LayoutTheme, type Point } from "@/tree-layout";

import { sampleTree } from "../sample-tree";

const textSize = { widths: [116, 170], character: 8.2, line: 19 };
const options = { maxWidth: 420, trunk: 130 };

const layoutOf = (concepts: number, themes: number, maxWidth = 420) => {
  const tree = sampleTree(concepts, themes);
  const input: LayoutTheme[] = tree.themes.map(({ id }) => ({
    box: { left: 10, right: 160, up: 40, down: 40 },
    concepts: tree.concepts
      .filter(({ theme_id }) => theme_id === id)
      .map(concept => ({
        id: concept.id,
        radius: 28,
        box: conceptBox(28, measureText(concept.title, textSize)),
        requires: [...concept.parent_ids, ...concept.prerequisite_ids]
      }))
  }));
  return { input, layout: layoutTree(input, { ...options, maxWidth }) };
};

test("a line to another theme starts at its source, or is reversed", () => {
  const { layout } = layoutOf(80, 5);
  const lines = layout.lines.filter(({ kind }) => kind === "prerequisite");
  expect(new Set(lines.map(({ reversed }) => reversed)).size).toBe(2);
  for (const { from, to, path, reversed } of lines) {
    const start = layout.concepts.get(reversed ? to : from!)!;
    const [x, y] = path.slice(1).split(/[ VC]/).map(Number);
    expect(Math.hypot(x! - start.x, y! - start.y)).toBeCloseTo(28);
  }
});

/** Points on a path of M, V, L and C commands. */
function pointsOf(path: string): Point[] {
  const points: Point[] = [];
  let [x, y] = [0, 0];
  for (const [, command, text] of path.matchAll(/([MVLC])([^MVLC]*)/g)) {
    const values = text!.split(" ").map(Number);
    const [x1, y1] = [x, y];
    if (command === "C") {
      const [ax, ay, bx, by, cx, cy] = values as [
        number,
        number,
        number,
        number,
        number,
        number
      ];
      for (let t = 0.05; t < 1; t += 0.05) {
        const at = (p: number, a: number, b: number, q: number) =>
          p * (1 - t) ** 3 +
          3 * a * t * (1 - t) ** 2 +
          3 * b * t ** 2 * (1 - t) +
          q * t ** 3;
        points.push({ x: at(x1, ax, bx, cx), y: at(y1, ay, by, cy) });
      }
      [x, y] = [cx, cy];
    } else {
      if (command === "V") y = values[0]!;
      else [x, y] = values as [number, number];
      for (let t = 0; command !== "M" && t < 1; t += 0.05) {
        points.push({ x: x1 + (x - x1) * t, y: y1 + (y - y1) * t });
      }
    }
    points.push({ x, y });
  }
  return points;
}

test.each([
  [18, 5, 420],
  [60, 8, 420],
  [200, 12, 420],
  [200, 12, 344],
  [40, 1, 344]
])(
  "%i concepts in %i themes have no overlaps",
  (concepts, themes, maxWidth) => {
    const { input, layout } = layoutOf(concepts, themes, maxWidth);
    const boxes = [
      ...input.map(({ box }, index) => ({
        ids: [] as unknown[],
        box,
        ...layout.themes[index]!
      })),
      ...input
        .flatMap(theme => theme.concepts)
        .map(({ id, box }) => ({
          ids: [id] as unknown[],
          box,
          ...layout.concepts.get(id)!
        }))
    ];
    expect(boxes).toHaveLength(concepts + themes);

    for (const [index, a] of boxes.entries()) {
      expect(a.x - a.box.left).toBeGreaterThanOrEqual(0);
      expect(a.x + a.box.right).toBeLessThanOrEqual(layout.width);
      expect(a.y + a.box.down).toBeLessThanOrEqual(layout.height);
      const overlaps = boxes
        .slice(index + 1)
        .filter(
          b =>
            a.x - a.box.left < b.x + b.box.right &&
            b.x - b.box.left < a.x + a.box.right &&
            a.y - a.box.up < b.y + b.box.down &&
            b.y - b.box.up < a.y + a.box.down
        );
      expect(overlaps).toEqual([]);
    }

    for (const { from, to, path } of layout.lines) {
      const others = boxes.filter(
        ({ ids }) => ids.length && !ids.includes(from) && !ids.includes(to)
      );
      const hits = pointsOf(path).flatMap(({ x, y }) =>
        others.filter(
          b =>
            x > b.x - b.box.left &&
            x < b.x + b.box.right &&
            y > b.y - b.box.up &&
            y < b.y + b.box.down
        )
      );
      expect(hits).toEqual([]);
    }
  }
);

test("the parents are above their children, also across many rows", () => {
  const { layout } = layoutOf(200, 12);
  const parents = layout.lines.filter(
    ({ kind, from }) => kind === "parent" && from !== undefined
  );
  expect(parents.length).toBeGreaterThan(100);
  for (const { from, to } of parents) {
    expect(layout.concepts.get(from!)!.y).toBeLessThan(
      layout.concepts.get(to)!.y
    );
  }
});

/** The radius of the circle through three points. */
function radius(a: Point, b: Point, c: Point) {
  const [ab, bc, ca] = [
    Math.hypot(a.x - b.x, a.y - b.y),
    Math.hypot(b.x - c.x, b.y - c.y),
    Math.hypot(c.x - a.x, c.y - a.y)
  ];
  const area = (b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y);
  return Math.abs(area) < 0.01 ? Infinity : (ab * bc * ca) / 2 / Math.abs(area);
}

test("the corners stay round, also between concepts that are far apart", () => {
  const box = { left: 40, right: 140, up: 40, down: 40 };
  const concept = { radius: 28, box };
  const theme = (root: string) => ({
    box,
    concepts: [
      { ...concept, id: root, requires: [] },
      ...[1, 2, 3, 4].map(id => ({
        ...concept,
        id: `${root}${id}`,
        requires: [root]
      }))
    ]
  });
  const { lines, themes, concepts } = layoutTree([theme("a"), theme("b")], {
    maxWidth: 900,
    trunk: 130
  });
  const distances = lines.map(({ from, to }) =>
    from ? Math.abs(concepts.get(from)!.x - concepts.get(to)!.x) : 0
  );
  expect(Math.max(...distances)).toBeGreaterThan(250);
  for (const { path } of [...lines, ...themes]) {
    const points = pointsOf(path).filter(
      ({ x, y }, index, all) =>
        !index || Math.hypot(x - all[index - 1]!.x, y - all[index - 1]!.y) > 0.5
    );
    const radii = points
      .slice(2)
      .map((point, index) => radius(points[index]!, points[index + 1]!, point));
    expect(Math.min(...radii)).toBeGreaterThan(20);
  }
});

test("a row is not wider than the maximum", () => {
  const children = Array.from({ length: 9 }, (_, index) => ({
    id: `child ${index}`,
    radius: 24,
    box: { left: 30, right: 130, up: 30, down: 30 },
    requires: ["root"]
  }));
  const root = { ...children[0]!, id: "root", requires: [] };
  const box = { left: 10, right: 100, up: 30, down: 30 };
  const { width, concepts } = layoutTree(
    [{ box, concepts: [root, ...children] }],
    { maxWidth: 344, trunk: 60 }
  );
  expect(width).toBeLessThanOrEqual(344);
  const rows = new Set([...concepts.values()].map(({ y }) => y));
  expect(rows.size).toBeGreaterThanOrEqual(6);
});

test("the same input gives the same result, in a short time", () => {
  const start = performance.now();
  const { layout } = layoutOf(200, 12);
  expect(performance.now() - start).toBeLessThan(500);
  expect(layoutOf(200, 12).layout).toEqual(layout);
});

test("a tree without concepts and a cycle in a draft are not errors", () => {
  expect(layoutTree([], options).lines).toEqual([]);
  const concept = (id: string, requires: string[]) => ({
    id,
    requires,
    radius: 24,
    box: conceptBox(24, { width: 100, height: 18 })
  });
  const { concepts } = layoutTree(
    [
      {
        box: { left: 10, right: 100, up: 30, down: 30 },
        concepts: [concept("a", ["b"]), concept("b", ["a", "unknown"])]
      }
    ],
    options
  );
  expect(concepts.size).toBe(2);
});
