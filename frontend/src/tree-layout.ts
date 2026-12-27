/** The space that an item needs around its center. */
export interface Box {
  left: number;
  right: number;
  up: number;
  down: number;
}

export interface LayoutTheme {
  box: Box;
  concepts: LayoutConcept[];
}

export interface LayoutConcept {
  id: string | number;
  radius: number;
  box: Box;
  /** The required concepts, in the same theme or in other themes. */
  requires: (string | number)[];
}

export interface Line {
  /** Undefined for the line from the trunk to a concept without parents. */
  from: string | number | undefined;
  to: string | number;
  kind: "parent" | "prerequisite";
  path: string;
  /** The path starts at `to`. */
  reversed: boolean;
}

export interface Point {
  x: number;
  y: number;
}

/**
 * The height that each of the two corners of a line uses. If the line goes far to the
 * side, the corners use almost all of it, and are as round as possible.
 */
const cornerOf = (height: number, x1: number, x2: number) =>
  height * Math.min(0.42, 0.25 + (Math.abs(x2 - x1) / height) * 0.17);

/**
 * Goes from (x1, y1) down or up to (x2, y2). The line has a round corner at the height
 * `corner1` of x1 and at `corner2` of x2, and is almost flat between them.
 */
function curve(
  [x1, y1]: [number, number],
  corner1: number,
  corner2: number,
  [x2, y2]: [number, number]
) {
  const side = Math.hypot(x2 - x1, corner2 - corner1);
  const round = (x: number, end: number, corner: number, other: Point) => {
    const part = side ? Math.min(Math.abs(corner - end) / side, 0.5) : 0.5;
    const at = (share: number) =>
      `${x + (other.x - x) * part * share} ${corner + (other.y - corner) * part * share}`;
    return {
      vertical: `${x} ${end + (corner - end) * ROUND}`,
      flat: at(1 - ROUND),
      middle: at(1)
    };
  };
  const first = round(x1, y1, corner1, { x: x2, y: corner2 });
  const last = round(x2, y2, corner2, { x: x1, y: corner1 });
  return (
    `C${first.vertical} ${first.flat} ${first.middle}` +
    `L${last.middle}C${last.flat} ${last.vertical} ${x2} ${y2}`
  );
}

/** A theme, a concept, or the point where a line goes through a row. */
interface Item {
  id?: string | number;
  radius: number;
  box: Box;
  theme: number;
  row: number;
  x: number;
  above: Item[];
  below: Item[];
}

const GAP = 12;
/**
 * The height between two rows. The lines go to the side only there. It increases with the
 * width of the widest parent line, so that the corners stay round.
 */
const CHANNEL = { min: 56, max: 88 };
/** The position of the control points that makes a corner almost a circle. */
const ROUND = 0.55;
const GUTTER = 44;
const LANE = 8;
/** The preference for vertical lines when a line goes through many rows. */
const STRAIGHT = 8;
const LINE_BOX: Box = { left: 8, right: 8, up: 0, down: 0 };

const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);
const mean = (values: number[]) => sum(values) / values.length;
const isLine = ({ id, above }: Item) => id === undefined && above.length > 0;
const rowWidth = (row: Item[]) =>
  sum(row.map(({ box }) => box.left + box.right + GAP)) - GAP;

/**
 * Puts each item below its parents, in rows that are not wider than the maximum. If a row
 * is full, `order` 1 continues with the oldest parents, and -1 with the newest.
 */
function makeRows(
  root: Item,
  items: Item[],
  maxWidth: number,
  order: 1 | -1
): Item[][] {
  const rows = [[root]];
  const waiting = new Set(items);
  while (waiting.size) {
    const lastParent = ({ above }: Item) =>
      Math.max(...above.map(({ row }) => row));
    const ready = [...waiting]
      .filter(({ above }) => !above.some(parent => waiting.has(parent)))
      .sort((a, b) => order * (lastParent(a) - lastParent(b)));
    const placed = rows.flat();
    const row: Item[] = [];
    // A cycle has no first item. Then the order of the list decides.
    for (const item of ready.length ? ready : [...waiting].slice(0, 1)) {
      const lines = placed.filter(({ below }) =>
        below.some(child => child !== item && waiting.has(child))
      );
      const width =
        rowWidth([...row, item]) +
        lines.length * (LINE_BOX.left + LINE_BOX.right + GAP);
      if (row.length && width > maxWidth) continue;
      item.row = rows.length;
      row.push(item);
      waiting.delete(item);
    }
    rows.push(row);
  }
  return rows;
}

