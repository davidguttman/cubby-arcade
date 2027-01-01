#!/usr/bin/env bash
# Builds the native Wayland Cog module that app releases carry at
# runtime/native/rg353v/cog-wl/libcogplatform-wl.so for the RG34XXSP.
# Fixes buffer/exportable teardown order so closing Cog never touches a
# destroyed FDO backend, keeps the last picture up while a web process is
# replaced (until the new page has painted), and links directly against the pinned runtime's
# /usr/lib/aarch64-linux-gnu libraries without pulling in GTK4.
set -euo pipefail

COG_SHA=fc426f71c7438e708896c989e268625846abf72eed2dfd053448555db7f8f77b
PATCH_SHA=1071272cdcc4ece9b25a11967b5c7820f773fdacb899af97a35ad16d9e950539
HOLD_PATCH_SHA=75b06104697ab6bcb1770fcc6303ab34ca2a775a167d1a642850304731e45ad9
MODULE_SHA=b8ddeb70b06c09c4f0274a7c8fd50885198e048c8447ef5901173b3344701c22
MESON_VERSION=1.7.2
NINJA_VERSION=1.13.2

project=$(cd "$(dirname "$0")/.." && pwd)
patch_file=$project/rocknix/patches/cog-0.18.4-wl-teardown.patch
hold_patch=$project/rocknix/patches/cog-0.18.4-wl-hold.patch
bundled=$project/runtime/native/rg353v/cog-wl/libcogplatform-wl.so
orig_args=("$@")

usage() {
  cat >&2 <<'EOF'
Usage: rocknix/build-cog-wl.sh COG_0.18.4_SOURCE.tar.gz [--sysroot ARM64_SYSROOT] [--output FILE | --verify]
EOF
  exit 2
}

[[ $# -ge 1 ]] || usage
[[ $1 != --help && $1 != -h ]] || usage
source_tar=$(realpath "$1")
shift

sysroot=
output=$bundled
verify_only=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sysroot) sysroot=$(realpath "${2:?--sysroot requires a directory}"); shift 2 ;;
    --output) output=$(realpath -m "${2:?--output requires a path}"); shift 2 ;;
    --verify) verify_only=1; shift ;;
    *) usage ;;
  esac
done

printf '%s  %s\n' "$COG_SHA" "$source_tar" | sha256sum -c --status
printf '%s  %s\n' "$PATCH_SHA" "$patch_file" | sha256sum -c --status
printf '%s  %s\n' "$HOLD_PATCH_SHA" "$hold_patch" | sha256sum -c --status

audit_elf() {
  local elf=$1
  local dynamic header
  header=$(readelf -h "$elf")
  grep -q 'AArch64' <<<"$header"
  grep -q 'DYN (Shared object file)' <<<"$header"
  dynamic=$(readelf -d -W "$elf")
  ! grep -Eq '\((RPATH|RUNPATH)\)' <<<"$dynamic"
  ! grep -Eq 'libgtk-|libadwaita|libLLVM' <<<"$dynamic"
  for needed in libcogcore.so.9 libWPEWebKit-2.0.so.1 libWPEBackend-fdo-1.0.so.1 libwayland-client.so.0 libwayland-cursor.so.0 libEGL.so.1; do
    grep -Fq "[$needed]" <<<"$dynamic"
  done
}

work=$(mktemp -d "${TMPDIR:-/tmp}/cubby-cog-wl.XXXXXXXX")
trap 'rm -rf "$work"' EXIT

if [[ -n $sysroot ]]; then
  if [[ $(meson --version 2>/dev/null || true) != "$MESON_VERSION" ]] || ! command -v ninja >/dev/null 2>&1; then
    if [[ -z ${CUBBY_COG_WL_UV:-} ]] && command -v uv >/dev/null 2>&1; then
      exec env CUBBY_COG_WL_UV=1 uv run --with "meson==$MESON_VERSION" --with "ninja==$NINJA_VERSION" "$0" "${orig_args[@]}"
    fi
    echo "Expected meson $MESON_VERSION and ninja on PATH (or uv available)" >&2
    exit 1
  fi
  [[ -d $sysroot/usr/lib/aarch64-linux-gnu ]] || { echo "Invalid AArch64 sysroot: $sysroot" >&2; exit 1; }
  mkdir "$work/src"
  tar -xzf "$source_tar" -C "$work/src" --strip-components=1
  patch -d "$work/src" -p1 < "$patch_file" >/dev/null
  patch -d "$work/src" -p1 < "$hold_patch" >/dev/null
  cat > "$work/cross.ini" <<EOF
[binaries]
c_ld = 'lld'
cpp_ld = 'lld'
c = ['/usr/bin/clang', '--target=aarch64-linux-gnu', '--sysroot=$sysroot', '--gcc-toolchain=$sysroot/usr']
cpp = ['/usr/bin/clang++', '--target=aarch64-linux-gnu', '--sysroot=$sysroot', '--gcc-toolchain=$sysroot/usr']
ar = '/usr/bin/llvm-ar'
strip = '/usr/bin/llvm-strip'
pkg-config = '/usr/bin/pkg-config'

