# ─────────────────────────────────────────────────────────────────────────────
#  HASTA Frontend — Multi-stage Dockerfile
#  Stages: base → development → build → production (Nginx static)
# ─────────────────────────────────────────────────────────────────────────────

# syntax=docker/dockerfile:1
FROM node:20-alpine AS base
WORKDIR /app
ENV NODE_ENV=development

# ── Development (Vite HMR dev server) ────────────────────────────────────────
FROM base AS development
# .npmrc copied first — forces registry=https://registry.npmjs.org at build time,
# overriding any corporate proxy that intercepts npm traffic.
COPY .npmrc package.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm install --prefer-offline
COPY . .
EXPOSE 3000
CMD ["npm", "run", "dev"]

# ── Build (compile static assets) ────────────────────────────────────────────
FROM base AS build
ENV NODE_ENV=production
COPY .npmrc package.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm install --prefer-offline
COPY . .
ARG VITE_API_URL=/api/v1
RUN npm run build

# ── Production (Nginx serves the static build) ────────────────────────────────
FROM nginx:1.25-alpine AS production
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx-spa.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
