#!/bin/sh
# Container entrypoint (PIANO.md §7).
#
# Started as root: create the data folder, give it (and anything inside not yet owned by the
# app user, e.g. a bind mount created by Docker as root) to uid/gid 1000, then drop privileges
# and exec the command, which becomes PID 1 and receives the stop signals directly.
# Started as any other user (e.g. `user: "1000:1000"` in compose): just check the folder.
set -eu

APP_UID=1000
APP_GID=1000
DATA_DIR="${MESTOLO_DATA_DIR:-/data}"

if [ "$(id -u)" = "0" ]; then
    mkdir -p "$DATA_DIR"
    # Only entries with the wrong owner are touched, so a large photo folder costs little.
    # -h: change a symlink itself, never the file it points to.
    find "$DATA_DIR" -xdev \( ! -user "$APP_UID" -o ! -group "$APP_GID" \) \
        -exec chown -h "$APP_UID:$APP_GID" {} +
    exec setpriv --reuid="$APP_UID" --regid="$APP_GID" --init-groups --no-new-privs -- "$@"
fi

if [ ! -d "$DATA_DIR" ] || [ ! -w "$DATA_DIR" ]; then
    echo "mestolo: $DATA_DIR is missing or not writable by uid $(id -u)." >&2
    echo "mestolo: start the container as root (the default) so the entrypoint can fix it," >&2
    echo "mestolo: or give the folder to uid $(id -u) on the host." >&2
    exit 1
fi
exec "$@"
