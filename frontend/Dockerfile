# Etapas: deps -> test (tsc + vitest) -> build (dist estático) -> web (nginx que sirve el SPA).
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

FROM nginx:1.27-alpine AS web
COPY nginx.spa.conf /etc/nginx/conf.d/default.conf
COPY nginx.security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /app/dist /usr/share/nginx/html
