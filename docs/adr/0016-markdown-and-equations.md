# 0016: Markdown and equations

## Context

An LLM writes the lessons, exercises and descriptions as Markdown with LaTeX equations. The text can contain content from documents that nobody examined.

## Decision

- [markdown-it](https://github.com/markdown-it/markdown-it) makes the HTML. It escapes raw HTML, so the app needs no HTML sanitizer.
- [@mdit/plugin-tex](https://mdit-plugins.github.io/tex.html) finds the equations between `$`, `$$`, `\(` and `\[`. Its render function lets the app load KaTeX later.
- [KaTeX](https://katex.org/) shows the equations. The first equation loads its code, styles and fonts from the app server.
- KaTeX does not trust commands that make links or HTML, and it limits the size of the output.
- Links can use only `http`, `https`, `mailto` and `concept:` with a concept id. A click on a link to a concept is an event of `MarkdownText.vue`, and the page shows the concept. Markdown images are off, because they can send requests to different servers.
- `MarkdownText.vue` is the only component that uses `v-html` for text.

## Consequences

- An equation shows as LaTeX source until KaTeX is loaded.
- An equation with an error shows its source in the error color. The other text stays correct.
- Illustrations need their own component.
