# The web front end, built and served by Caddy (which also terminates HTTPS and proxies /api, /auth, files.*).
# Build from the repository root:   docker build -f web/Dockerfile -t prayoga-web .
# Node 22 LTS: keep with web/.nvmrc and web/package.json "engines"
FROM node:22-alpine AS build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# the manual's pages (src/pages/Manual.tsx reads ../docs/guide/*.md at build time)
COPY docs/guide/ /docs/guide/
RUN npm run build
# the bundled npm packages and their licence texts (docs/LICENSES.md)
COPY tools/licensing/npm_inventory.mjs /tmp/npm_inventory.mjs
RUN node /tmp/npm_inventory.mjs package-lock.json > /web/npm-packages.md \
    && node /tmp/npm_inventory.mjs package-lock.json --texts > /web/npm-licenses.md

FROM caddy:2
COPY --from=build /web/dist /srv/web
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY LICENSE /usr/share/doc/prayoga/LICENSE
COPY deploy/notices/web.md /usr/share/doc/prayoga/THIRD_PARTY_NOTICES.md
COPY --from=build /web/npm-packages.md /web/npm-licenses.md /usr/share/doc/prayoga/
LABEL org.opencontainers.image.title="PRAYOGA web" \
      org.opencontainers.image.description="PRAYOGA (Platform for Research and Academia: Yoga of Gyana and Application)" \
      org.opencontainers.image.source="https://github.com/prayoga-qp/prayoga" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.url="https://prayoga-qp.in" \
      org.opencontainers.image.authors="PRAYOGA authors, IIT Bombay <support@prayoga-qp.in>" \
      org.opencontainers.image.vendor="Indian Institute of Technology Bombay"