/** Selects the order that gives the shortest lines. */
function bestRows(root: Item, items: Item[], maxWidth: number): Item[][] {
  const lineRows = (rows: Item[][]) =>
    sum(
      rows
        .flat()
        .map(({ row, below }) => Math.max(row, ...below.map(c => c.row)) - row)
    );
  const newest = lineRows(makeRows(root, items, maxWidth, -1));
  const rows = makeRows(root, items, maxWidth, 1);
  return lineRows(rows) <= newest ? rows : makeRows(root, items, maxWidth, -1);
}

/**
 * Adds one item for each row that the lines of a parent go through. All lines of the
 * parent share it. Afterwards, each link is between two consecutive rows.
 */
function addLineItems(rows: Item[][]) {
  for (const parent of rows.flat()) {
    const children = parent.below.filter(({ row }) => row > parent.row);
    for (const child of parent.below.filter(({ row }) => row <= parent.row)) {
      child.above = child.above.filter(item => item !== parent);
    }
    parent.below = children;
    const last = Math.max(...children.map(({ row }) => row));
    let from = parent;
    for (let row = parent.row + 1; row <= last; row++) {
      from.below = children.filter(child => child.row === row);
      for (const child of from.below) {
        child.above = child.above.map(item => (item === parent ? from : item));
      }
      if (row === last) break;
      const line: Item = {
        radius: 0,
        box: LINE_BOX,
        theme: parent.theme,
        row,
        x: 0,
        above: [from],
        below: []
      };
      rows[row]!.splice(Math.ceil(rows[row]!.length / 2), 0, line);
      from.below.push(line);
      from = line;
    }
  }
}

function crossings(rows: Item[][]) {
  let count = 0;
  for (const [index, row] of rows.entries()) {
    const ends = row.flatMap((item, start) =>
      item.below.map(child => [start, rows[index + 1]!.indexOf(child)] as const)
    );
    for (const [a, b] of ends) {
      count += ends.filter(([c, d]) => a < c && b > d).length;
    }
  }
  return count;
}

/** Sorts the rows by the average position of the neighbors, and keeps the best result. */
function sortRows(rows: Item[][]): Item[][] {
  let best = rows.map(row => [...row]);
  let fewest = crossings(best);
  for (let pass = 0; pass < 12 && fewest; pass++) {
    const down = pass % 2 === 0;
    for (const index of down ? rows.keys() : [...rows.keys()].reverse()) {
      const other = rows[index + (down ? -1 : 1)] ?? [];
      const position = new Map(
        rows[index]!.map((item, own) => {
          const near = (down ? item.above : item.below).map(neighbor =>
            other.indexOf(neighbor)
          );
          return [item, near.length ? mean(near) : own];
        })
      );
      rows[index]!.sort((a, b) => position.get(a)! - position.get(b)!);
    }
    const count = crossings(rows);
    if (count < fewest) {
      fewest = count;
      best = rows.map(row => [...row]);
    }
  }
  return best;
}

/**
 * Moves the items of a row as near as possible to their wishes, without overlaps and
 * without a change of the order (isotonic regression).
 */
function placeRow(row: Item[], wishes: number[], width: number) {
  const offsets: number[] = [];
  for (const [index, { box }] of row.entries()) {
    const before = row[index - 1];
    offsets.push(
      before ? offsets[index - 1]! + before.box.right + GAP + box.left : 0
    );
  }
  const groups: { total: number; weight: number; size: number }[] = [];
  for (const [index, wish] of wishes.entries()) {
    const weight = isLine(row[index]!) ? STRAIGHT : 1;
    let group = { total: (wish - offsets[index]!) * weight, weight, size: 1 };
    for (
      let last = groups.at(-1);
      last && last.total / last.weight > group.total / group.weight;
      last = groups.at(-1)
    ) {
      groups.pop();
      group = {
        total: last.total + group.total,
        weight: last.weight + group.weight,
        size: last.size + group.size
      };
    }
    groups.push(group);
  }
  const starts = groups.flatMap(({ total, weight, size }) =>
    Array<number>(size).fill(total / weight)
  );
  const min = row[0]!.box.left;
  const max = width - row.at(-1)!.box.right - offsets.at(-1)!;
  for (const [index, item] of row.entries()) {
    item.x = offsets[index]! + Math.max(min, Math.min(max, starts[index]!));
  }
}

