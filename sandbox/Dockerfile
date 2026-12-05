# syntax=docker/dockerfile:1.7
FROM fc-e2b-registry.cn-beijing.cr.aliyuncs.com/runtime-v2/base:v0.0.53

USER root

ARG NPM_REGISTRY=https://registry.npmjs.org

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git less procps psmisc tar unzip xz-utils \
    && rm -rf /var/lib/apt/lists/*

COPY game-template/ /opt/game-template/
RUN npm config set registry "${NPM_REGISTRY}" \
    && cd /opt/game-template \
    && mkdir -p public \
    && npm ci --no-audit --no-fund \
    && npm run build \
    && mkdir -p /opt/game-runtime \
    && cp package.json package-lock.json /opt/game-runtime/ \
    && cd /opt/game-runtime \
    && npm ci --omit=dev --no-audit --no-fund \
    && rm -f package.json package-lock.json \
    && npm cache clean --force

COPY prepare-workspace.sh start-dev.sh /opt/sandbox/
RUN chmod +x /opt/sandbox/*.sh \
    && mkdir -p /home/user/workspace \
    && chown -R user:user /home/user/workspace /opt/game-template /opt/game-runtime

EXPOSE 3000 49983
