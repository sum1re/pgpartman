ARG POSTGRESQL_VERSION="18"

FROM docker.io/postgres:${POSTGRESQL_VERSION}-trixie

ARG POSTGRESQL_VERSION

LABEL org.opencontainers.image.description="PostgreSQL ${POSTGRESQL_VERSION} Debian Trixie image with pg_partman"
LABEL postgresql.version="${POSTGRESQL_VERSION}"

RUN apt-get update \
  && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    postgresql-${POSTGRESQL_VERSION}-partman \
  && apt autoclean \
  && rm -rf /var/lib/apt/lists/*
