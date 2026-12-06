# Repository conventions

Use snake_case for Python functions, methods, and local variables. Use PascalCase
for class names. Follow the surrounding module's public contracts and error handling.

Add or update tests for new behavior and boundary conditions. The backend test
suite lives in `backend/tests`. Run `uv sync --frozen` from `backend/`, then
`LLM_PROVIDER=fake uv run pytest` for an offline check.
