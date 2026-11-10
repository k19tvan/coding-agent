"""Interactive Agentic Setup Assistant for configuring real LLM environment variables.

Usage:
    uv run python setup_env.py
"""

from __future__ import annotations

import getpass
import sys
import time
from pathlib import Path

# Ensure UTF-8 output on Windows consoles
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ENV_PATH = Path(__file__).parent / ".env"

PROVIDERS = {
    "1": {
        "name": "OpenAI (GPT-4o, GPT-4o-mini)",
        "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "doc": "Dịch vụ chính thức của OpenAI (cần API key sk-proj-...)",
    },
    "2": {
        "name": "Google Gemini (Gemini 1.5 Flash / Pro)",
        "provider": "openai",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-1.5-flash",
        "doc": "Cổng OpenAI-compatible miễn phí từ Google AI Studio (API key AIzaSy...)",
    },
    "3": {
        "name": "OpenRouter (Gemini, Llama, Gemma, Claude...)",
        "provider": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "google/gemini-2.5-flash",
        "doc": "Cổng tích hợp đa mô hình (model ID dạng vendor/model, vd: google/gemini-2.5-flash hoặc google/gemma-4-26b-a4b-it:free)",
    },
    "4": {
        "name": "Server UIT (Đại học Công nghệ Thông tin)",
        "provider": "openai",
        "base_url": "https://llm.uit.edu.vn/gemma/v1",
        "default_model": "gemma-4-26b",
        "doc": "Cụm server nội bộ môn học SE373 (key sk-uit-...)",
    },
    "5": {
        "name": "Local Ollama / vLLM (Chạy offline trên máy)",
        "provider": "openai",
        "base_url": "http://localhost:11434/v1",
        "default_model": "qwen2.5-coder:7b",
        "doc": "Chạy mô hình cục bộ qua Ollama hoặc vLLM",
    },
    "6": {
        "name": "Tùy chỉnh Endpoint khác (Custom Base URL)",
        "provider": "openai",
        "base_url": "",
        "default_model": "",
        "doc": "Tự cấu hình Base URL và tên Model theo ý bạn",
    },
}


def print_banner():
    print("""
========================================================================
            [🤖] CODING AGENT • SETUP ASSISTANT [🤖]
         Thiết lập kết nối não bộ AI thật cho Coding Agent
========================================================================
    """)


def mask_key(key: str) -> str:
    if len(key) <= 8:
        return "********"
    return key[:4] + "*" * (len(key) - 8) + key[-4:]


def test_connection(provider: str, model: str, api_key: str, base_url: str) -> bool:
    print(f"\n📡 [Agent] Đang gửi tín hiệu kiểm tra kết nối tới: {base_url} ...")
    try:
        from agent_system.core.llm.client import LLMMessage, OpenAICompatibleClient

        client = OpenAICompatibleClient(
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout=15.0,
            max_tokens=50,
        )
        t0 = time.perf_counter()
        response = client.complete(
            [
                LLMMessage("system", "You are an AI assistant. Reply with only 'PONG'."),
                LLMMessage("user", "PING"),
            ]
        )
        dt = (time.perf_counter() - t0) * 1000
        reply = response.text.strip().replace("\n", " ")
        print(f"✨ [Agent] Kết nối THÀNH CÔNG trong {dt:.0f}ms! 🎉")
        print(f"💬 [Model phản hồi]: \"{reply}\"")
        return True
    except Exception as exc:
        err_msg = str(exc)
        print(f"⚠️ [Agent] Chưa thể kết nối thử: {err_msg}")
        if "not a valid model ID" in err_msg:
            print("💡 [Nguyên nhân]: Tên Model ID không hợp lệ trên OpenRouter.")
            print("   - OpenRouter yêu cầu định dạng: <vendor>/<model-name>")
            print("   - Ví dụ: 'google/gemini-2.5-flash', 'google/gemini-2.5-flash-lite'")
            print("   - Model miễn phí: 'google/gemma-4-26b-a4b-it:free'")
        elif "402" in err_msg or "credits" in err_msg:
            print("💡 [Nguyên nhân]: Lỗi giới hạn Credit/Token trên OpenRouter (HTTP 402).")
            print("   - API Key của bạn bị giới hạn hạn mức chi tiêu (Credit Limit) hoặc hết số dư.")
            print("   - Khắc phục 1: Truy cập OpenRouter Settings > Keys và nâng giới hạn Credit Limit của Key.")
            print("   - Khắc phục 2: Hoặc chọn model MIỄN PHÍ (:free) như 'google/gemma-4-26b-a4b-it:free'.")
        elif "401" in err_msg or "Unauthorized" in err_msg:
            print("💡 [Nguyên nhân]: API Key không hợp lệ hoặc không có quyền truy cập.")
        else:
            print("💡 [Gợi ý]: Hãy kiểm tra lại API key, internet, hoặc địa chỉ Base URL.")
        choice = input("👉 Bạn có muốn vẫn lưu cấu hình này vào .env không? [Y/n]: ").strip().lower()
        return choice != "n"


