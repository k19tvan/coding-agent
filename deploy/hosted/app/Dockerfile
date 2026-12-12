FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-install-project
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && apt-get -o Acquire::Retries=2 update && apt-get install -y --no-install-recommends git util-linux && rm -rf /var/lib/apt/lists/*
ENV PATH="/app/backend/.venv/bin:$PATH" PYTHONPATH=/app/backend/src HOME=/tmp
RUN useradd -M -u 10001 -s /usr/sbin/nologin agent && install -d -o 10001 -g 10001 -m 0700 /app/backend/data /workspace/demo
COPY backend/src ./src
COPY skills /app/skills
COPY frontend/dist /app/frontend/dist
COPY --chown=10001:10001 backend/tests/fixtures/sample_repo /workspace/demo
USER 10001:10001
WORKDIR /workspace/demo
RUN git init -q -b main && git add . && git -c user.name=SE373 -c user.email=demo@localhost commit -qm "Initialize SE373 sample repository"
WORKDIR /app/backend
CMD ["python","-m","agent_system.interfaces.server","--host","0.0.0.0","--port","8000"]
