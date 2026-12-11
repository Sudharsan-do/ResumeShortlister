FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/models \
    SENTENCE_TRANSFORMERS_HOME=/app/models \
    TERM_MATCHER_CACHE=/app/models/term_matcher_cache.sqlite

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip \
    && pip install -r requirements.txt requests \
    && python -m spacy download en_core_web_sm

ARG PRELOAD_EMBED_MODEL=false
RUN if [ "$PRELOAD_EMBED_MODEL" = "true" ]; then \
      python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-m3', cache_folder='/app/models')"; \
    fi

COPY rank.py extract_jd.py ./
COPY rank/ ./rank/
COPY llmout/ ./llmout/
COPY systemprompts/ ./systemprompts/
COPY data/ ./data/

RUN mkdir -p /app/data /app/models /app/output

ENTRYPOINT ["python"]
CMD ["rank.py", "--candidates", "data/candidates.jsonl", "--out", "output/submission.csv", "--no-explain"]
