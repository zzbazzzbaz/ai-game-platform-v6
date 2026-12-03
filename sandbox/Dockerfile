# syntax=docker/dockerfile:1.7
# 阿里云北京区 Agent Sandbox Lite 镜像（无浏览器/无 VNC，极速冷启动）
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
    && npm cache clean --force

COPY assets/skills/ /opt/skills/

COPY prepare-workspace.sh start-dev.sh /opt/sandbox/
RUN chmod +x /opt/sandbox/*.sh \
    && mkdir -p /home/user/workspace \
    && chown -R user:user /home/user/workspace /opt/game-template /opt/skills

EXPOSE 3000 49983