function placeRows(rows: Item[][], maxWidth: number): number {
  const width = Math.max(maxWidth, ...rows.map(rowWidth));
  for (const row of rows)
    placeRow(row, Array(row.length).fill(width / 2), width);
  for (let pass = 0; pass < 160; pass++) {
    for (const row of pass % 2 ? rows.toReversed() : rows) {
      const wishes = row.map(item => {
        const near = [...item.above, ...item.below].map(({ x }) => x);
        const line = [...item.above, ...item.below].find(
          other => isLine(item) && isLine(other)
        );
        if (line) near.push(...Array<number>(STRAIGHT).fill(line.x));
        return near.length ? mean(near) : item.x;
      });
      placeRow(row, wishes, width);
    }
  }
  const items = rows.flat();
  const left = Math.min(...items.map(({ x, box }) => x - box.left));
  for (const item of items) item.x = Math.round(item.x - left);
  return Math.ceil(Math.max(...items.map(({ x, box }) => x + box.right)));
}

/**
 * Places the themes side by side below one trunk, and the concepts of each theme below
 * their parents. The rows of all themes have the same height. Thus, the lines can go to
 * the side between two rows and between two themes without contact with a concept.
 */
export function layoutTree(
  themes: LayoutTheme[],
  { maxWidth, trunk }: { maxWidth: number; trunk: number }
) {
  const items = new Map<string | number, Item>();
  const roots: Item[] = [];
  const themeRows = themes.map(({ box, concepts }, theme) => {
    const start = { theme, row: 0, x: 0 };
    const root: Item = { ...start, radius: 0, box, above: [], below: [] };
    const own = new Map(
      concepts.map(({ id, radius, box: conceptBox }) => {
        const links = { above: [], below: [] };
        return [
          id,
          { ...start, ...links, id, radius, box: conceptBox } as Item
        ];
      })
    );
    for (const { id, requires } of concepts) {
      const item = own.get(id)!;
      item.above = requires.flatMap(parent => own.get(parent) ?? []);
      if (!item.above.length) item.above = [root];
      for (const parent of item.above) parent.below.push(item);
      items.set(id, item);
    }
    roots.push(root);
    return bestRows(root, [...own.values()], maxWidth);
  });

  const links = themes.flatMap(({ concepts }, theme) =>
    concepts.flatMap(({ id, requires }) => {
      const to = items.get(id)!;
      const from = requires.flatMap(key => items.get(key) ?? []);
      const parents = from.filter(item => item.theme === theme);
      return [
        ...(parents.length ? parents : [roots[theme]!]).map(parent => ({
          kind: "parent" as const,
          from: parent,
          to
        })),
        ...from
          .filter(item => item.theme !== theme)
          .map(item => ({ kind: "prerequisite" as const, from: item, to }))
      ];
    })
  );

  // Each line between themes has its own lane in the gutter beside the theme of `to`.
  const lanes = [...themes, undefined].map(() => new Map<Item, number>());
  const gutterOf = (from: Item, to: Item) =>
    from.theme < to.theme ? to.theme : to.theme + 1;
  for (const { kind, from, to } of links) {
    if (kind === "parent" || Math.abs(from.row - to.row) < 2) continue;
    const lane = lanes[gutterOf(from, to)]!;
    if (!lane.has(from)) lane.set(from, lane.size);
  }

  let width = 0;
  const gutters: number[] = [];
  const addGutter = (index: number) => {
    const isEdge = index === 0 || index === themes.length;
    gutters.push(width + (isEdge ? 0 : GUTTER / 2));
    width += lanes[index]!.size * LANE + (isEdge ? 0 : GUTTER);
  };
  for (const [index, rows] of themeRows.entries()) {
    addGutter(index);
    addLineItems(rows);
    themeRows[index] = sortRows(rows);
    const themeWidth = placeRows(themeRows[index]!, maxWidth);
    for (const item of themeRows[index]!.flat()) item.x += width;
    width += themeWidth;
  }
  addGutter(themes.length);

  const rootsX = roots.map(({ x }) => x);
  const middle = (Math.min(...rootsX) + Math.max(...rootsX)) / 2;
  // The lines of the trunk are parallel. The line that goes farther is above.
  const left = rootsX.filter(x => x < middle).length;
  const depths = rootsX.map((x, index) =>
    x < middle ? index : roots.length - 1 - index
  );
  const deepest = Math.max(left, roots.length - left, 1) - 1;

  const rowCount = Math.max(0, ...themeRows.map(({ length }) => length));
  const tops: number[] = [];
  const centers: number[] = [];
  const bottoms: number[] = [];
  const channels: number[] = [];
  let height = trunk + deepest * LANE;
  for (let row = 0; row < rowCount; row++) {
    const boxes = themeRows.flatMap(rows =>
      (rows[row] ?? []).map(({ box }) => box)
    );
    tops.push(height);
    centers.push(height + Math.max(...boxes.map(({ up }) => up)));
    bottoms.push(centers[row]! + Math.max(...boxes.map(({ down }) => down)));
    const widest = Math.max(
      0,
      ...themeRows.flatMap(rows =>
        (rows[row] ?? []).flatMap(({ x, below }) =>
          below.map(child => Math.abs(child.x - x))
        )
      )
    );
    channels.push(
      Math.max(CHANNEL.min, Math.min(CHANNEL.max, 30 + widest * 0.5))
    );
    height = bottoms[row]! + (row < rowCount - 1 ? channels[row]! : 0);
  }
  const yOf = ({ row }: Item) => centers[row]!;

  /** From the bottom of a row to the top of the next row. */
  const bend = (row: number, x1: number, x2: number) => {
    const [y1, y2] = [bottoms[row]!, tops[row + 1]!];
    const corner = cornerOf(y2 - y1, x1, x2);
    return `V${y1}${curve([x1, y1], y1 + corner, y2 - corner, [x2, y2])}`;
  };

  function parentPath(from: Item, to: Item) {
    if (to.row <= from.row) return "";
    const points = [to];
    while (points[0]!.row > from.row + 1) {
      points.unshift(lineItem(from, points[0]!.row - 1));
    }
    let path = `M${from.x} ${yOf(from) + from.radius}`;
    let { x } = from;
    for (const point of points) {
      path += bend(point.row - 1, x, point.x);
      ({ x } = point);
    }
    return `${path}V${yOf(to) - to.radius}`;
  }

  function lineItem(from: Item, row: number): Item {
    let item = from;
    while (item.row < row)
      item = item.below.find(({ id }) => id === undefined)!;
    return item;
  }

  /** The ends are beside the center, because the lines to the parents are there. */
  function prerequisitePath(from: Item, to: Item) {
    const [upper, lower] = from.row <= to.row ? [from, to] : [to, from];
    const [x1, x2] = [
      upper.x - upper.radius * 0.6,
      lower.x - lower.radius * 0.6
    ];
    const end = yOf(lower) - lower.radius * 0.8;
    if (upper.row === lower.row) {
      const top = tops[upper.row]!;
      const arch = top - channels[upper.row - 1]! * 0.6;
      return `M${x1} ${yOf(upper) - upper.radius * 0.8}V${top}${curve([x1, top], arch, arch, [x2, top])}V${end}`;
    }
    const start = `M${x1} ${yOf(upper) + upper.radius * 0.8}`;
    if (lower.row === upper.row + 1) {
      return `${start}${bend(upper.row, x1, x2)}V${end}`;
    }
    const gutter = gutterOf(from, to);
    const lane = gutters[gutter]! + lanes[gutter]!.get(from)! * LANE + LANE / 2;
    return `${start}${bend(upper.row, x1, lane)}${bend(lower.row - 1, lane, x2)}V${end}`;
  }

  const lines: Line[] = links.map(({ kind, from, to }) => ({
    from: from.id,
    to: to.id!,
    kind,
    path: kind === "parent" ? parentPath(from, to) : prerequisitePath(from, to),
    reversed: kind === "prerequisite" && from.row > to.row
  }));
  const point = (item: Item): Point => ({ x: item.x, y: yOf(item) });
  return {
    width,
    height,
    concepts: new Map([...items].map(([id, item]) => [id, point(item)])),
    themes: roots.map((root, index) => {
      const x = middle + (index - (roots.length - 1) / 2) * LANE;
      const [start, end] = [trunk * 0.1, tops[0]!];
      const corner = cornerOf(trunk - start, x, root.x);
      const above = start + corner + depths[index]! * LANE;
      const below = end - corner - (deepest - depths[index]!) * LANE;
      return {
        ...point(root),
        path: `M${x} 0V${start}${curve([x, start], above, below, [root.x, end])}V${yOf(root)}`
      };
    }),
    lines
  };
}
