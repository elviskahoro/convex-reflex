# Build the forked convex-py (Rust, PyO3) against the forked convex-rs into a musl wheel.
FROM python:3.11-alpine AS convex-py-builder
RUN apk add --no-cache bash curl gcc musl-dev linux-headers openssl-dev openssl-libs-static perl make patchelf
ENV PATH=/root/.cargo/bin:$PATH
RUN curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain nightly-2026-06-28
RUN pip install --no-cache-dir maturin
COPY vendors/convex-rs /build/convex-rs
COPY vendors/convex-py /build/convex-py
WORKDIR /build/convex-py
RUN maturin build --release -o /wheels

FROM python:3.11-alpine

WORKDIR /app

# Runtime + build tooling: bash/curl/unzip for reflex+bun; nodejs for Next.js build;
# caddy serves the exported frontend; libstdc++/libgcc let bun run on musl Alpine.
RUN apk add --no-cache bash curl unzip nodejs npm caddy libstdc++ libgcc

# Build deps for compiling Python wheels (removed after uv sync)
RUN apk add --no-cache --virtual .build-deps gcc musl-dev linux-headers

COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && \
    uv sync --frozen --no-dev && \
    apk del .build-deps

# Swap PyPI convex for the forked wheel.
COPY --from=convex-py-builder /wheels /wheels
RUN uv pip install --python .venv/bin/python --reinstall --no-deps /wheels/*.whl

COPY . .

# Public origin baked into the exported frontend (Caddy proxies /_event etc. to the backend).
ARG REFLEX_API_URL
ENV REFLEX_API_URL=${REFLEX_API_URL}

# Pre-build frontend at image build time so runtime only serves static assets.
RUN .venv/bin/reflex init && \
    .venv/bin/reflex export --frontend-only && \
    mkdir -p /srv && \
    unzip -q frontend.zip -d /srv && \
    rm frontend.zip && \
    rm -rf .web

RUN chmod +x /app/entrypoint.sh

# Create .web directory with permissions for runtime state (Reflex backend-only mode needs this)
RUN mkdir -p /app/.web/backend && chmod -R 755 /app/.web

# Create non-root user
RUN addgroup -S appuser && adduser -S appuser -G appuser
RUN chown -R appuser:appuser /app/.web
USER appuser

# Health check for the app
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:3000/health || exit 1

ENV REFLEX_ENV=prod \
    PYTHONUNBUFFERED=1

CMD ["/app/entrypoint.sh"]
