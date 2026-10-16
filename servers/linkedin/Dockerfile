# syntax=docker/dockerfile:1
# linkedin-mcp-server (https://github.com/stickerdaniel/linkedin-mcp-server):
# upstream's published image, pinned by digest, plus two local changes.
FROM stickerdaniel/linkedin-mcp-server:4.27.0@sha256:6b94a5a4d40aba1475725d34f0d34ebc812026ddab0fd3d5c8494fa48b5c4160

USER root
# 1. Debian security updates upstream's 4.27.0 image does not carry yet
#    (trivy: GnuTLS CVE-2026-33845/42010 CRITICAL; pcre2, OpenSSL HIGH).
#    Drop this once a newer upstream image scans clean.
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
        libgnutls30 libpcre2-8-0 libssl3 openssl \
    && rm -rf /var/lib/apt/lists/*

# 2. A fixed path to the bundled Chromium. With CHROME_PATH set, the server never
#    runs Patchright's installer, which otherwise starts on every new session
#    volume and image bump, needs a lock file in /opt/patchright, and retries
#    forever on the read-only rootfs.
RUN chrome=$(ls -d /opt/patchright/chromium-*/chrome-linux64/chrome) \
    && test -x "$chrome" \
    && ln -s "$chrome" /usr/local/bin/bundled-chromium
ENV CHROME_PATH=/usr/local/bin/bundled-chromium

USER pwuser
