# UC-02 · flow-format · Chưa đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Phản hồi nguyên văn lưu trong kết quả backend

```
In `sqlparse.format`, the function calls `formatter.build_filter_stack` by passing two arguments:
1. A `FilterStack` instance, which is created using `engine.FilterStack()` `sqlparse/__init__.py:L46-L69`.
2. A dictionary of `options` that have been processed by `formatter.validate_options(options)` `sqlparse/__init__.py:L46-L69`.
```

## Đầu ra thực tế và kết quả chấm

```json
{
  "run_id": "df405041-fb0d-4af4-9b6c-70e3a26663ca",
  "status": "completed",
  "top_citations": [
    "sqlparse/__init__.py:L46-L69"
  ],
  "citations": [
    {
      "file_path": "sqlparse/__init__.py",
      "start_line": 46,
      "end_line": 69,
      "snippet": "def format(sql: str, encoding: str | None = None, **options: Any) -> str:\n    \"\"\"Format *sql* according to *options*.\n\n    Available options are documented in :ref:`formatting`.\n\n    In addition to the formatting options this function accepts the\n    keyword \"encoding\" which determines the encoding of the statement.\n\n    :returns: The formatted SQL statement as string.\n    \"\"\"\n    stack = engine.FilterStack()\n    options = formatter.validate_options(options)\n    stack = formatter.build_filter_stack(stack, options)\n    stack.postprocess.append(filters.SerializerUnicode())\n    return \"\".join(stack.run(sql, encoding))\n\n\ndef split(\n    sql: str, encoding: str | None = None, strip_semicolon: bool = False\n) -> list[str]:\n    \"\"\"Split *sql* into single statements.\n\n    :param sql: A string containing one or more SQL statements.\n    :param encoding: The encoding of the statement (optional)."
    }
  ]
}
```

## Đối chiếu kỳ vọng

Ca chính thức thiếu bằng chứng về phần triển khai. Câu trả lời nguyên văn bên trên thuộc lượt bổ sung. Xem danh sách nguồn của từng lượt trước khi đối chiếu.

## Kết quả lượt trước

```json
{
  "run_id": "063e65c0-5e95-4a55-a670-215d2878e3d4",
  "retrieved": [
    "sqlparse/__init__.py:L46-L69"
  ],
  "recall_at_5": 0.5,
  "emitted_citations": 1,
  "valid_citations": 1,
  "indexed_paths": null,
  "insufficient_evidence": false
}
```

[Báo cáo lượt trước](../../evidence/report_20261216T140901_460a4d.json)

## Ghi chú của lượt review trước

Hai lượt model thật đều chỉ đưa `sqlparse/__init__.py:L46-L69` vào nguồn chấm và trích dẫn đoạn này hợp lệ. Nguồn không bao gồm phần triển khai `build_filter_stack` trong `sqlparse/formatter.py`, nên Recall@5 của ca là **0,50**. Recall@5 đo được cho suite vẫn trên ngưỡng 0,80. [Trace lượt đầu](../../evidence/traces/20261216T140901_460a4d/uc02/flow-format.json) · [Lượt chạy lại](../../evidence/uc02-live-retry.json)

Khi gọi riêng bộ xếp hạng trước bước sinh đáp án, cả hai nguồn nằm trong top 5. Bằng chứng thiếu ở đầu ra live. [Kết quả đo bộ xếp hạng](../../evidence/uc02-retriever-top5.json)

[Báo cáo gốc](../../evidence/uc02-documented-replay.json) · [Trace](../../evidence/traces/documented-replay/uc02/flow-format.json)
