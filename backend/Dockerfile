FROM python:3.11-slim-bookworm
ENV UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /workspace/backend
RUN python -m pip install --no-cache-dir uv==0.13.12
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --extra ai --python /usr/local/bin/python
COPY app ./app
EXPOSE 8000
CMD [".venv/bin/python", "-m", "app"]
