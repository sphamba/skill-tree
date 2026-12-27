# 0018: Skill tree display

## Context

The app shows the concepts of a subject as a tree, for the learner and for the review of a draft. An LLM makes the tree, so its size and shape are not known. A concept can have many parents in its theme, and prerequisites in other themes. The tree must be clear on a phone, and it must stay in place when a draft grows.

## Decision

- The tree goes from top to bottom: one trunk, then one colored branch for each theme, side by side. The scroll of the page moves along it. There is no zoom.
- `layoutTree()` in `src/tree-layout.ts` calculates the positions. It has no dependency on the user interface.
- SVG paths show the lines, and HTML buttons show the concepts. Thus, the keyboard and screen readers work without more code.
- A small screen shows one theme at a time. The concepts of other themes that a concept needs or opens are small circles beside it.
- A mark with an icon shows a concept to [strengthen](0020-repetition.md). The legend and the accessible name of the concept also contain it.
- A line in a theme is thick and has the color of the theme if the learner can start its target. A dotted line to another theme is thick and has the color of the theme of its source if the source is completed, also if the target stays locked. All other lines are grey.
- The dots of grey and colored lines have the same distance and the same centers. Thus, a dot stays at its place when the line changes.
- The tree page scrolls to a concept itself, so the router does not scroll it to the top.
- `SkillTree.vue` gets lists of themes and concepts. It does not know if they come from a subject or from a draft.

### Layout

1. Each concept goes into a row below its parents. A row has a maximum width. If a row is full, the concept goes into a later row. The function makes the rows with the oldest parents first and with the newest parents first, and keeps the result with the shortest lines.
2. A line that goes through a row has its own space in this row. All lines of the same parent share it.
3. The rows are sorted by the average position of their neighbors. The function keeps the order with the fewest crossings.
4. Each concept moves as near as possible to its parents and children, without overlaps and without a change of the order (isotonic regression).
5. The rows have the same height in all themes. Lines go to the side only between two rows, and lines between themes go up and down only between two themes. Thus, a line does not touch the circle or title of another concept.
6. A line has two round corners with an almost horizontal part between them. The space between two rows increases with the longest distance to the side, so that the corners stay round.

### Alternatives

| Library | Reason against it |
| --- | --- |
| [dagre](https://github.com/dagrejs/dagre) | It has no maximum width for a row, which a phone needs, and no common rows for the themes. |
| [ELK](https://github.com/kieler/elkjs) | It is very large for a phone, and its configuration is complex. |
| [d3-dag](https://github.com/erikbrinkman/d3-dag) | It limits the number of concepts in a row, but not the width, and it does not place themes side by side. |

## Consequences

- The size of a title is an estimate from its number of characters, for the fonts of the app. Wide letters such as "m" count more. A different font can make a title one line longer.
- A tree with many themes is wider than the screen. The user moves it with the mouse or with the horizontal scroll.
- The dotted lines between themes can cross other lines.
- The lines move with an animation only in browsers that support the CSS property `d`. In other browsers, they go directly to the new position.
