FROM ghcr.io/astral-sh/uv:0.9.22@sha256:2320e6c239737dc73cccce393a8bb89eba2383d17018ee91a59773df802c20e6 AS uv

FROM node:24.24.0-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8 AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG DEBIAN_SNAPSHOT=20261201T000000Z
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XDG_CACHE_HOME=/app/.cache \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
RUN rm -f /etc/apt/sources.list /etc/apt/sources.list.d/debian.sources \
    && printf 'Types: deb\nURIs: https://snapshot.debian.org/archive/debian/%s/\nSuites: bookworm bookworm-updates\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n\n' "$DEBIAN_SNAPSHOT" > /etc/apt/sources.list.d/snapshot.sources \
    && printf 'Types: deb\nURIs: https://snapshot.debian.org/archive/debian-security/%s/\nSuites: bookworm-security\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n' "$DEBIAN_SNAPSHOT" >> /etc/apt/sources.list.d/snapshot.sources \
    && apt-get -o Acquire::Check-Valid-Until=false update \
    && apt-get install -y --no-install-recommends \
       fontconfig fonts-noto-cjk libcairo2 libgdk-pixbuf-2.0-0 \
       libharfbuzz0b libharfbuzz-subset0 libpango-1.0-0 libpangoft2-1.0-0 \
       libpangocairo-1.0-0 shared-mime-info \
    && fc-cache -f \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system django \
    && useradd --system --gid django --home-dir /app django
COPY --from=uv /uv /bin/uv
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/app/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY --chown=django:django . .
COPY --from=frontend-build --chown=django:django /frontend/dist/ /app/frontend/dist/
RUN mkdir -p /app/staticfiles /app/.cache/fontconfig \
    && chown -R django:django /app/staticfiles /app/.cache
USER django
RUN fc-cache -f && DJANGO_DEBUG=true python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "--timeout", "120"]
