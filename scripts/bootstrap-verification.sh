#!/usr/bin/env bash
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
mode=${1:-ubuntu}
mkdir -p "$repo/.tools"

case "$mode" in
    ubuntu)
        install_dir="$repo/.tools/verilator-deb"
        mkdir -p "$install_dir"
        cd "$install_dir"
        package=verilator_5.032-1_amd64.deb
        if [[ ! -f "$package" ]]; then
            apt download verilator:amd64=5.032-1
        fi
        printf '%s  %s\n' 0e3b3ee4e232e10d8e0f8353d8b45db47649ff3757cbd251688b7c894a7cb105 "$package" | sha256sum -c -
        dpkg-deb -x "$package" "$install_dir"
        VERILATOR_ROOT="$install_dir/usr/share/verilator" "$install_dir/usr/bin/verilator" --version
        ;;
    oss)
        stamp=20261130
        release=2026-11-30
        downloads="$repo/.tools/downloads"
        archive="oss-cad-suite-linux-x64-$stamp.tgz"
        mkdir -p "$downloads"
        cd "$downloads"
        if [[ ! -f "$archive" ]]; then
            curl --fail --location --retry 3 --output "$archive.part" \
                "https://github.com/YosysHQ/oss-cad-suite-build/releases/download/$release/$archive"
            mv "$archive.part" "$archive"
        fi
        printf '%s  %s\n' 854854d1763bfb4bd3bb8af99b6a04c0e9df86cf83f9c66e2616337e6c3130f5 "$archive" | sha256sum -c -
        tar -xzf "$archive" -C "$repo/.tools"
        "$repo/.tools/oss-cad-suite/bin/verilator" --version
        ;;
    *)
        echo "Usage: scripts/bootstrap-verification.sh [ubuntu|oss]" >&2
        exit 2
        ;;
esac
