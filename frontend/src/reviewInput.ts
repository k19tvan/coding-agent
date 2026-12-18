const reviewPrefix = /^\/review(?:\s+|$)/i;

// The backend still validates paths, hunk coordinates and line counts.
export function reviewDiffFromChat(command: string): string {
  let text = command.replace(/\r\n?/g, "\n").trimStart().replace(reviewPrefix, "");

  // A menu selection may already have inserted /review before a pasted example.
  // Only unwrap a complete Markdown block. Never extract a patch from prose.
  text = text.replace(reviewPrefix, "");
  if (/^```(?:diff|patch|text)?[ \t]*\n/i.test(text)) {
    const block = text.trimEnd().split("\n");
    if (block.at(-1)?.trim() === "```") {
      text = block.slice(1, -1).join("\n").trimStart().replace(reviewPrefix, "");
    }
  }

  // The command consumed the first line's indentation. Use the +++ header to
  // recover a common clipboard margin, without trimming individual code lines.
  const rows = text.split("\n");
  while (rows.at(-1) === "") rows.pop();
  const header = rows.findIndex((row, i) =>
    i > 0 && /^\s*--- /.test(rows[i - 1]) && /^\s*\+\+\+ /.test(row));
  const margin = rows[header]?.match(/^[ \t\u00a0]+/)?.[0];
  if (margin && rows.slice(1).every(row => row.startsWith(margin))) {
    for (let i = 1; i < rows.length; i++) rows[i] = rows[i].slice(margin.length);
    while (rows.at(-1) === "") rows.pop();
  }
  return rows.join("\n") + (text.endsWith("\n") ? "\n" : "");
}

export function reviewInputError(message: string): string {
  switch (message) {
    case "Expected unified diff file headers":
      return "Sai tiêu đề bản diff. Đặt --- a/config.py và +++ b/config.py trên hai dòng riêng, thay config.py bằng tên tệp cần review. Bỏ lời mô tả và dòng trống ngoài bản diff.";
    case "Incomplete unified diff hunk":
    case "Hunk size disagrees with its header":
    case "Expected at least one text hunk per file":
      return "Kiểm tra dòng @@ và số dòng thay đổi. Giữ dấu - trước dòng xóa, dấu + trước dòng thêm và một khoảng trắng trước dòng giữ nguyên.";
    case "Provide a unified diff between 1 and 100,000 characters.":
      return "Sau /review, hãy dán bản diff đầy đủ, tối đa 100.000 ký tự.";
    default:
      return message;
  }
}
