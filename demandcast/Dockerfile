# DemandCast image: Python, the locked dependencies and the DemandCast code,
# run by an unprivileged user. Build with --build-arg INSTALL_GCLOUD=true to
# add the Google Cloud CLI.

FROM ghcr.io/astral-sh/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb AS uv

FROM python:3.12-slim@sha256:aa943ce411423c7582288f18707ff66eddcbaeb510502d747a72aeb34f30d159

ARG INSTALL_GCLOUD=false

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# uv installs and runs the environment, so the pip of the base image is
# removed.
RUN python -m pip uninstall --yes pip

# The Debian packages of the base image are upgraded, so that the image has
# the security fixes released since the base image was built: the published
# image is not pushed with a vulnerability of high severity that has a fix.
# hadolint ignore=DL3005
RUN apt-get update \
    && apt-get upgrade --yes \
    && rm -rf /var/lib/apt/lists/*

# The GDAL of rasterio, which reads the rasters, loads the XML parser of the
# system.
# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install --yes --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

# hadolint ignore=DL3008
RUN if [ "${INSTALL_GCLOUD}" = "true" ]; then \
        apt-get update \
        && apt-get install --yes --no-install-recommends ca-certificates curl gnupg \
        && curl --fail --silent --show-error --location \
            https://packages.cloud.google.com/apt/doc/apt-key.gpg \
            | gpg --dearmor --output /usr/share/keyrings/cloud.google.gpg \
        && echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" \
            > /etc/apt/sources.list.d/google-cloud-sdk.list \
        && apt-get update \
        && apt-get install --yes --no-install-recommends google-cloud-cli \
        && rm -rf /var/lib/apt/lists/*; \
    fi

COPY --from=uv /uv /uvx /bin/

RUN useradd --create-home --uid 1000 demandcast \
    && mkdir /app \
    && chown demandcast:demandcast /app
USER 1000:1000
WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Install the dependencies before copying the code, so that this layer is
# reused when only the code changes.
RUN --mount=type=cache,target=/home/demandcast/.cache/uv,uid=1000 \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=.python-version,target=.python-version \
    uv sync --locked --no-dev --no-install-project

COPY --chown=1000:1000 . .
RUN mkdir -p data

# Use the installed environment directly, and keep uv run from changing it.
ENV PATH="/app/.venv/bin:$PATH" \
    UV_NO_SYNC=1
