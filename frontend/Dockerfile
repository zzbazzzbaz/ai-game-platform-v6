FROM node:24-alpine AS builder

WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine
ENV NGINX_ENVSUBST_FILTER="^PLAY_PROXY_TOKEN$" \
    PLAY_PROXY_TOKEN=""
RUN mkdir -p /var/cache/nginx/play_resolve && chown -R nginx:nginx /var/cache/nginx
COPY frontend/nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=builder /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
