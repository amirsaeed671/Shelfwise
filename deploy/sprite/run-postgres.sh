#!/usr/bin/env bash
# Sprite service: Postgres 18 + pgvector. /run is tmpfs and is empty after a cold
# restart, so recreate the socket directory before starting.
set -euo pipefail
sudo mkdir -p /var/run/postgresql
sudo chown postgres:postgres /var/run/postgresql
exec sudo -u postgres /usr/lib/postgresql/18/bin/postgres \
  -D /var/lib/postgresql/18/main \
  -c config_file=/etc/postgresql/18/main/postgresql.conf
