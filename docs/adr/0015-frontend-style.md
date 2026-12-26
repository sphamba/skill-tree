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
- The drawing area can fill the window (`DrawingScreen.vue`), on a canvas without edges. It is a native modal `<dialog>`, as in `ZoomView.vue`, and does not use the Fullscreen API of the browser.
  - One finger, a pen or the left button draws. Two fingers, the right button or the wheel pan. Two fingers or Ctrl with the wheel zoom from 10% to 400%. After a pen was used, one finger does nothing, because it can be the palm.
  - The zoom changes the view and not the points. Thus, all lines have the same width on the canvas and in the image for the API.
  - The small area in the page has no zoom, because its wheel and its height belong to the page. It always shows the full drawing. The lines stay in their place if they are in the area.
  - The layer adds an entry with the same state to the browser history. Thus, the Back button of a phone closes the layer and not the exercise. Quasar has this function only for Cordova and Capacitor.
- On a phone, the page becomes smaller when the keyboard opens (`interactive-widget=resizes-content`), so that a footer stays above it. Safari does not have this function, and `useKeyboardHeight()` gives the height of the keyboard.
- On a page with a footer, only the content between the header and the footer scrolls (`PageContent`), not the document. In Firefox for Android, a fixed footer can become empty when a scrolled document gets shorter. `PageContent` keeps the scroll position in the state of the browser history, because the router keeps only the position of the document. On a low screen, the footer of the exercises comes after the answer and scrolls with it.
- The icons are SVG paths from `@quasar/extras` (Material Symbols Rounded). The build contains only the imported icons.
- The app contains its fonts: TeX Gyre Adventor for headings and Noto Sans for text, as WOFF2 files with Latin and Greek letters. The app makes no request to a font service. `src/css/fonts/` contains their sources and licenses.
- Two fingers or a double tap do not zoom the page on a touch screen, because they easily change the page by accident (`touch-action: pan-x pan-y`). The zoom of the browser menu and Ctrl with the mouse wheel stay available.
- `ZoomView.vue` opens a picture, a diagram, an equation or a source page in a layer with its own zoom. The layer is a native modal `<dialog>`, which keeps the focus and closes with Escape.
- `SourceViewer.vue` shows the pages of a document, from a reference or from a list of documents. The page changes only when the user releases the slider, so that the app does not load each page between. A number that is out of range becomes the nearest page.
- The text of buttons, menus, headers and the tree cannot be selected, so that a long touch does not select it. Lessons, questions, answers, sources and error messages can be selected.
- [0021](0021-motion.md) contains the rules for animations.

## Consequences

- The fonts add approximately 440 kB to the build. The browser loads only the files that a page uses, and shows a system font until they are there.
- With many themes, two colors can look similar. The name of the theme is always visible.
- The colors need a browser with OKLCH: Chrome 111, Firefox 113 or Safari 15.4.
- Code, other scripts and some mathematical signs use a font of the system.
- An SVG drawing must come from the backend. A drawing from a different origin can run scripts.
