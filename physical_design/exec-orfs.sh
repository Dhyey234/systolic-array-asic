#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$repo/physical_design/toolchain.env"
bundle="$repo/.tools/orfs-bundle/rootfs"
entry='source /OpenROAD-flow-scripts/env.sh >&2 &&
cd /OpenROAD-flow-scripts/flow &&
exec "$@"'

if [[ $# == 0 ]]; then
    echo "Usage: physical_design/exec-orfs.sh COMMAND [ARGUMENT ...]" >&2
    exit 2
fi

runtime=${PD_RUNTIME:-}
if [[ -z "$runtime" ]]; then
    if [[ -d "$bundle/OpenROAD-flow-scripts/flow" ]]; then
        runtime=rootless
    else
        runtime=docker
    fi
fi

case "$runtime" in
    docker)
        exec docker run --rm --platform linux/amd64 --user "$(id -u):$(id -g)" \
            --env HOME=/tmp --mount "type=bind,src=$repo,dst=/work" \
            "$ORFS_IMAGE" bash -c "$entry" orfs "$@"
        ;;
    rootless)
        if [[ ! -d "$bundle/OpenROAD-flow-scripts/flow" ]]; then
            echo "Run physical_design/bootstrap.sh rootless first." >&2
            exit 2
        fi
        mkdir -p "$bundle/work"
        exec unshare --user --map-root-user --mount --propagation private \
            bash -ceu '
                repo=$1
                rootfs=$2
                entry=$3
                shift 3
                mount --bind "$repo" "$rootfs/work"
                mount --rbind /proc "$rootfs/proc"
                mount --rbind /dev "$rootfs/dev"
                exec chroot "$rootfs" /usr/bin/env -i HOME=/tmp TERM=dumb \
                    VIRTUAL_ENV=/opt/orfs-python \
                    PATH=/opt/orfs-python/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
                    /bin/bash -c "$entry" orfs "$@"
            ' rootless-orfs "$repo" "$bundle" "$entry" "$@"
        ;;
    *)
        printf 'Unknown PD_RUNTIME %s. Use rootless or docker.\n' "$runtime" >&2
        exit 2
        ;;
esac
