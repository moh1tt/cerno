#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Docker creates a missing bind-mount source (e.g. ./data/local) as root. Give the data
# dir to the unprivileged `cerno` user, then run the command as that user.
set -eu

if [ "$(id -u)" = "0" ]; then
  mkdir -p "$CERNO_DATA_DIR"
  chown cerno:cerno "$CERNO_DATA_DIR" 2>/dev/null || true
  exec setpriv --reuid=cerno --regid=cerno --init-groups -- "$@"
fi
# Already started with --user: run as given.
exec "$@"
