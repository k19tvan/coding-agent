import { useRef, useState } from "react";
import { resetDemo } from "../api";
import "./ResetDemo.css";

type Props = { locked: boolean; onReset: () => void };

export function ResetDemo({ locked, onReset }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [count, setCount] = useState<number | null>(null);

  async function confirm() {
    if (locked || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await resetDemo();
      setCount(result.file_count);
      onReset();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể khôi phục demo-2.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" className="reset-demo-button" disabled={locked || busy}
        aria-label="Reset Demo" title="Reset Demo · Khôi phục demo-2"
        onClick={() => {
          setCount(null);
          setError("");
          dialog.current?.showModal();
        }}>
        <svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor"
          strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M3 3v5h5M3.5 8a7 7 0 1 1 .6 5.3" />
        </svg>
        Reset
      </button>
      <dialog ref={dialog} className="demo-confirm" aria-labelledby="demo-title"
        aria-describedby="demo-description" onCancel={event => { if (busy) event.preventDefault(); }}>
        <h2 id="demo-title">{count === null ? "Khôi phục demo-2?" : "Đã khôi phục demo-2"}</h2>
        {count === null ? (
          <>
            <p id="demo-description">Thao tác này sẽ xóa các chỉnh sửa, tệp mới và commit bạn đã tạo
              trong <strong>demo-2</strong> của tài khoản này. Mọi chat dùng thư mục này sẽ thấy lại bản mẫu.</p>
            <p>Lịch sử chat và các thư mục khác vẫn được giữ nguyên. Nếu cần lưu mã hiện tại, hãy hủy và tải ZIP trước.</p>
            {error && <p role="alert">{error}</p>}
            <div className="demo-actions">
              <button type="button" disabled={busy} onClick={() => dialog.current?.close()}>Hủy</button>
              <button type="button" className="demo-confirm-reset" disabled={locked || busy} onClick={confirm}>
                {busy ? "Đang khôi phục…" : "Khôi phục demo-2"}
              </button>
            </div>
          </>
        ) : (
          <>
            <p id="demo-description" role="status">Đã khôi phục {count} tệp và 2 commit mẫu.
              Bấm dấu + cạnh demo-2 để bắt đầu chat mới với mã nguồn ban đầu.</p>
            <div className="demo-actions">
              <button type="button" onClick={() => dialog.current?.close()}>Đóng</button>
            </div>
          </>
        )}
      </dialog>
    </>
  );
}
