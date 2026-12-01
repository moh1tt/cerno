#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Docker creates a missing bind-mount source (e.g. ./data/local) as root. Give the data
# dir to the unprivileged `cerno` user, then run the command as that user.
set -eu

if [ "$(id -u)" = "0" ]; then
  mkdir -p "$CERNO_DATA_DIR"
  # In demo mode: seed the data dir from the pre-baked databases on first boot.
  if [ "${CERNO_DEMO:-false}" = "true" ] && [ -d /app/demo-data ]; then
    for f in /app/demo-data/*.sqlite /app/demo-data/*.duckdb; do
      [ -f "$f" ] || continue
      name="$(basename "$f")"
      dest="$CERNO_DATA_DIR/$name"
      if [ ! -f "$dest" ]; then
        echo "cerno: seeding $name from pre-baked demo data"
        cp "$f" "$dest"
        chown cerno:cerno "$dest" 2>/dev/null || true
      fi
    done
  fi
  chown cerno:cerno "$CERNO_DATA_DIR" 2>/dev/null || true
  exec setpriv --reuid=cerno --regid=cerno --init-groups -- "$@"
fi
# Already started with --user: run as given.
exec "$@"
