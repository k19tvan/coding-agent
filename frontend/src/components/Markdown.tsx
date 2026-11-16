import { useState, type ReactNode } from "react";

type OpenFile = (path: string, startLine?: number, endLine?: number) => void;

const CITATION_RE = /([A-Za-z0-9_./\\-]+\.[A-Za-z0-9_]+):L(\d+)(?:-L?(\d+))?/g;
const INLINE_RE = /(`[^`\n]+`|\*\*[^*\n]+\*\*)/g;

const normalizePath = (p: string) => p.trim().replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");

function renderCitations(text: string, keyBase: string, onOpenFile?: OpenFile): ReactNode[] {
  const nodes: ReactNode[] = [];
  const re = new RegExp(CITATION_RE.source, "g");
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) nodes.push(text.slice(last, m.index));
    const path = normalizePath(m[1]);
    const start = Number.parseInt(m[2], 10);
    const end = m[3] ? Number.parseInt(m[3], 10) : start;
    nodes.push(
      <button
        key={`${keyBase}-c${m.index}`}
        type="button"
        className="citation-inline-btn"
        onClick={() => onOpenFile?.(path, start, end)}
        title={`Open ${path} at line ${start} in Code Workspace`}
      >
        <code>{m[0]}</code>
      </button>,
    );
    last = m.index + m[0].length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

function renderInline(text: string, keyBase: string, onOpenFile?: OpenFile): ReactNode[] {
  const nodes: ReactNode[] = [];
  const parts = text.split(INLINE_RE);
  parts.forEach((part, i) => {
    if (!part) return;
    const key = `${keyBase}-${i}`;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      const inner = part.slice(1, -1);
      if (new RegExp(`^${CITATION_RE.source}$`).test(inner)) {
        nodes.push(...renderCitations(inner, key, onOpenFile));
      } else {
        nodes.push(<code key={key} className="md-inline-code">{inner}</code>);
      }
    } else if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      nodes.push(<strong key={key}>{renderCitations(part.slice(2, -2), key, onOpenFile)}</strong>);
    } else {
      nodes.push(...renderCitations(part, key, onOpenFile));
    }
  });
  return nodes;
}

function withLineBreaks(lines: string[], keyBase: string, onOpenFile?: OpenFile): ReactNode[] {
  return lines.flatMap((line, i) => {
    const content = renderInline(line, `${keyBase}-l${i}`, onOpenFile);
    return i === 0 ? content : [<br key={`${keyBase}-br${i}`} />, ...content];
  });
}

function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    void navigator.clipboard?.writeText(code).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  };
  return (
    <div className="md-codeblock">
      <div className="md-codeblock-head">
        <span>{lang || "code"}</span>
        <button type="button" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
      </div>
      <pre><code>{code}</code></pre>
    </div>
  );
}

const LIST_ITEM = /^\s*(?:[-*•]|\d+[.)])\s+/;
const ORDERED_ITEM = /^\s*\d+[.)]\s+/;

export function Markdown({ text, onOpenFile }: { text: string; onOpenFile?: OpenFile }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const key = `b${i}`;

    const fence = /^\s*```(\S*)/.exec(line);
    if (fence) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) body.push(lines[i++]);
      i++;
      blocks.push(<CodeBlock key={key} code={body.join("\n")} lang={fence[1]} />);
      continue;
    }

    if (!line.trim()) {
      i++;
      continue;
    }

    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) {
      const level = Math.min(heading[1].length + 2, 6);
      const Tag = `h${level}` as "h3" | "h4" | "h5" | "h6";
      blocks.push(<Tag key={key} className="md-heading">{renderInline(heading[2], key, onOpenFile)}</Tag>);
      i++;
      continue;
    }

    if (LIST_ITEM.test(line)) {
      const ordered = ORDERED_ITEM.test(line);
      const items: string[][] = [];
      while (i < lines.length && (LIST_ITEM.test(lines[i]) || (/^\s{2,}\S/.test(lines[i]) && items.length))) {
        if (LIST_ITEM.test(lines[i])) items.push([lines[i].replace(LIST_ITEM, "")]);
        else items[items.length - 1].push(lines[i].trim());
        i++;
      }
      const ListTag = ordered ? "ol" : "ul";
      blocks.push(
        <ListTag key={key} className="md-list">
          {items.map((item, j) => (
            <li key={j}>{withLineBreaks(item, `${key}-${j}`, onOpenFile)}</li>
          ))}
        </ListTag>,
      );
      continue;
    }

    if (/^\s*>/.test(line)) {
      const quote: string[] = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
      blocks.push(<blockquote key={key} className="md-quote">{withLineBreaks(quote, key, onOpenFile)}</blockquote>);
      continue;
    }

    const para: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^\s*```/.test(lines[i]) &&
      !/^#{1,4}\s/.test(lines[i]) &&
      !LIST_ITEM.test(lines[i]) &&
      !/^\s*>/.test(lines[i])
    ) {
      para.push(lines[i++]);
    }
    blocks.push(<p key={key}>{withLineBreaks(para, key, onOpenFile)}</p>);
  }

  return <div className="md">{blocks}</div>;
}
