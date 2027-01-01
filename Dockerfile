# syntax=docker/dockerfile:1
# Python services. One file, two builds (see docker-compose.yml):
#   api/init  CPU torch, E5 weights baked in so the embedder never downloads at runtime
#   cv        CUDA torch plus the cv extra, no E5
FROM python:3.12-slim

# Which requirements/*.txt to install, and the index its torch build comes from:
#   api (with the gemini extra) and cv use CPU torch, cv-gpu uses cu126.
ARG REQUIREMENTS=api
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
ARG BAKE_E5=1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/opt/hf

WORKDIR /app

# Exact versions with hashes, written by scripts/lock_requirements.sh. Copied before
# the source, so a source change does not reinstall them. The pin names the torch build
# (2.16.0+cpu), so pip cannot pick the multi-GB CUDA wheel from PyPI instead.
COPY pyproject.toml .
COPY requirements ./requirements
RUN pip install --require-hashes --extra-index-url "$TORCH_INDEX" -r "requirements/$REQUIREMENTS.txt"

# LocalE5Embedder loads with local_files_only=True, so the weights must be in the cache.
RUN if [ "$BAKE_E5" = "1" ]; then \
      python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-base', device='cpu')"; \
    fi

COPY alembic.ini .
COPY alembic ./alembic
COPY apps ./apps
COPY scripts ./scripts
COPY evals ./evals
COPY docker ./docker
# A Windows checkout with core.autocrlf turns the script into CRLF, which sh rejects.
RUN sed -i 's/\r$//' docker/*.sh

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "apps.main_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
