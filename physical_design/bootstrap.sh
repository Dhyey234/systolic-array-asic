#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source "$repo/physical_design/toolchain.env"
tool_dir="$repo/.tools"
bundle="$tool_dir/orfs-bundle"

if [[ ${1:-rootless} == docker ]]; then
    docker pull --platform linux/amd64 "$ORFS_IMAGE"
    exit
fi

if [[ ${1:-rootless} != rootless ]]; then
    echo "Usage: physical_design/bootstrap.sh [rootless|docker]" >&2
    exit 2
fi

if [[ -d "$bundle/rootfs/OpenROAD-flow-scripts/flow" ]]; then
    printf 'OpenROAD Flow Scripts bundle already present at %s\n' "$bundle"
    exit
fi

if [[ $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
    echo "Rootless bootstrap requires x86-64 Linux. Use the Docker option on other hosts." >&2
    exit 2
fi

if ! unshare --user --map-root-user --mount true; then
    echo "User and mount namespaces are unavailable. Use the Docker option." >&2
    exit 2
fi

mkdir -p "$tool_dir"
if command -v skopeo >/dev/null && command -v umoci >/dev/null; then
    skopeo_bin=$(command -v skopeo)
    umoci_bin=$(command -v umoci)
else
    # Extract Ubuntu packages into the workspace. No apt install or sudo is used.
    host_tools="$tool_dir/oci-tools"
    mkdir -p "$host_tools/debs"
    (
        cd "$host_tools/debs"
        apt download skopeo umoci libgpgme45
        for package in ./*.deb; do
            dpkg-deb -x "$package" "$host_tools"
        done
    )
    skopeo_bin="$host_tools/usr/bin/skopeo"
    umoci_bin="$host_tools/usr/bin/umoci"
    export LD_LIBRARY_PATH="$host_tools/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi

oci="$tool_dir/orfs-oci"
"$skopeo_bin" --insecure-policy copy --image-parallel-copies 2 --preserve-digests \
    "docker://$ORFS_IMAGE" "oci:$oci:flow"
scratch=$(mktemp -d "$tool_dir/orfs-unpack.XXXXXX")
"$umoci_bin" unpack --rootless --image "$oci:flow" "$scratch/bundle"
mv -T "$scratch/bundle" "$bundle"
rmdir "$scratch"
