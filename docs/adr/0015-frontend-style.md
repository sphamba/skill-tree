# 0015: Frontend style

## Context

All pages need the same look, in light and dark mode, on phones and desktops. Quasar supplies the components and the accessibility behavior.

## Decision

- `quasar.variables.scss` sets the colors, typography, radius and spacing of the Quasar components at build time.
- `app.scss` sets what the variables cannot: the dark brand colors, the colors that change with the mode, and changes to Quasar components.
- The app has a custom component only when Quasar has no suitable one.
- The mode follows the system. The user can select light or dark, and the browser keeps the selection in `localStorage`.
- `src/colors.ts` calculates the color of a theme from its position in the subject. The first hue is 0, and each subsequent hue is 137.5 degrees (the golden angle) further. Thus, colors do not repeat, and neighbors are very different. The color of a subject comes from its id, so that it does not change when the list has a different order.
- The colors use OKLCH, because equal lightness values look equally bright for all hues. Light and dark mode have their own fixed lightness. The saturation is 95 % of the largest chroma that sRGB has for the hue. The same absolute chroma for all hues would make all colors dull.
- `themeColor()` and `subjectColor()` return a style. In an element with this style, `--theme` is the color of shapes and text, and `--on-theme` is the color of text on `--theme`. A test calculates that the first 30 colors have a contrast of at least 4.5:1 (WCAG AA) in both modes.
- The app shows SVG drawings inline, so that they use the CSS variables `--drawing-*` and change with the mode. The backend sanitizes the SVG.
- The learner draws an answer as lines, and the app shows them as SVG in the color of the text. Thus, they stay sharp after a rotation or a change of the mode. The app makes the PNG for the API only when it sends the answer.
- On a phone, the page becomes smaller when the keyboard opens (`interactive-widget=resizes-content`), so that a footer stays above it. Safari does not have this function, and `useKeyboardHeight()` gives the height of the keyboard.
- The icons are SVG paths from `@quasar/extras` (Material Symbols Rounded). The build contains only the imported icons.
- The font stack uses fonts of the system. The app makes no request to a font service.

## Consequences

- The headings do not have the same font on all systems.
- With many themes, two colors can look similar. The name of the theme is always visible.
- The colors need a browser with OKLCH: Chrome 111, Firefox 113 or Safari 15.4.
- An SVG drawing must come from the backend. A drawing from a different origin can run scripts.