[properties]
needs_exe_wrapper = true
sys_root = '$sysroot'
pkg_config_libdir = ['$sysroot/usr/lib/aarch64-linux-gnu/pkgconfig', '$sysroot/usr/share/pkgconfig']

[host_machine]
system = 'linux'
cpu_family = 'aarch64'
cpu = 'cortex-a53'
endian = 'little'

[built-in options]
c_args = ['-mcpu=cortex-a53', '-fno-asynchronous-unwind-tables', '-ffile-prefix-map=$work/src=/build/cog', '-ffile-prefix-map=$work/build=/build/out']
cpp_args = ['-mcpu=cortex-a53', '-ffile-prefix-map=$work/src=/build/cog', '-ffile-prefix-map=$work/build=/build/out']
EOF
  meson setup "$work/build" "$work/src" --cross-file="$work/cross.ini" \
    -Doptimization=2 -Ddebug=false -Db_ndebug=false --wrap-mode=nodownload \
    --prefix=/usr --libdir=lib/aarch64-linux-gnu -Dplatforms=wayland -Dwpe_api=2.0 \
    -Dprograms=false -Dwayland_weston_direct_display=false \
    -Dwayland_weston_content_protection=false -Ddocumentation=false -Dmanpages=false >/dev/null
  ninja -C "$work/build" platform/wayland/libcogplatform-wl.so >/dev/null
  DESTDIR="$work/stage" meson install --no-rebuild -C "$work/build" >/dev/null
  llvm-strip --strip-unneeded -o "$work/libcogplatform-wl.so" \
    "$work/stage/usr/lib/aarch64-linux-gnu/cog/modules/libcogplatform-wl.so"
else
  docker run --rm --platform linux/arm64 \
    -v "$source_tar:/in/cog.tar.gz:ro" -v "$patch_file:/in/wl.patch:ro" -v "$hold_patch:/in/hold.patch:ro" \
    -v "$work:/out" debian:trixie-20261020 bash -euxc '
      printf "%s\n" \
        "deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20261027T000000Z/ trixie main" \
        "deb [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/20261027T000000Z/ trixie-security main" \
        > /etc/apt/sources.list
      rm -f /etc/apt/sources.list.d/*
      apt-get update -qq
      DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
        clang lld llvm meson ninja-build pkg-config patch ca-certificates \
        libc6-dev libwpewebkit-2.0-dev=2.48.3-1 libwpebackend-fdo-1.0-dev=1.16.0-1 \
        libwayland-dev libwayland-bin wayland-protocols libepoxy-dev libcairo2-dev libegl-dev libdrm-dev
      mkdir /src; tar -xzf /in/cog.tar.gz -C /src --strip-components=1; cd /src
      patch -p1 < /in/wl.patch
      patch -p1 < /in/hold.patch
      CC=clang CXX=clang++ CFLAGS="-mcpu=cortex-a53 -fno-asynchronous-unwind-tables -ffile-prefix-map=/src=/build/cog -ffile-prefix-map=/build=/build/out" \
        LDFLAGS="-fuse-ld=lld" meson setup /build /src -Doptimization=2 -Ddebug=false -Db_ndebug=false \
        --prefix=/usr --libdir=lib/aarch64-linux-gnu -Dplatforms=wayland -Dwpe_api=2.0 \
        -Dprograms=false -Dwayland_weston_direct_display=false \
        -Dwayland_weston_content_protection=false -Ddocumentation=false -Dmanpages=false
      ninja -C /build platform/wayland/libcogplatform-wl.so
      DESTDIR=/stage meson install --no-rebuild -C /build
      llvm-strip --strip-unneeded -o /out/libcogplatform-wl.so \
        /stage/usr/lib/aarch64-linux-gnu/cog/modules/libcogplatform-wl.so
      chown --reference=/out /out/libcogplatform-wl.so
    '
fi

audit_elf "$work/libcogplatform-wl.so"
chmod 0755 "$work/libcogplatform-wl.so"

if (( verify_only )); then
  actual_sha=$(sha256sum "$work/libcogplatform-wl.so" | awk '{print $1}')
  [[ $actual_sha == "$MODULE_SHA" ]] || { echo "Rebuilt SHA-256 mismatch: got $actual_sha, expected $MODULE_SHA" >&2; exit 1; }
  printf '%s  %s\n' "$MODULE_SHA" "$bundled" | sha256sum -c --status
  cmp -s "$work/libcogplatform-wl.so" "$bundled"
  echo "Verified byte-identical $bundled ($MODULE_SHA)"
  exit 0
fi

mkdir -p "$(dirname "$output")"
install -m 0755 "$work/libcogplatform-wl.so" "$output"
sha256sum "$output"
