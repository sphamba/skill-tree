# 0014: Drawings

## Context

The app needs diagrams for lessons, and icons for subjects, themes and concepts. They must have one style, and be clear in light and dark mode. The frontend puts them inline in the page, so that CSS can set their colors. The text of a document can influence the LLM, so a drawing is not safe before the backend checks it.

## Decision

- A drawing is an SVG that the drawer [role](0005-model-services.md) writes. `draw()` in `api/services/drawings.py` returns the safe SVG.
- There are two kinds:

  | Kind | `viewBox` | Text | Use |
  | --- | --- | --- | --- |
  | `diagram` | `0 0 400 300` | Size 16 or 14 | Lesson pages |
  | `icon` | `0 0 48 48` | None | Subjects, themes and concepts |

- One unit is approximately one pixel at the usual size. Thus, lines of 3 look the same in both kinds.
- The code sets the line width, the round line ends, the text size and the arrow heads. The LLM cannot change them. The prompt gives the other style rules: flat shapes, a corner radius of 8, and few parts.

### Correction

- The LLM sends an SVG. The code checks it and renders it as a PNG image. Then the LLM looks at the image, and accepts or corrects the drawing.
- For an SVG that is not valid, the LLM gets the list of problems.
- An LLM cannot calculate the width of a text. Thus, the code measures each label in the image. If a label touches a line, a shape, a different label or the edge, the code moves it by a maximum of 20 or uses the size 14. It also gives the label a color that is visible on its background.
- If a label has no free position, the LLM gets its name and coordinates, and must correct the drawing.
- The code moves the full drawing to the center.
- The LLM can correct a drawing two times. Then the last drawing without a measured problem is used. If there is none, `draw()` raises an `InvalidAnswerError`.
- The drawer needs no reasoning, because the code measures the labels, and a diagram has few arrows. Tests with a hosted service gave these results for the full work on 37 diagrams:

  | Effort of the first drawing | Effort of the corrections | Output tokens for each diagram |
  | --- | --- | --- |
  | `none` | `none` | 1,158 |
  | `none` | `low` | 4,761 |

  The low effort corrected mainly diagrams with many arrows. Thus, a lesson asks for a maximum of three arrows in each diagram.
- `resvg_py` renders the images. It has the MIT license, needs no browser, and takes approximately 0.05 seconds.
- The repository contains the font DejaVu Sans for the labels. It has Latin, Greek and Cyrillic letters and mathematical signs. Thus, these labels look the same on a server without fonts. Other scripts need a system font.

### Colors

The LLM uses only the color names and `none`. The stored SVG contains CSS variables, and the class `.drawing` in `app.scss` sets them for light and dark mode. The rendering for the LLM uses fixed light colors.

| Name | Variable | Use | Rendering |
| --- | --- | --- | --- |
| `text` | `--drawing-text` | Labels | `#1c1821` |
| `line` | `--drawing-line` | Outlines and connections | `#4c545f` |
| `background` | `--drawing-background` | The page, and text on filled shapes | `#ffffff` |
| `theme` | `--drawing-theme` | The main part. The color of the theme. | `#1f62d8` |
| `accent` | `--drawing-accent` | One part that must get attention | `#a63c05` |

### Safety

- The code parses the SVG. It refuses the elements and values that are not on a list, and removes the other attributes. The values are numbers, path data, color names, and a small number of keywords. Thus, there are no scripts, styles, links, images, filters or gradients.
- A DOCTYPE and processing instructions are refused before the parser starts. The number of characters and elements has a limit.
- The LLM cannot set an id. The code adds the arrow heads, which are the only elements with an id. The id contains a hash of the drawing, so that many drawings can be in one page.
- Only the checked SVG is stored and sent.

### Icons

- After the approval of an [ingestion](0013-llm-ingestion.md), the background step adds the missing icons after the lessons and exercises. Outside concepts also get an icon.
- An icon that fails stays missing, and the log gives the reason. The ingestion continues. The next ingestion of the subject tries again.
- The [correction of a concept](0017-lessons.md#concepts) can draw a new icon. The file of the old icon stays.
- An icon is the file `icons/<sha256>.svg` in the [storage folder](0011-file-storage.md).
- The subject list and the tree contain the text of the icons, because the frontend needs all of them inline at the same time. Separate routes would need one request for each icon.

## Consequences

- The drawer model must accept images.
- A new color name needs a change in `drawings.py` and in `app.scss`.
- If a page shows the same drawing two times, the arrow heads of both copies use the colors of the first copy. The frontend must change the ids of a copy that has different colors.
- Each icon increases the size of the tree response by approximately 0.5 kB.
- The font of the page can be different from the font of the rendering. DejaVu Sans is wide, so labels usually need less space in the page.
- The step `exercises` of an ingestion continues until the icons are complete.
