FROM python:3.11-slim AS runtime-base
# The no-VTK OCP wheel still links OCCT's display and XML libraries. No
# display server, graphics device or GPU is needed for the geometry calls.
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=3 update \
    && apt-get -o Acquire::Retries=3 install -y --no-install-recommends libexpat1 libgl1 libx11-6 \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

FROM node:24-alpine AS web
WORKDIR /web
COPY web/package*.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npm run build

FROM python:3.11-slim AS kernel
# Stage the verified Linux CLI with scripts/solidcraft.py before building.
COPY .runtime/linux-bin/solidcraft-cli /opt/bin/solidcraft-cli
RUN echo "394a8c77e16ef93a89348ece43ceb360d61381c794ba1785a067022aa86d4928  /opt/bin/solidcraft-cli" | sha256sum -c - \
    && chmod 755 /opt/bin/solidcraft-cli && /opt/bin/solidcraft-cli --version

FROM python:3.11-slim AS python-deps
WORKDIR /opt/cad
COPY pyproject.toml uv.lock ./
RUN pip install --disable-pip-version-check --no-cache-dir uv==0.10.10 \
    && uv sync --frozen --no-dev --extra agent --no-cache --python /usr/local/bin/python

FROM runtime-base
WORKDIR /opt/cad
ENV PATH="/opt/cad/.venv/bin:/opt/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
COPY --from=python-deps /opt/cad/.venv /opt/cad/.venv
COPY --from=kernel /opt/bin/solidcraft-cli /opt/bin/solidcraft-cli
COPY --from=web /web/dist ./web/dist
COPY third_party ./third_party
COPY server ./server
USER 65534:65534
RUN python -c "from server.api import create_app; from server.engine import executable; executable()"
EXPOSE 7310
CMD ["python", "-m", "uvicorn", "server.api:create_app", "--factory", "--port", "7310", "--host", "0.0.0.0", "--no-access-log"]
