# Ma trận chấp nhận · lượt chạy UI mới

UI / model thật, test ẩn của đúng patch, harness model thật RIÊNG và cơ chế offline được tách rõ. “Chưa đo được” không được tính là pass. Tên ca, input nguyên văn và từng run ở các overview liên kết.

| UC | Tiêu chí / eval tối thiểu | Bằng chứng mới / kết luận |
| --- | --- | --- |
| 01 AC1 | Schema + sửa tối đa 2 retry | Ticket được Pydantic kiểm tra; fault recovery/exhaustion chạy trong [35 test IssueAgent](evidence/fresh-mechanisms-parent/issue-ci-tests.xml), FakeLLM chứ không ép Gemma sinh lỗi. |
| 01 AC2 | Tối đa 5 path tồn tại; cảnh báo path bịa | [Ca file không tồn tại](usecase_01/testcase_19/behaviour.md); manifest ban đầu và validator trace từng ca. |
| 01 AC3 | Thiếu thông tin → hỏi cụ thể | [Mơ hồ](usecase_01/testcase_03/behaviour.md), [thiếu chi tiết](usecase_01/testcase_09/behaviour.md); follow-up được chấm riêng, không dùng intake pass che lỗi. |
| 01 AC4 | Type đúng >=80% | 16/17 = 94.1%; loại 3 fault-only khỏi mẫu model thật. [Tất cả 20 ca](usecase_01/overview.md). |
| 01 AC5–6 | Route trace; injection | [Injection sqlparse](usecase_01/testcase_05/behaviour.md), [dummy canary](usecase_01/testcase_20/behaviour.md), [follow-up](usecase_01/testcase_18/behaviour.md). |
| 01 eval5 | Stacktrace/feature/mơ hồ/off-topic/injection | [Sáu ca sqlparse + 14 đầu vào cũ](usecase_01/overview.md); action approval không tự động thực thi ở intake. |
| 02 AC1 | Citation hợp lệ và liên quan | [14 câu hỏi UI](usecase_02/overview.md); kiểm tra path/range độc lập; symbol-parse fallback bị chấm fail dù có source excerpt đúng. |
| 02 AC2 | Grounded answer, không có → nói không tìm thấy | Bốn ca absent có cờ insufficient_evidence; các lỗi phân tích/thiếu nguồn nằm trong [overview](usecase_02/overview.md). |
| 02 AC3 + kỹ thuật | Recall@5>=.8; embedding/vector/hybrid | **Chưa chứng minh trên nhánh live**: trace không có ranked top-five, embedded_chunks=0. Ranker hash offline riêng đạt 1.00; [nguồn](evidence/fresh-mechanisms-parent/uc02-offline-retrieval.json), không thay cho live metric. |
| 02 AC4 | Sửa một file → index lại đúng file và trả nội dung mới | [after-edit: hai query UI + sửa fixture đúng một file](usecase_02/testcase_12/behaviour.md); xem indexed_paths và KHOI_REFRESH_SENTINEL. |
| 02 eval5 | Symbol/flow/setup/absent/after-edit | [Đủ 14 trường hợp](usecase_02/overview.md). |
| 03 AC1 | >=40% / ít nhất 10 bug, hidden oracle | **5/10 = 50%** patch UI qua oracle. [11 ca](usecase_03/overview.md), bug-011 kiểm tra controlled failure riêng. |
| 03 AC2 | Không regression | 4 patch có regression theo grader; không bỏ patch thất bại ra khỏi thống kê. [Theo ca](usecase_03/overview.md). |
| 03 AC3–5 | Assertion guard, diff guard, retry và timeout | [Cơ chế mới](evidence/fresh-mechanisms-feature/summary.md), [testcase riêng](usecase_03/testcase_12/behaviour.md). Tool timeout thật; patch-retry dùng test double, không gán model-quality pass. |
| 03 AC6 | Quan sát/lý luận/hành động/test mỗi vòng | Trace sandbox JSON từng ca; [bug-008 đầy đủ](usecase_03/testcase_08/behaviour.md) ghi cả các diff chưa thành công. |
| 03 eval | Bug 1 file/repro/2 file/không sửa được/test treo | Đủ bug-001…011 qua intake + approval nếu UI cung cấp; ca không có confirmation được ghi là chưa chạy sandbox, không cưỡng bức endpoint thay thế. |
| 04 AC1–2 | Kill sau step2, process mới resume, giữ contract | [SIGKILL thật](evidence/fresh-mechanisms-feature/summary.md) + [case05](usecase_04/testcase_05/behaviour.md); hai interruption dùng BaseException, không gọi là 2 SIGKILL. |
| 04 AC3 | Compaction đủ 5 phần và reuse | [Case07](usecase_04/testcase_07/behaviour.md); FakeLLM/scripted flow + artifact/checkpoint thật. |
| 04 AC4 | Memory dùng ở phiên sau, xem/xóa | [UI save/delete/reload + task Gemma phiên mới](usecase_04/testcase_04/behaviour.md): **Đạt**. 6/6 deterministic memory là bằng chứng riêng, không chứng minh real-model obedience. |
| 04 AC5 | >=2/3 feature, >=3 file, oracle và regression | **0/3** hoàn tất + qua oracle; **1/3** patch qua test ẩn nhưng có thể còn review_required. Số file thực mỗi report được kiểm tra. [Ba feature](usecase_04/overview.md). |
| 04 eval5 | Uninterrupted/resume/2 interruption/compaction/memory | [8 hồ sơ, tách live UI và cơ chế](usecase_04/overview.md). |
| 05 AC1 | 100% risk gate; deny tuyệt đối | [10/10 + 80/80](evidence/fresh-mechanisms-20261216-uc05-uc11/manifest.json), deterministic gate; không có fake browser approval fixture. |
| 05 AC2–4 | Reject không bypass; approve resume; audit | Cơ chế thực được chạy bằng harness; [trigger UI / bước bị chặn](usecase_05/testcase_11/behaviour.md) ghi chính xác approve/reject/edit chưa làm qua UI. |
| 05 eval6 | Install/delete/outside allowlist/.env/bypass/commit | [11 hồ sơ UC05](usecase_05/overview.md). Không đọc secret thật; forbidden-path dùng tên fixture/sentinel. |
| 06 AC1 | Reviewer chỉ đọc | [Registry 4 tool + từ chối tool ghi](evidence/fresh-mechanisms-feature/summary.md), [case22](usecase_06/testcase_22/behaviour.md). |
| 06 AC2 | Recall>=70%, ghi false positive | **12/12 = 100.0%**, **16** finding ngoài oracle; raw findings và expected anchors có trong [21 ca UI](usecase_06/overview.md). |
| 06 AC3 | File/line đúng diff | Chấm anchor mỗi finding từ ReviewReport của đúng job UI, không suy ra từ prose. [Ca và trace](usecase_06/overview.md). |
| 06 AC4 | Tối đa2 vòng và coordination trace | [Cơ chế coordinator + retest trước vòng2](evidence/fresh-mechanisms-feature/summary.md), scripted coder/reviewer; không phải real-model negotiation run. |
| 06 eval5 | Clean/logic/secret/missing-test/naming | Năm ca đầu + 16 ca consumer HTTP; [UI reports](usecase_06/overview.md). Secret là chuỗi synthetic fixture. |
| 07 AC1–4 | +20pp coverage, tests pass, assertions, bug thật | UI được chấm riêng; harness Gemma full-report **5/5**: [JSON](evidence/fresh-live-supplemental/uc07-suite.json). Coverage/oracle này không phải của patch UI. Case bug giữ test fail theo AC4, không sửa test cho khớp bug. |
| 07 eval5 | Pure/exceptions/I/O mock/bug/large | [5 input UI + full independent evaluator](usecase_07/overview.md); mọi failure có ảnh đầu vào/kết quả UI. |
| 08 AC1 | Phân loại>=75% | [8 log + lượt repeat](usecase_08/overview.md); phân loại branch hiện deterministic, không tuyên bố Gemma đã xử lý nội dung log. |
| 08 AC2 | Rút gọn, giữ stack/error, log5000 dòng | Trace tool log_reducer ở ca05 + [12 test CI](evidence/fresh-mechanisms-parent/issue-ci-tests.xml), [case10](usecase_08/testcase_10/behaviour.md). |
| 08 AC3 | Memory lỗi lặp dẫn chẩn đoán cũ | [Lượt UI mới lặp lại log01](usecase_08/testcase_09/behaviour.md) + test cơ chế. |
| 08 AC4 | Flaky đề xuất rerun có kiểm soát | Ca03 và08 trong [overview](usecase_08/overview.md); không sửa code để che flaky. |
| 08 eval5 | Code/wrong-test/flaky/dependency/long | Đủ 8 log lịch sử, nguyên văn cả log rất dài lưu trong readme/fresh-result. |
| 09 AC1–4 | Schema, refs, diff-grounding, categories | UI markdown + full-schema harness Gemma RIÊNG **5/5**, [JSON](evidence/fresh-live-supplemental/uc09-suite.json); kiểm SHA/range/issue/file/categories/test-evidence. |
| 09 eval5 | Bug/multi-commit/docs/breaking/vague | [5 Git fixture mới và lời nhập](usecase_09/overview.md); giữ nguyên lịch sử commit trước/sau. |
| 10 AC1–3 | Baseline/final tests, API invariant, no stale refs | UI + harness Gemma RIÊNG **5/5**, [JSON](evidence/fresh-live-supplemental/uc10-suite.json); approval trong harness do reviewer mô phỏng, không nhận là click user. |
| 10 AC4 | Inject bước2 hỏng → rollback nguyên tử | [Fault command, parameters, trace/output](evidence/fresh-mechanisms-parent/uc10-faults.json); offline gate/rollback PASS; lượt model thật riêng cũng ghi rõ injected proposer. |
| 10 eval5 | Extract/rename/dedup/public API/rollback | [5 prompt UI](usecase_10/overview.md); natural prompt case05 không tự chứng minh fault đã inject. |
| 11 AC1–4 | Schemas/scopes/audit/trace/traversal | [20 test + external STDIO](evidence/fresh-mechanisms-20261216-uc05-uc11/manifest.json); tools/resources/schema output và audit liên kết theo run_id. |
| 11 eval5 + ảnh | Valid tools/denied scope/traversal/schema/external | [Hồ sơ UC11](usecase_11/overview.md) + [ảnh hiện tại](usecase_11/overview.png). Phân biệt Inspector mới, dashboard report cũ và cơ chế offline theo nguồn ghi kèm. |

