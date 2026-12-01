FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
# default.conf = development (HTTP); prod.conf = production (HTTPS only). See docker-compose.prod.yml.
ARG NGINX_CONF=default.conf
COPY nginx/${NGINX_CONF} /etc/nginx/conf.d/default.conf
COPY nginx/security-headers.conf nginx/security-headers-prod.conf nginx/proxy.conf /etc/nginx/snippets/
COPY --from=build /web/dist /usr/share/nginx/html