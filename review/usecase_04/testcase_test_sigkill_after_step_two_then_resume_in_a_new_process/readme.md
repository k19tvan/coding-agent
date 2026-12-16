# UC-04 · test_sigkill_after_step_two_then_resume_in_a_new_process

## Repo và trạng thái ban đầu

Workspace tạm, dùng workflow test và test double.

Nguồn đầu vào [test_feature_agent.py](../../../backend/tests/unit/test_feature_agent.py).

## Đầu vào thực tế

```
tests/unit/test_feature_agent.py::test_sigkill_after_step_two_then_resume_in_a_new_process
```

## Cách chạy

```bash
LLM_PROVIDER=fake uv run --frozen pytest -q tests/unit/test_feature_agent.py::test_sigkill_after_step_two_then_resume_in_a_new_process
```

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Các assertion của selector phải pass.
