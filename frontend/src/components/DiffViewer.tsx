import { useMemo, useState } from "react";

interface DiffLine {
  type: "file" | "hunk" | "del" | "add" | "ctx";
  text: string;
  oldNum?: number | null;
  newNum?: number | null;
}

function parseUnifiedDiff(diff: string): DiffLine[] {
  const rawLines = diff.split(/\r?\n/);
  const out: DiffLine[] = [];
  let oldLine = 0;
  let newLine = 0;

  for (let i = 0; i < rawLines.length; i++) {
    const line = rawLines[i];
    if (line.startsWith("diff --git ")) {
      continue;
    }
    if (line.startsWith("--- ")) {
      const next = rawLines[i + 1];
      if (next && next.startsWith("+++ ")) {
        const oldPath = line.slice(4).trim().replace(/^a\//, "");
        const newPath = next.slice(4).trim().replace(/^b\//, "");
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
    if (line.startsWith("+++ ")) {
      out.push({ type: "file", text: line.slice(4).trim().replace(/^b\//, "") });
      continue;
    }
    const hunkMatch = /^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@(.*)$/.exec(line);
    if (hunkMatch) {
      oldLine = Number.parseInt(hunkMatch[1], 10);
      newLine = Number.parseInt(hunkMatch[2], 10);
      out.push({ type: "hunk", text: line });
      continue;
    }
    if (line.startsWith("-")) {
      out.push({ type: "del", text: line.slice(1), oldNum: oldLine++, newNum: null });
      continue;
    }
    if (line.startsWith("+")) {
      out.push({ type: "add", text: line.slice(1), oldNum: null, newNum: newLine++ });
      continue;
    }
    if (line === "" && i === rawLines.length - 1) {
      continue;
    }
    const ctxText = line.startsWith(" ") ? line.slice(1) : line;
    out.push({
      type: "ctx",
      text: ctxText,
      oldNum: oldLine > 0 ? oldLine++ : null,
      newNum: newLine > 0 ? newLine++ : null,
    });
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
}: {
  diff: string;
  defaultMode?: "unified" | "split";
  allowSplitToggle?: boolean;
}) {
  const [mode, setMode] = useState<"unified" | "split">(defaultMode);
  const lines = useMemo(() => parseUnifiedDiff(diff), [diff]);
  const splitRows = useMemo(() => buildSideBySideRows(lines), [lines]);

  return (
    <div className="agy-diff-viewer">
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
                  <div className={`agy-diff-cell is-${row.left?.type ?? "empty"}`}>
                    <span className="agy-diff-ln">{row.left?.oldNum ?? ""}</span>
                    <span className="agy-diff-sign">{row.left?.type === "del" ? "-" : ""}</span>
                    <code className="agy-diff-code">{row.left?.text ?? ""}</code>
                  </div>
                  <div className={`agy-diff-cell is-${row.right?.type ?? "empty"}`}>
                    <span className="agy-diff-ln">{row.right?.newNum ?? ""}</span>
                    <span className="agy-diff-sign">{row.right?.type === "add" ? "+" : ""}</span>
                    <code className="agy-diff-code">{row.right?.text ?? ""}</code>
                  </div>
                </div>
              ),
            )}
          </div>
        </div>
      ) : (
        <div className="agy-diff-unified">
          {lines.map((line, idx) => (
            <div key={idx} className={`agy-diff-line is-${line.type}`}>
              <span className="agy-diff-ln">{line.oldNum ?? ""}</span>
              <span className="agy-diff-ln">{line.newNum ?? ""}</span>
              <span className="agy-diff-sign">
                {line.type === "del" ? "-" : line.type === "add" ? "+" : ""}
              </span>
              <code className="agy-diff-code">{line.text || " "}</code>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
