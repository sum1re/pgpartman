# PostgreSQL with pg_partman Image

A customized [**PostgreSQL 18 (Debian Trixie)**](https://hub.docker.com/_/postgres) image pre-built with [
**pg_partman**](https://github.com/pgpartman/pg_partman).

Docker Hub: [**sum1re/pgpartman**](https://hub.docker.com/r/sum1re/pgpartman)

## ✨ Features

- Based on official `docker.io/postgres:18-trixie`
- Multi-architecture builds (`linux/amd64`, `linux/arm64`)
- Includes `pg_partman` SQL extension, `pg_partman_bgw` background worker, and helper scripts in `/usr/local/bin/`
- Automatically rebuilt whenever upstream `postgres:18-trixie` or `pgpartman/pg_partman` releases an update
- Preserves the upstream PostgreSQL entrypoint and privilege model

## 🏷️ Image Tags

Tags follow the `<pgVersion>-<partmanVersion>-trixie` pattern for both the PostgreSQL minor version (e.g. `18.7`) and
major version (`18`), along with `pg_partman` full, minor, and major versions:

- `18.7-5.5.1-trixie`, `18.7-5.5-trixie`, `18.7-5-trixie`
- `18-5.5.1-trixie`, `18-5.5-trixie`, `18-5-trixie`
- `18-trixie`, `latest`

## 🚀 Usage

### Podman (Quadlet `.container`)

Example `.container` unit for rootless Podman or system-wide systemd:

```ini
[Unit]
Description = PostgreSQL with pg_partman
After = network-online.target

[Container]
Image = docker.io/sum1re/pgpartman:18-trixie

PublishPort = 5432:5432
Volume = pgdata:/var/lib/postgresql

Environment = POSTGRES_USER=postgres
Environment = POSTGRES_PASSWORD=changeme
Environment = POSTGRES_DB=app

[Install]
WantedBy = multi-user.target default.target
```

### Docker

```bash
docker run -d \
  --name pgpartman \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=changeme \
  -e POSTGRES_DB=app \
  -p 5432:5432 \
  sum1re/pgpartman:18-trixie
```

### Enable the Extension

Connect to your database and create the `partman` schema and extension:

```sql
CREATE SCHEMA partman;
CREATE EXTENSION pg_partman SCHEMA partman;
```

Update config

1. Via `postgresql.conf`

    ```ini
    shared_preload_libraries = 'pg_partman_bgw'   # append to any libraries you already preload
    
    # Uncomment the following lines to let the bundled background worker
    #pg_partman_bgw.interval = 3600                # seconds
    #pg_partman_bgw.role = 'postgres'
    #pg_partman_bgw.dbname = 'mydb'                # comma-separated list of databases
    ```

2. Via command-line start flag

   `postgres -c shared_preload_libraries='pg_partman_bgw'`

To configure the `pg_partman_bgw` background worker, refer to
the [pg_partman documentation](https://github.com/pgpartman/pg_partman/blob/master/doc/pg_partman.md).

## 🛠️ Build Arguments

| Arg                  | Default | Description                                        |
|----------------------|---------|----------------------------------------------------|
| `POSTGRESQL_VERSION` | `18`    | PostgreSQL major version (`postgres:<ver>-trixie`) |
