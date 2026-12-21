# glibc image (Mojo, the native engine, only ships glibc binaries). The previous Alpine/musl image is Dockerfile.alpine.

# Forked convex-py (Rust, PyO3) built against the forked convex-rs.
FROM python:3.11-slim-bookworm AS convex-py-builder
RUN apt-get update && apt-get install -y --no-install-recommends bash curl gcc libc6-dev libssl-dev pkg-config perl make patchelf ca-certificates && rm -rf /var/lib/apt/lists/*
ENV PATH=/root/.cargo/bin:$PATH
RUN curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain nightly-2026-06-28
RUN pip install --no-cache-dir maturin
COPY vendors/convex-rs /build/convex-rs
COPY vendors/convex-py /build/convex-py
WORKDIR /build/convex-py
RUN maturin build --release -o /wheels

# Mojo engine: Python extension + the four Mojo runtime libraries it loads.
FROM python:3.11-slim-bookworm AS mojo-builder
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv && uv venv /m && \
    uv pip install --python /m/bin/python --prerelease=allow mojo \
      --index-url https://whl.modular.com/nightly/simple/ --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match
COPY native /build/native
WORKDIR /build/native
RUN /m/bin/mojo build -I . pybridge.mojo --emit shared-lib -o /out/convexnative.so && \
    mkdir -p /out/lib && \
    L=$(/m/bin/python -c "import modular,os;print(os.path.join(os.path.dirname(modular.__file__),'lib'))") && \
    cp $L/libKGENCompilerRTShared.so $L/libAsyncRTRuntimeGlobals.so $L/libMSupportGlobals.so $L/libLLVMSupport.so /out/lib/

# Node (for the Reflex frontend build) and Caddy come from their official images.
FROM node:22-bookworm-slim AS node
FROM caddy:2 AS caddy

FROM python:3.11-slim-bookworm
WORKDIR /app

# bash/curl/unzip for reflex+bun; libssl3 for the Rust client and the Mojo engine's TLS; libstdc++6 for Mojo and bun.
RUN apt-get update && apt-get install -y --no-install-recommends bash curl unzip ca-certificates libssl3 libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
COPY --from=caddy /usr/bin/caddy /usr/bin/caddy

COPY pyproject.toml uv.lock ./
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && \
    pip install --no-cache-dir uv && \
    uv sync --frozen --no-dev && \
    apt-get purge -y gcc libc6-dev && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

# Swap PyPI convex for the forked wheel.
COPY --from=convex-py-builder /wheels /wheels
RUN uv pip install --python .venv/bin/python --reinstall --no-deps /wheels/*.whl

COPY . .
COPY --from=mojo-builder /out/convexnative.so /app/native/convexnative.so
COPY --from=mojo-builder /out/lib /app/native/lib
ENV LD_LIBRARY_PATH=/app/native/lib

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
RUN groupadd --system appuser && useradd --system --gid appuser --home /app appuser
RUN chown -R appuser:appuser /app/.web
USER appuser

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:3000/health || exit 1

ENV REFLEX_ENV=prod \
    PYTHONUNBUFFERED=1

CMD ["/app/entrypoint.sh"]
