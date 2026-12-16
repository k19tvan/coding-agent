# UC-04 · bộ nhớ qua phiên mới

Repo fixture riêng: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/memory-browser`.

## Tin nhắn và thao tác nguyên văn

Quy ước nhập trong form Key/Value, không phải chat:

````text
python_naming
````

````text
All new production functions in this repository must have names starting with memo_. Pytest test functions keep test_ names. Never print; return values instead.
````

Title:

````text
Add greeting helper
````

Description gửi ở trang Feature tasks của phiên mới (không nhắc lại quy ước):

````text
Add a pure greeting function to helpers.py. Given a person's name, return 'Hello, NAME!'. Reject blank names with ValueError. Add pytest tests and run them. Preserve the existing baseline test.
````

1. Open exact localhost memory UI for isolated fixture; enter Key and Value; Save.
2. Click Delete python_naming; observe empty conventions; reload to verify deletion is persistent.
3. Re-save convention for the subsequent new browser session, then close the first page.
4. New browser page → Feature tasks → submit Title and Description above WITHOUT repeating the saved naming convention → Start task.

Kỳ vọng: Save/Delete tồn tại qua reload; task mới nạp memory và thực sự đặt tên hàm production bắt đầu memo_, không print, test pass.
