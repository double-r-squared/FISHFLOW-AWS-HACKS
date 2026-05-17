# FishFlow Fargate pipeline container.
#
# Layout inside the running container:
#   /opt/fishflow/           ← dev/ contents (read-only image layer)
#     fishflow/              ← python package
#     byom/                  ← python package
#     scripts/smoke_test.sh  ← step-sequence SSoT
#     knowledge/             ← species + thresholds (read-only)
#     .tmp/   → /tmp/.fishflow/.tmp/      (symlink, writable on Fargate)
#     logs/   → /tmp/.fishflow/logs/      (symlink, writable on Fargate)
#     reports/→ /tmp/.fishflow/reports/   (symlink, writable on Fargate)
#   /opt/deploy/             ← deploy/ contents
#     handlers/pipeline/run.py  ← container ENTRYPOINT
#   /opt/openfoam12/         ← OpenFOAM 12 (from install_openfoam.sh)
#
# PYTHONPATH=/opt:/opt/fishflow → `import deploy.handlers...` + `import fishflow` both work.
# ENTRYPOINT = python3 -m deploy.handlers.pipeline.run
# Run with `FISHFLOW_NATIVE_OPENFOAM=1` (set as ENV) so smoke_test.sh's
# openfoam_exec helper takes the native PATH branch instead of nested Docker.

# Ubuntu 24.04 ships Python 3.12; dev/pyproject.toml requires >=3.11.
# install_openfoam.sh maps Ubuntu 24 → "noble" apt codename for the OF repo.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive

# 1. System dependencies.
#    - wget/gnupg/ca-certificates: install_openfoam.sh needs them for the apt repo
#    - python3 + pip + venv: dev/ + entrypoint runtime
#    - WeasyPrint runtime deps (cairo/pango/libgdk-pixbuf/etc.): report step
#    - libgl1: pyvista/matplotlib need it for headless rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
        wget gnupg ca-certificates lsb-release sudo \
        python3 python3-pip python3-venv \
        libcairo2 libpango-1.0-0 libpangoft2-1.0-0 \
        libgdk-pixbuf-2.0-0 libffi-dev shared-mime-info \
        libgl1 libglib2.0-0 fonts-dejavu \
    && rm -rf /var/lib/apt/lists/*

# 2. Install OpenFOAM 12 via the existing host-install script.
#    Two sed surgeries before running the script:
#      - strip `sudo` (we're already root in the build)
#      - truncate the script just before its final `source "$OF_SOURCE"`
#        step. That source + verify block blows up under the script's own
#        `set -u` because OF's bashrc references multiple zsh-only vars
#        ($ZSH_NAME, $WM_PROJECT_DIR, etc.) before defining them. The
#        APT install itself works fine; the trailing verification is the
#        only failing part, and the Dockerfile doesn't need it — BASH_ENV
#        sources the bashrc at runtime, and the smoke test is the real
#        verification.
COPY dev/scripts/install_openfoam.sh /tmp/install_openfoam.sh
RUN sed -i 's/sudo //g' /tmp/install_openfoam.sh \
 && sed -i '/^source "\$OF_SOURCE"$/,$d' /tmp/install_openfoam.sh \
 && bash /tmp/install_openfoam.sh \
 && rm /tmp/install_openfoam.sh \
 && apt-get clean

# 3. Copy dev/ in (knowledge, scripts, fishflow + byom python packages).
COPY dev /opt/fishflow

# 4. Install dev/ python deps. Honors pyproject.toml. Add boto3 + dotenv
#    explicitly because dev/pyproject.toml doesn't list them but the
#    pipeline scripts use them.
# --break-system-packages: Ubuntu 24.04's Python 3.12 ships PEP 668's
# externally-managed marker; safe to bypass in a single-purpose container.
#
# Extra deps beyond dev/pyproject.toml:
#   - boto3:      cloud-only, AWS clients
#   - numpy-stl:  USED by dev/byom/preprocess.py but missing from
#                 dev/pyproject.toml (gap to file against generalist role)
#   - httpx:      USED by dev/fishflow/llm/openrouter.py but missing from
#                 dev/pyproject.toml (same gap)
RUN pip3 install --break-system-packages --no-cache-dir \
    -e /opt/fishflow \
    "boto3>=1.34.0" \
    "numpy-stl>=3.0.0" \
    "httpx>=0.27.0"

# 5. smoke_test.sh hard-codes $REPO_ROOT/.venv/bin/python as the
#    interpreter (line 67-72; no env override). Pip already installed
#    everything system-wide on /usr/bin/python3, so we satisfy the
#    smoke_test check with a symlink chain. No real venv overhead.
RUN mkdir -p /opt/fishflow/.venv/bin \
 && ln -s /usr/bin/python3 /opt/fishflow/.venv/bin/python

# 6. Copy deploy/ in (handlers, scheduler).
COPY deploy /opt/deploy

# 6. Symlink the three writable subdirs to Fargate's /tmp scratch.
#    Targets are created at container start by the entrypoint (ensure_scratch_dirs).
RUN rm -rf /opt/fishflow/.tmp /opt/fishflow/logs /opt/fishflow/reports \
 && ln -s /tmp/.fishflow/.tmp     /opt/fishflow/.tmp \
 && ln -s /tmp/.fishflow/logs     /opt/fishflow/logs \
 && ln -s /tmp/.fishflow/reports  /opt/fishflow/reports

# 7. Runtime env.
ENV PYTHONPATH=/opt:/opt/fishflow
ENV FISHFLOW_NATIVE_OPENFOAM=1
ENV FISHFLOW_DEV_ROOT=/opt/fishflow
ENV FISHFLOW_LLM_SECRET_ID=fishflow/llm/openrouter
ENV FISHFLOW_ELECTRICITYMAP_SECRET_ID=fishflow/electricitymap/api_key
# Note: NOT setting BASH_ENV. OpenFOAM's bashrc has multiple references
# to undefined zsh-only vars ($ZSH_NAME, $WM_PROJECT_DIR, etc.) that
# crash under bash's strict mode. Sourcing happens explicitly in the
# entrypoint's `bash -c "source /opt/openfoam12/etc/bashrc && exec ..."`
# wrapper, where strict mode is NOT in effect at source time.

WORKDIR /opt/fishflow

ENTRYPOINT ["python3", "-m", "deploy.handlers.pipeline.run"]
