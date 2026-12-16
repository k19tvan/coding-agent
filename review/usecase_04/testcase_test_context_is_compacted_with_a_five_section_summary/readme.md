# UC-04 · test_context_is_compacted_with_a_five_section_summary

## Repo và trạng thái ban đầu

Workspace tạm, dùng workflow test và test double.

Nguồn đầu vào [test_feature_agent.py](../../../backend/tests/unit/test_feature_agent.py).

## Đầu vào thực tế

```
tests/unit/test_feature_agent.py::test_context_is_compacted_with_a_five_section_summary
```

## Cách chạy

```bash
LLM_PROVIDER=fake uv run --frozen pytest -q tests/unit/test_feature_agent.py::test_context_is_compacted_with_a_five_section_summary
```

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Các assertion của selector phải pass.
