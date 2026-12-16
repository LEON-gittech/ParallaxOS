# ParallaxOS v0.0.1 — Post-AGI Parallel Human-Agent Desktop OS Image (Debian 12 Slim)
FROM debian:12-slim

LABEL org.opencontainers.image.title="ParallaxOS" \
      org.opencontainers.image.version="0.0.1" \
      org.opencontainers.image.description="Post-AGI Desktop OS with non-shared Wayland views (My Space / Agent Space), lock-free parallel reads, MVCC Copy-on-Write parallel writes, and bubblewrap kernel isolation." \
      org.opencontainers.image.licenses="Apache-2.0"

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PARALLAX_LLM_API_URL="https://api.minimaxi.com/anthropic/v1/messages" \
    PARALLAX_LLM_MODEL="MiniMax-M4"

ARG APT_MIRROR=""
ARG PIP_INDEX_URL="https://pypi.org/simple"

RUN if [ -n "$APT_MIRROR" ]; then \
      sed -i "s|deb.debian.org|${APT_MIRROR}|g" /etc/apt/sources.list.d/debian.sources /etc/apt/sources.list 2>/dev/null || true; \
    fi \
    && apt-get -o Acquire::http::Pipeline-Depth=0 -o Acquire::Retries=3 update \
    && apt-get -o Acquire::http::Pipeline-Depth=0 -o Acquire::Retries=3 install -y --no-install-recommends \
      bash \
      bubblewrap \
      ca-certificates \
      chromium \
      curl \
      dbus \
      dbus-x11 \
      fonts-dejavu-core \
      fonts-noto-cjk \
      foot \
      fuse3 \
      git \
      grim \
      jq \
      libfuse2 \
      libfuse3-dev \
      mousepad \
      netcat-openbsd \
      novnc \
      procps \
      psmisc \
      python3 \
      python3-aiohttp \
      python3-fusepy \
      python3-httpx \
      python3-numpy \
      python3-pil \
      python3-pip \
      sway \
      wayvnc \
      wl-clipboard \
      xwayland \
    && pip3 install --no-cache-dir --break-system-packages -i "$PIP_INDEX_URL" fusepy \
    && if [ -n "$APT_MIRROR" ]; then \
      sed -i "s|${APT_MIRROR}|deb.debian.org|g" /etc/apt/sources.list.d/debian.sources /etc/apt/sources.list 2>/dev/null || true; \
    fi \
    && ln -sf /usr/bin/fusermount3 /usr/local/bin/fusermount \
    && rm -rf /var/lib/apt/lists/*

# Create isolated principal accounts: human (UID 1001) and agent (UID 1002)
RUN groupadd -g 1001 human && useradd -m -u 1001 -g 1001 -s /bin/bash human && \
    groupadd -g 1002 agent && useradd -m -u 1002 -g 1002 -s /bin/bash agent && \
    mkdir -p /opt/postagi /etc/postagi/secrets /var/lib/postagi /run/postagi /workspace && \
    ln -s /usr/share/novnc /opt/postagi/novnc

COPY VERSION /opt/postagi/VERSION
COPY os /opt/postagi/os
COPY third_party /opt/postagi/third_party

RUN find /opt/postagi -type d -name "__pycache__" -prune -exec rm -rf {} + && \
    find /opt/postagi -type f -name "*.py[co]" -delete && \
    chmod +x /opt/postagi/os/*.sh && \
    python3 /opt/postagi/os/gen_wallpapers.py && \
    chmod -R a+rX /opt/postagi

EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=3 \
  CMD test -f /workspace/trip-plan.md && nc -z 127.0.0.1 5901 && nc -z 127.0.0.1 5902 && curl -sf http://127.0.0.1:8080/api/health || exit 1

CMD ["/opt/postagi/os/start_parallaxos.sh", "--foreground"]
