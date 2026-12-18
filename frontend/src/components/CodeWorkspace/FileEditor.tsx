import { useEffect, useRef, useState } from "react";
import { basicSetup } from "codemirror";
import { EditorView, keymap } from "@codemirror/view";
import { Compartment, EditorState, Text } from "@codemirror/state";
import { indentWithTab } from "@codemirror/commands";
import { LanguageDescription } from "@codemirror/language";
import { languages } from "@codemirror/language-data";
import { oneDark } from "@codemirror/theme-one-dark";
import { ApiError, saveRepoFile } from "../../api";
import { resolveFileHandle } from "../../browserBridge";
import { FileChangedError, saveLocalText } from "../../browserEdit";
import { canEditLocalText } from "../../repoUpload";
import { workspaceRequestSignal } from "../../authContext";
import type { OpenFileTab } from "../../types";
import "./FileEditor.css";

interface Props {
  file: OpenFileTab;
  sessionId: string;
  uploaded: boolean;
  browserRoot?: FileSystemDirectoryHandle;
  onSaved: (file: OpenFileTab) => void;
  onClose: (reload: boolean) => void;
}

export default function FileEditor({ file, sessionId, uploaded, browserRoot, onSaved, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const mount = useRef<HTMLDivElement>(null);
  const editor = useRef<EditorView | null>(null);
  const [initialDoc] = useState(() => Text.of((file.content ?? "").replace(/^\uFEFF/, "").split("\n")));
  const baseline = useRef(initialDoc);
  const version = useRef(file.edit_version!);
  const saving = useRef(false);
  const [dirty, setDirty] = useState(false);
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "conflict" | "error">("idle");
  const [error, setError] = useState("");
  const [position, setPosition] = useState({ line: 1, column: 1 });
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const modal = dialog.current!;
    modal.showModal();
    const language = new Compartment();
    const view = new EditorView({
      parent: mount.current!,
      doc: baseline.current,
      extensions: [
        basicSetup, keymap.of([indentWithTab]), EditorState.tabSize.of(4),
        document.documentElement.dataset.theme === "dark" ? oneDark : [],
        EditorView.contentAttributes.of({ "aria-label": "Edit " + file.name, spellcheck: "false" }),
        language.of([]),
        EditorView.updateListener.of(update => {
          if (update.docChanged) {
            setDirty(!update.state.doc.eq(baseline.current));
            setCopied(false);
            setStatus(prev => prev === "saved" || prev === "error" ? "idle" : prev);
          }
          if (update.selectionSet || update.docChanged) {
            const head = update.state.selection.main.head;
            const line = update.state.doc.lineAt(head);
            setPosition({ line: line.number, column: head - line.from + 1 });
          }
        }),
      ],
    });
    editor.current = view;
    view.focus();
    const syntax = LanguageDescription.matchFilename(languages, file.name);
    void syntax?.load().then(extension => {
      if (editor.current === view) view.dispatch({ effects: language.reconfigure(extension) });
    }).catch(() => { /* Plain text editing still works if a language chunk is unavailable. */ });
    return () => {
      editor.current = null;
      view.destroy();
      modal.close();
    };
  }, [file.name]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = true; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const close = (reload: boolean) => {
    if (saving.current) return;
    if (dirty && !window.confirm("Bỏ các thay đổi chưa lưu trong " + file.name + "?")) return;
    onClose(reload || status === "conflict");
  };

  const copyDraft = async () => {
    const view = editor.current;
    if (!view) return;
    const draft = view.state.doc;
    try {
      await navigator.clipboard.writeText(draft.toString());
      setCopied(view.state.doc === draft);
    } catch {
      setError("Hãy chọn văn bản trong trình soạn thảo và dùng Ctrl+C hoặc ⌘C để sao chép.");
    }
  };

  const save = async () => {
    const view = editor.current;
    if (!view || !dirty || saving.current || status === "conflict") return;
    const snapshot = view.state.doc;
    const content = snapshot.toString();
    saving.current = true;
    setStatus("saving");
    setError("");
    try {
      const signal = workspaceRequestSignal();
      const result = browserRoot
        ? await saveLocalText(await resolveFileHandle(browserRoot, file.path), version.current, content,
            text => canEditLocalText(file.path, text), signal)
        : await saveRepoFile(sessionId, file.path, version.current, content);
      if (editor.current !== view) return;
      version.current = result.edit_version;
      baseline.current = snapshot;
      const changed = !view.state.doc.eq(snapshot);
      setDirty(changed);
      setStatus(changed ? "idle" : "saved");
      onSaved({ ...file, content, edit_version: result.edit_version, size: result.size, lines: content.split("\n").length });
    } catch (e) {
      const conflict = e instanceof FileChangedError ||
        (e instanceof ApiError && e.status === 409 && e.code !== "session_busy");
      setStatus(conflict ? "conflict" : "error");
      setError(e instanceof Error ? e.message : "Không lưu được tệp. Hãy thử lại.");
    } finally {
      saving.current = false;
    }
  };

  return (
    <dialog ref={dialog} className={`manual-editor${expanded ? " expanded" : ""}`} aria-label="Edit file"
      onCancel={e => { e.preventDefault(); close(false); }}
      onKeyDownCapture={e => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
          e.preventDefault();
          void save();
        }
      }}>
      <header>
        <strong title={file.path}>{file.path}</strong>
        {dirty && <span className="edit-dirty" aria-label="Unsaved changes" />}
        <button type="button" aria-label={expanded ? "Restore editor" : "Expand editor"} onClick={() => setExpanded(!expanded)}>
          <svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
            <path d={expanded ? "M8 2v6H2m10 10v-6h6M3 3l5 5m4 4 5 5" : "M3 8V3h5m4 14h5v-5M3 3l5 5m4 4 5 5"} />
          </svg>
        </button>
        <button type="button" disabled={status === "saving"} onClick={() => close(false)}>{dirty ? "Cancel" : "Close"}</button>
        <button type="button" className="edit-save" title="Save (Ctrl+S / ⌘S)" disabled={!dirty || status === "saving" || status === "conflict"} onClick={() => void save()}>
          {status === "saving" ? "Saving…" : "Save"}
        </button>
      </header>
      {(status === "conflict" || status === "error") && <div className="edit-error" role="alert">
        <span>{error}</span>
        <button type="button" onClick={() => void copyDraft()}>{copied ? "Copied" : "Copy draft"}</button>
        {status === "conflict" && <button type="button" onClick={() => close(true)}>Reload file</button>}
      </div>}
      <div className="edit-buffer" ref={mount} />
      <footer>
        <span role="status">{dirty ? "Unsaved" : status === "saved" ? "Saved" : "Ctrl+S / ⌘S"}</span>
        <span>{browserRoot ? "Tệp gốc trên máy" : uploaded ? "Bản sao đã tải lên" : "Tệp trên máy chủ"}</span>
        <span>Ln {position.line}, Col {position.column}</span>
      </footer>
    </dialog>
  );
}
