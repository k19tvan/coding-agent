"""Interactive Agentic Setup Assistant for configuring live LLM environment variables."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from agent_system.core.config import reload_config

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BACKEND_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_PATH = BACKEND_ROOT / ".env"

PROVIDERS = {
    "1": {
        "name": "OpenAI (GPT-4o, GPT-4o-mini)",
        "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "doc": "Dịch vụ chính thức của OpenAI (cần API key sk-proj-...)",
    },
    "2": {
        "name": "Google Gemini (Gemini 2.5 Flash / Pro)",
        "provider": "openai",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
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


def print_banner() -> None:
    print("""
========================================================================
            [🤖] CODING AGENT • SETUP ASSISTANT [🤖]
         Thiết lập kết nối não bộ AI thật cho Coding Agent
========================================================================
    """)


def mask_key(key: str) -> str:
    """Mask an API key for safe terminal display."""
    if len(key) <= 8:
        return "********"
    return key[:4] + "*" * (len(key) - 8) + key[-4:]


def test_connection(model: str, api_key: str, base_url: str) -> bool:
    """Send a minimal PING request to verify the LLM endpoint before starting."""
    print(f"\n📡 [Agent] Đang gửi tín hiệu kiểm tra kết nối tới: {base_url} ...")
    try:
        from agent_system.core.llm.client import LLMMessage, OpenAICompatibleClient

        client = OpenAICompatibleClient(
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout=15.0,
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
        choice = input("👉 Bạn có muốn tiếp tục dùng cấu hình này không? [Y/n]: ").strip().lower()
        return choice != "n"


def apply_runtime_env(
    *,
    provider: str,
    model: str,
    api_key: str,
    base_url: str,
    timeout_seconds: str = "60",
    max_tokens: str = "4096",
    default_repo_path: str = "tests/fixtures/sample_repo",
) -> None:
    """Apply LLM settings to current process os.environ and refresh Config."""
    os.environ["LLM_PROVIDER"] = provider
    os.environ["LLM_MODEL"] = model
    os.environ["LLM_API_KEY"] = api_key
    os.environ["LLM_BASE_URL"] = base_url
    os.environ.setdefault("LLM_TIMEOUT_SECONDS", timeout_seconds)
    os.environ.setdefault("LLM_MAX_TOKENS", max_tokens)
    os.environ.setdefault("DEFAULT_REPO_PATH", default_repo_path)
    reload_config()


def run_online_setup(*, default_save_env: bool = False, env_path: Path = DEFAULT_ENV_PATH) -> bool:
    """Prompt user for live LLM credentials, apply to os.environ, and optionally write .env."""
    print_banner()
    print("👋 Chào bạn! Tôi là Agent điều phối thiết lập môi trường.")
    print("Tôi sẽ hướng dẫn bạn từng bước cấu hình mô hình AI thật cho dự án.\n")

    # 1. Chọn Provider
    print("📋 Bước 1/4: Chọn dịch vụ mô hình AI bạn muốn sử dụng:")
    for k, v in PROVIDERS.items():
        print(f"   [{k}] 🧠 {v['name']}")
        print(f"       └─ 💡 {v['doc']}")
    print()

    choice = input("👉 Nhập số lựa chọn của bạn (1-6, mặc định là 3): ").strip() or "3"
    selected = PROVIDERS.get(choice, PROVIDERS["3"])
    print(f"\n✅ Đã chọn dịch vụ: {selected['name']}\n")

    # 2. Base URL
    print("🌐 Bước 2/4: Địa chỉ Base URL Endpoint:")
    if choice == "6":
        base_url = input("👉 Nhập Base URL của bạn (vd: https://api.together.xyz/v1): ").strip()
    else:
        custom_url = input(f"👉 Base URL [{selected['base_url']}]: ").strip()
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
    existing_key = os.getenv("LLM_API_KEY", "").strip()
    key_hint = f" (Enter để giữ key hiện tại {mask_key(existing_key)})" if existing_key else ""
    entered_key = input(f"👉 Nhập API Key{key_hint}: ").strip()
    api_key = entered_key or existing_key

    if not api_key:
        print("⚠️ Chú ý: Bạn để trống API Key. Chế độ này chỉ hoạt động với Ollama local không cần key.")
    else:
        print(f"✅ Đã nhận key: {mask_key(api_key)}")

    # 5. Live Ping Test
    print("\n" + "─" * 64)
    should_test = input("🧪 Bạn có muốn tôi gửi 1 request test thử kết nối ngay bây giờ không? [Y/n]: ").strip().lower()
    if should_test != "n":
        if not test_connection(model=model, api_key=api_key, base_url=base_url):
            print("\n❌ Đã hủy thiết lập theo yêu cầu.")
            return False

    apply_runtime_env(
        provider=selected["provider"],
        model=model,
        api_key=api_key,
        base_url=base_url,
    )

    # 6. Chỉ ghi file .env khi chạy setup_env độc lập (không phải --online / --serve)
    if default_save_env:
        save_answer = input("\n💾 Bạn có muốn lưu cấu hình này vào .env cho các lần sau không? [Y/n]: ").strip().lower()
        if save_answer != "n":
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
            env_path.write_text(env_content, encoding="utf-8")
            print(f"📁 Đã lưu cấu hình tại: {env_path}")
        else:
            print("⚡ Đã nạp cấu hình trực tiếp vào biến môi trường phiên chạy (không ghi file .env).")
    else:
        print("⚡ Đã nạp cấu hình trực tiếp vào biến môi trường phiên chạy (không ghi file .env).")

    print("\n" + "=" * 64)
    print("🎉 HOÀN TẤT THIẾT LẬP CHẾ ĐỘ ONLINE!")
    print("=" * 64)
    return True


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for standalone setup_env.py execution."""
    parser = argparse.ArgumentParser(description="Interactive online LLM setup for Coding Agent")
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Start the web server immediately after setup (in-memory env, no .env write required)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Server host when --serve is used")
    parser.add_argument("--port", type=int, default=8000, help="Server port when --serve is used")
    args = parser.parse_args(argv)

    ok = run_online_setup(default_save_env=not args.serve)
    if not ok:
        return 1

    if args.serve:
        from agent_system.interfaces.server import run_server

        run_server(host=args.host, port=args.port)
    else:
        launch = input("\n🚀 Bạn có muốn khởi động Web Server ngay với cấu hình vừa thiết lập không? [Y/n]: ").strip().lower()
        if launch != "n":
            from agent_system.interfaces.server import run_server

            run_server(host=args.host, port=args.port)
    return 0