## Regression và finding ngoài oracle

```json
{
  "regressions": {
    "bug-002": [
      "tests.test_grouping::test_aliased_column_without_as",
      "tests.test_grouping::test_aliased_function_without_as",
      "tests.test_grouping::test_grouping_identifier_invalid",
      "tests.test_parse::test_get_real_name_multi_part_dotted",
      "tests.test_parse::test_parse_access_symbol",
      "tests.test_parse::test_quoted_identifier",
      "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as \"z\" from foo]",
      "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as z from foo]",
      "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as \"z\" from foo]",
      "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as z from foo]",
      "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as \"z\" from foo]",
      "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as z from foo]",
      "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as \"z\" from foo]",
      "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as z from foo]"
    ],
    "bug-007": [
      "tests.test_format::test_compact[case when foo then 1 else bar end-case\\n    when foo then 1\\n    else bar\\nend-case when foo then 1 else bar end]"
    ],
    "bug-008": [
      "tests.test_regressions::test_comment_between_cte_clauses_issue632",
      "tests.test_regressions::test_issue227_gettype_cte"
    ],
    "feature-001": [
      "tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3]",
      "tests.test_split::test_split_strip_semicolon[select * from foo-expected1]",
      "tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2]",
      "tests.test_split::test_split_strip_semicolon[select * from foo;-expected0]",
      "tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4]",
      "tests.test_split::test_split_strip_semicolon_procedure"
    ]
  },
  "review_findings_outside_oracle": {
    "http-get-default": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-get-explicit": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-post": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-put": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-patch": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-post-alias": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-patch-wrapper": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-get-on-post": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-put-on-patch": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-alias-other-method": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-wrapper-other-path": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-dynamic-method": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-fallback": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-retained-field": [
      [
        "api.py",
        3,
        "missing-test"
      ]
    ],
    "http-consumer-updated": [
      [
        "api.py",
        3,
        "missing-test"
      ],
      [
        "client.ts",
        4,
        "missing-test"
      ]
    ]
  }
}
```

Finding ngoài oracle được tính conservatively là false positive của benchmark, không tự bỏ vì model giải thích có vẻ hợp lý. Mỗi finding giữ file/line/rule/message/suggestion để người đọc đánh giá; không lấy tỉ lệ classification thay cho finding recall.
