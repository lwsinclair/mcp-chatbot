FROM python:3.11-slim

# --- Environment ----------------------------------------------------------
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    POETRY_VERSION=1.8.2

WORKDIR /app

# --- Install uv and typographic wheels ------------------------------------
RUN pip install --upgrade pip uv

# --- Copy dependency manifests and install --------------------------------
COPY pyproject.toml uv.lock ./
RUN uv pip install --system --no-cache-dir .

# --- Copy source code -----------------------------------------------------
COPY . .

EXPOSE 8001 8000

# Default command – CLI wrapper (can be overridden)
CMD ["python", "-m", "mcp_chatbot.cli", "run"]