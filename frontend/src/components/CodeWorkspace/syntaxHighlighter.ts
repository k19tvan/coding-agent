import { createHighlighterCore } from "shiki/core";
import { createOnigurumaEngine } from "shiki/engine/oniguruma";

const grammars = {
  python: () => import("shiki/langs/python.mjs"),
  javascript: () => import("shiki/langs/javascript.mjs"),
  jsx: () => import("shiki/langs/jsx.mjs"),
  typescript: () => import("shiki/langs/typescript.mjs"),
  tsx: () => import("shiki/langs/tsx.mjs"),
  html: () => import("shiki/langs/html.mjs"),
  css: () => import("shiki/langs/css.mjs"),
  scss: () => import("shiki/langs/scss.mjs"),
  less: () => import("shiki/langs/less.mjs"),
  vue: () => import("shiki/langs/vue.mjs"),
  svelte: () => import("shiki/langs/svelte.mjs"),
  json: () => import("shiki/langs/json.mjs"),
  jsonc: () => import("shiki/langs/jsonc.mjs"),
  yaml: () => import("shiki/langs/yaml.mjs"),
  toml: () => import("shiki/langs/toml.mjs"),
  ini: () => import("shiki/langs/ini.mjs"),
  xml: () => import("shiki/langs/xml.mjs"),
  markdown: () => import("shiki/langs/markdown.mjs"),
  sql: () => import("shiki/langs/sql.mjs"),
  shellscript: () => import("shiki/langs/shellscript.mjs"),
  powershell: () => import("shiki/langs/powershell.mjs"),
  dockerfile: () => import("shiki/langs/dockerfile.mjs"),
  makefile: () => import("shiki/langs/makefile.mjs"),
  c: () => import("shiki/langs/c.mjs"),
  cpp: () => import("shiki/langs/cpp.mjs"),
  csharp: () => import("shiki/langs/csharp.mjs"),
  java: () => import("shiki/langs/java.mjs"),
  kotlin: () => import("shiki/langs/kotlin.mjs"),
  go: () => import("shiki/langs/go.mjs"),
  rust: () => import("shiki/langs/rust.mjs"),
  php: () => import("shiki/langs/php.mjs"),
  ruby: () => import("shiki/langs/ruby.mjs"),
  swift: () => import("shiki/langs/swift.mjs"),
  dart: () => import("shiki/langs/dart.mjs"),
  lua: () => import("shiki/langs/lua.mjs"),
  diff: () => import("shiki/langs/diff.mjs"),
};

type Language = keyof typeof grammars;

const aliases: Record<string, Language> = {
  py: "python", pyi: "python", js: "javascript", cjs: "javascript", mjs: "javascript",
  ts: "typescript", cts: "typescript", mts: "typescript", htm: "html", svg: "xml",
  cs: "csharp", cc: "cpp", cxx: "cpp", h: "c", hpp: "cpp", hh: "cpp", hxx: "cpp",
  kt: "kotlin", kts: "kotlin", rs: "rust", rb: "ruby", md: "markdown", yml: "yaml",
  sh: "shellscript", bash: "shellscript", zsh: "shellscript", ps1: "powershell",
  psm1: "powershell", patch: "diff", mk: "makefile",
};

function resolveLanguage(value: string): Language | undefined {
  if (Object.hasOwn(grammars, value)) return value as Language;
  if (Object.hasOwn(aliases, value)) return aliases[value];
}

export function fileLanguage(path: string, hint: string): Language | undefined {
  const name = path.split(/[\\/]/).pop()?.toLowerCase() ?? "";
  if (name === "dockerfile" || name.startsWith("dockerfile.")) return "dockerfile";
  if (name === "makefile" || name === "gnumakefile") return "makefile";
  const extension = name.includes(".") ? name.slice(name.lastIndexOf(".") + 1) : "";
  return resolveLanguage(extension) ?? resolveLanguage(hint.toLowerCase());
}

function createHighlighter() {
  return createHighlighterCore({
    themes: [import("shiki/themes/light-plus.mjs"), import("shiki/themes/dark-plus.mjs")],
    langs: [],
    engine: createOnigurumaEngine(import("shiki/wasm")),
  });
}

let highlighter: ReturnType<typeof createHighlighter>;

export async function highlightFile(content: string, language: Language) {
  const engine = await (highlighter ??= createHighlighter());
  if (!engine.getLoadedLanguages().includes(language)) {
    await engine.loadLanguage(grammars[language]());
  }
  return engine.codeToTokensWithThemes(content, {
    lang: language,
    themes: { light: "light-plus", dark: "dark-plus" },
  });
}
