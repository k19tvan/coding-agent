import { useEffect, useMemo, useRef, useState } from "react";
import type { ReviewFinding } from "../types";

interface DiffLine {
  type: "file" | "hunk" | "del" | "add" | "ctx";
  text: string;
  oldNum?: number | null;
  newNum?: number | null;
  path?: string;
  reviewLine?: number;
}

function parseUnifiedDiff(diff: string): DiffLine[] {
  const rawLines = diff.split(/\r?\n/);
  const out: DiffLine[] = [];
  let oldLine = 0;
  let newLine = 0;
  let path: string | undefined;
  let oldRemaining = 0;
  let newRemaining = 0;
  let deletionOnly = false;

  for (let i = 0; i < rawLines.length; i++) {
    const line = rawLines[i];
    if (line.startsWith("diff --git ")) {
      continue;
    }
    const inHunk = oldRemaining > 0 || newRemaining > 0;
    if (!inHunk && line.startsWith("--- ")) {
      const next = rawLines[i + 1];
      if (next && next.startsWith("+++ ")) {
        const oldPath = line.slice(4).split("\t")[0].replace(/^a\//, "");
        const newPath = next.slice(4).split("\t")[0].replace(/^b\//, "");
        path = newPath === "/dev/null" ? oldPath : newPath;
        const display =
          oldPath === "/dev/null"
            ? `${newPath} (tệp mới)`
            : newPath === "/dev/null"
              ? `${oldPath} (đã xóa)`
              : newPath;
        out.push({ type: "file", text: display });
        i++;
        continue;
      }
      out.push({ type: "file", text: line });
      continue;
    }
    if (!inHunk && line.startsWith("+++ ")) {
      out.push({ type: "file", text: line.slice(4).split("\t")[0].replace(/^b\//, "") });
      continue;
    }
    const hunkMatch = /^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@(.*)$/.exec(line);
    if (hunkMatch) {
      oldLine = Number.parseInt(hunkMatch[1], 10);
      newLine = Number.parseInt(hunkMatch[3], 10);
      oldRemaining = Number(hunkMatch[2] ?? 1);
      newRemaining = Number(hunkMatch[4] ?? 1);
      deletionOnly = newRemaining === 0;
      out.push({ type: "hunk", text: line });
      continue;
    }
    if (inHunk && line.startsWith("-")) {
      oldRemaining--;
      out.push({ type: "del", text: line.slice(1), oldNum: oldLine, newNum: null,
        path, reviewLine: deletionOnly ? oldLine : undefined });
      oldLine++;
      continue;
    }
    if (inHunk && line.startsWith("+")) {
      newRemaining--;
      out.push({ type: "add", text: line.slice(1), oldNum: null, newNum: newLine, path, reviewLine: newLine });
      newLine++;
      continue;
    }
    if (line === "\\ No newline at end of file" || (!line && i === rawLines.length - 1)) continue;
    if (inHunk && line.startsWith(" ")) {
      oldRemaining--;
      newRemaining--;
      out.push({ type: "ctx", text: line.slice(1), oldNum: oldLine++, newNum: newLine, path, reviewLine: newLine });
      newLine++;
    } else if (!inHunk) {
      out.push({ type: "ctx", text: line });
    }

  }
  return out;
}

type SplitRow =
  | { kind: "banner"; type: "file" | "hunk"; text: string }
  | { kind: "pair"; left: DiffLine | null; right: DiffLine | null };

function buildSideBySideRows(lines: DiffLine[]): SplitRow[] {
  const rows: SplitRow[] = [];
  let i = 0;
  while (i < lines.length) {
    const cur = lines[i];
    if (cur.type === "file" || cur.type === "hunk") {
      rows.push({ kind: "banner", type: cur.type, text: cur.text });
      i++;
      continue;
    }
    if (cur.type === "ctx") {
      rows.push({ kind: "pair", left: cur, right: cur });
      i++;
      continue;
    }
    const dels: DiffLine[] = [];
    while (i < lines.length && lines[i].type === "del") {
      dels.push(lines[i]);
      i++;
    }
    const adds: DiffLine[] = [];
    while (i < lines.length && lines[i].type === "add") {
      adds.push(lines[i]);
      i++;
    }
    const maxLen = Math.max(dels.length, adds.length);
    for (let k = 0; k < maxLen; k++) {
      rows.push({
        kind: "pair",
        left: dels[k] ?? null,
        right: adds[k] ?? null,
      });
    }
  }
  return rows;
}

export function DiffViewer({
  diff,
  defaultMode = "unified",
  allowSplitToggle = false,
  findings = [],
  focusFinding,
  onOpenFile,
}: {
  diff: string;
  defaultMode?: "unified" | "split";
  allowSplitToggle?: boolean;
  findings?: ReviewFinding[];
  focusFinding?: ReviewFinding | null;
  onOpenFile?: (path: string, first?: number, last?: number) => void;
}) {
  const [mode, setMode] = useState<"unified" | "split">(defaultMode);
  const lines = useMemo(() => parseUnifiedDiff(diff), [diff]);
  const splitRows = useMemo(() => buildSideBySideRows(lines), [lines]);

  const container = useRef<HTMLDivElement>(null);
  const keyFor = (path: string, line: number) => `${path}:${line}`;
  const keyForLine = (line: DiffLine | null) =>
    line?.path && line.reviewLine !== undefined ? keyFor(line.path, line.reviewLine) : undefined;
  const grouped = useMemo(() => {
    const byLine = new Map<string, ReviewFinding[]>();
    for (const finding of findings) {
      const key = keyFor(finding.file, finding.line);
      byLine.set(key, [...(byLine.get(key) ?? []), finding]);
    }
    return byLine;
  }, [findings]);
  const selected = focusFinding ? keyFor(focusFinding.file, focusFinding.line) : undefined;
  useEffect(() => {
    if (!selected) return;
    const target = [...(container.current?.querySelectorAll<HTMLElement>("[data-review-line]") ?? [])]
      .find(row => row.dataset.reviewLine === selected);
    target?.scrollIntoView({ block: "nearest", inline: "nearest" });
    target?.focus({ preventScroll: true });
  }, [focusFinding, mode, selected]);

  const anchor = (line: DiffLine | null) => {
    const key = keyForLine(line);
    return key && grouped.has(key) ? {
      "data-review-line": key,
      "data-review-selected": key === selected ? "true" : undefined,
      tabIndex: -1,
    } : {};
  };
  const notes = (line: DiffLine | null) => (grouped.get(keyForLine(line) ?? "") ?? []).map((finding, index) => (
    <div className="agy-diff-review-note" key={index}>
      <span><strong>{finding.severity}</strong> · {finding.message}</span>
      {onOpenFile && line?.newNum && (
        <button type="button" className="review-location" onClick={() => onOpenFile(finding.file, finding.line, finding.line)}>
          Open source
        </button>
      )}
    </div>
  ));

  return (
    <div className="agy-diff-viewer" ref={container}>
      {allowSplitToggle && (
        <div className="agy-diff-toolbar">
          <div className="cc-trace-tabs" role="tablist" aria-label="Diff view mode">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "split"}
              className={`cc-trace-tab ${mode === "split" ? "is-active" : ""}`}
              onClick={() => setMode("split")}
            >
              Trước / Sau
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "unified"}
              className={`cc-trace-tab ${mode === "unified" ? "is-active" : ""}`}
              onClick={() => setMode("unified")}
            >
              Unified Diff
            </button>
          </div>
        </div>
      )}

      {mode === "split" ? (
        <div className="agy-diff-split">
          <div className="agy-diff-split-head">
            <span>Trước thay đổi</span>
            <span>Sau thay đổi</span>
          </div>
          <div className="agy-diff-split-body">
            {splitRows.map((row, idx) =>
              row.kind === "banner" ? (
                <div key={idx} className={`agy-diff-banner is-${row.type}`}>
                  <code>{row.text}</code>
                </div>
              ) : (
                <div key={idx} className="agy-diff-split-row">
                  <div className={`agy-diff-cell is-${row.left?.type ?? "empty"}`} {...(row.left?.type === "del" ? anchor(row.left) : {})}>
                    <span className="agy-diff-ln">{row.left?.oldNum ?? ""}</span>
                    <span className="agy-diff-sign">{row.left?.type === "del" ? "-" : ""}</span>
                    <code className="agy-diff-code">{row.left?.text ?? ""}</code>
                    {row.left?.type === "del" && notes(row.left)}
                  </div>
                  <div className={`agy-diff-cell is-${row.right?.type ?? "empty"}`} {...anchor(row.right)}>
                    <span className="agy-diff-ln">{row.right?.newNum ?? ""}</span>
                    <span className="agy-diff-sign">{row.right?.type === "add" ? "+" : ""}</span>
                    <code className="agy-diff-code">{row.right?.text ?? ""}</code>
                    {notes(row.right)}
                  </div>
                </div>
              ),
            )}
          </div>
        </div>
      ) : (
        <div className="agy-diff-unified">
          {lines.map((line, idx) => (
            <div key={idx} className={`agy-diff-line is-${line.type}`} {...anchor(line)}>
              <span className="agy-diff-ln">{line.oldNum ?? ""}</span>
              <span className="agy-diff-ln">{line.newNum ?? ""}</span>
              <span className="agy-diff-sign">
                {line.type === "del" ? "-" : line.type === "add" ? "+" : ""}
              </span>
              <code className="agy-diff-code">{line.text || " "}</code>
              {notes(line)}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