def main():
    print_banner()
    print("👋 Chào bạn! Tôi là Agent điều phối thiết lập môi trường.")
    print("Tôi sẽ hướng dẫn bạn từng bước cấu hình mô hình AI thật cho dự án.\n")

    # 1. Chọn Provider
    print("📋 Bước 1/4: Chọn dịch vụ mô hình AI bạn muốn sử dụng:")
    for k, v in PROVIDERS.items():
        print(f"   [{k}] 🧠 {v['name']}")
        print(f"       └─ 💡 {v['doc']}")
    print()

    choice = input("👉 Nhập số lựa chọn của bạn (1-6, mặc định là 1): ").strip() or "1"
    selected = PROVIDERS.get(choice, PROVIDERS["1"])
    print(f"\n✅ Đã chọn dịch vụ: {selected['name']}\n")

    # 2. Base URL
    print("🌐 Bước 2/4: Địa chỉ Base URL Endpoint:")
    if choice == "6":
        base_url = input("👉 Nhập Base URL của bạn (vd: https://api.together.xyz/v1): ").strip()
    else:
        prompt_url = f"👉 Base URL [{selected['base_url']}]: "
        custom_url = input(prompt_url).strip()
        base_url = custom_url or selected["base_url"]
    print(f"✅ Base URL: {base_url}\n")

    # 3. Model
    print("🎯 Bước 3/4: Tên mô hình AI (Model ID):")
    default_m = selected["default_model"] or "gpt-4o-mini"
    custom_model = input(f"👉 Tên Model [{default_m}]: ").strip()
    model = custom_model or default_m
    if "openrouter.ai" in base_url and "/" not in model:
        print(f"⚠️ Chú ý: OpenRouter yêu cầu Model ID có tiền tố nhà cung cấp (ví dụ: google/{model}).")
        fix_vendor = input(f"👉 Bạn có muốn tự động chuyển thành 'google/{model}' không? [Y/n]: ").strip().lower()
        if fix_vendor != "n":
            model = f"google/{model}"
    print(f"✅ Model: {model}\n")

    # 4. API Key
    print("🔑 Bước 4/4: Khóa xác thực API Key:")
    print("💡 (Mẹo: Bạn có thể dán trực tiếp key vào đây)")
    api_key = input("👉 Nhập API Key: ").strip()

    if not api_key:
        print("⚠️ Chú ý: Bạn để trống API Key. Chế độ này chỉ hoạt động với Ollama local không cần key.")
    else:
        print(f"✅ Đã nhận key: {mask_key(api_key)}")

    # 5. Live Ping Test
    print("\n" + "─" * 64)
    should_test = input("🧪 Bạn có muốn tôi gửi 1 request test thử kết nối ngay bây giờ không? [Y/n]: ").strip().lower()
    if should_test != "n":
        ok = test_connection(selected["provider"], model, api_key, base_url)
        if not ok:
            print("\n❌ Đã hủy lưu cấu hình theo yêu cầu.")
            return

    # 6. Ghi file .env
    env_content = f"""# ==============================================================================
# Agentic Coding Agent - Environment Configuration (.env)
# Thiết lập bởi Setup Assistant 🤖 lúc {time.strftime('%Y-%m-%d %H:%M:%S')}
# ==============================================================================

# LLM Provider
LLM_PROVIDER={selected['provider']}

# Model Identifier
LLM_MODEL={model}

# API Key
LLM_API_KEY={api_key}

# Base URL Endpoint
LLM_BASE_URL={base_url}

# Timeout cho mỗi lượt suy luận (giây)
LLM_TIMEOUT_SECONDS=60

# Giới hạn số tokens trả về mỗi lượt suy luận (tránh tràn chi phí và lỗi HTTP 402 trên OpenRouter)
LLM_MAX_TOKENS=4096

# Thư mục repository mặc định cho Agent
DEFAULT_REPO_PATH=tests/fixtures/sample_repo
"""
    ENV_PATH.write_text(env_content, encoding="utf-8")

    print("\n" + "=" * 64)
    print(f"🎉 HOÀN TẤT THIẾT LẬP! Cấu hình đã được lưu an toàn tại:")
    print(f"   📁 {ENV_PATH}")
    print("=" * 64)
    print("\n🚀 CÁC BƯỚC TIẾP THEO BẠN CÓ THỂ CHẠY NGAY:")
    print("   1. Khởi động Web Server với AI thật:")
    print("      uv run issue-agent-server\n")
    print("   2. Hoặc chạy phân tích issue trực tiếp trên terminal:")
    print(f"      uv run issue-agent -t \"Lỗi chia 0\" -d \"divide(10, 0)\" -r tests/fixtures/sample_repo --trace\n")


if __name__ == "__main__":
    main()
