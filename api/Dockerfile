# The API image (core US-26). Managed by ai-factory-core (stack package `fastapi`): do not edit;
# a product adds system libraries through api/system-packages.txt. Build at the repository root,
# so the image holds contracts/upstreams.yaml (app/core/upstream.py):
#
#   docker build -f api/Dockerfile -t api:local .
#
# api/Dockerfile.dockerignore is the allowlist of the build context (.env never enters it).
# The default command starts the production server (scripts/serve.py) on port 8000; the same
# image migrates the database with `python -m scripts.migrate`. ENVIRONMENT is production unless
# the platform (or compose.yaml) sets it.

FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

# The locked runtime dependencies, compiled to bytecode; no development group, no compilers later.
FROM python:3.14.10-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/srv/api/.venv
WORKDIR /srv/api
COPY api/pyproject.toml api/uv.lock api/.python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

FROM python:3.14.10-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS runtime
# The product's system packages (api/system-packages.txt; a missing file installs nothing). A line
# without a valid name, a licence or a reason fails the build and is named (api/system-packages.txt:<line>).
WORKDIR /tmp
COPY api/system-packages.tx[t] api/scripts/system_packages.py /tmp/api/
RUN packages="$(python api/system_packages.py names api/system-packages.txt)" \
    && if [ -n "$packages" ]; then \
        apt-get update \
        && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $packages \
        && rm -rf /var/lib/apt/lists/*; \
    fi \
    && rm -rf /tmp/api
RUN groupadd --gid 10001 api \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin api
WORKDIR /srv/api
COPY --from=build /srv/api/.venv /srv/api/.venv
# A wildcard, so a product without contracts/ builds; the ignore file lets only upstreams.yaml in.
COPY contract[s] /srv/contracts/
COPY api/alembic.ini ./
COPY api/migrations ./migrations
COPY api/scripts ./scripts
COPY api/app ./app
ENV PATH=/srv/api/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENVIRONMENT=production
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "scripts.serve", "--host", "0.0.0.0"]
