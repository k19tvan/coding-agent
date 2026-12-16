# UC-04 · test_two_consecutive_interruptions_keep_contract_and_lines

## Repo và trạng thái ban đầu

Workspace tạm, dùng workflow test và test double.

Nguồn đầu vào [test_feature_agent.py](../../../backend/tests/unit/test_feature_agent.py).

## Đầu vào thực tế

```
tests/unit/test_feature_agent.py::test_two_consecutive_interruptions_keep_contract_and_lines
```

## Cách chạy

```bash
LLM_PROVIDER=fake uv run --frozen pytest -q tests/unit/test_feature_agent.py::test_two_consecutive_interruptions_keep_contract_and_lines
```

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Các assertion của selector phải pass.
