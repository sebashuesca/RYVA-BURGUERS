# Etapas: deps -> test (tsc + vitest) -> build (dist estático). La etapa `web` se agrega al servir el SPA.
FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM deps AS test
COPY . .
CMD ["sh", "-c", "npx tsc --noEmit && npx vitest --run"]

FROM deps AS build
COPY . .
RUN npm run build
