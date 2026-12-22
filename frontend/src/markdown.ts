import { tex } from "@mdit/plugin-tex";
import type { default as Katex } from "katex";
import MarkdownIt from "markdown-it";
import { shallowRef } from "vue";

const katex = shallowRef<typeof Katex>();
let loading: Promise<void> | undefined;

/** KaTeX is large, so only the first equation loads it. */
function loadKatex() {
  loading ??= Promise.all([import("katex"), import("katex/dist/katex.min.css")])
    .then(([module]) => {
      katex.value = module.default;
    })
    .catch(() => {
      loading = undefined;
    });
}

/** The id in a link to a concept, for example `concept:42`. */
export function conceptOfLink(url: string | number | null | undefined) {
  const id = /^concept:(\d+)$/.exec(String(url))?.[1];
  return id === undefined ? undefined : Number(id);
}

const markdown = new MarkdownIt();
// An image can make a request to a different server.
markdown.disable("image");
markdown.use(tex, {
  delimiters: "all",
  render(content, displayMode) {
    if (!katex.value) {
      loadKatex();
      return `<code>${markdown.utils.escapeHtml(content)}</code>`;
    }
    return katex.value.renderToString(content, {
      displayMode,
      throwOnError: false,
      errorColor: "var(--q-negative)",
      strict: "ignore",
      trust: false,
      maxSize: 20
    });
  }
});
markdown.validateLink = url =>
  /^(https?:|mailto:)/i.test(url) || conceptOfLink(url) !== undefined;
markdown.renderer.rules.link_open = (tokens, index, options, env, self) => {
  const token = tokens[index]!;
  if (conceptOfLink(token.attrGet("href")) !== undefined) {
    token.attrSet("aria-haspopup", "dialog");
  } else {
    token.attrSet("target", "_blank");
    token.attrSet("rel", "noopener noreferrer");
  }
  return self.renderToken(tokens, index, options);
};

/** Returns safe HTML. In a computed value, it updates when KaTeX is loaded. */
export const renderMarkdown = (text: string, inline = false) =>
  inline ? markdown.renderInline(text) : markdown.render(text);
