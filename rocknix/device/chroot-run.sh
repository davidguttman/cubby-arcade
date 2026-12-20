#!/bin/bash
set -euo pipefail
# Keep signed app inventories exact; Python caches are not release payloads.
export PYTHONDONTWRITEBYTECODE=1
# Device policy travels in the signed launcher, so updates retain the host's GPU.
# Match actual device-tree models, never infer compatibility from a device node.
graphics_driver() {
  case "$1" in
    'Anbernic RG353V') printf '%s\n' kbase ;;
    'Anbernic RG34XX-SP') printf '%s\n' panfrost ;;
    *) printf 'Cubby: unsupported device: %s\n' "$1" >&2; return 1 ;;
  esac
}

configure_graphics() {
  GRAPHICS_LIBRARY_PATH=/opt/cubby-cog-gtk4-kiosk/lib/aarch64-linux-gnu
  case "$1" in
    panfrost)
      # H700 uses kernel Panfrost and the pinned runtime's Mesa. Leave the
      # original Bubblewrap binary and its normal DRM handling untouched.
      [ -d /dev/dri ]
      ;;
    kbase)
      # RG353V's pinned kernel needs only this verified host graphics closure,
      # never host libc or a broad host /usr mount.
      [ -c /dev/mali0 ]
      [ -c /dev/dma_heap/system ]
      mkdir -p "$ROOT/usr/lib/rocknix-gpu"
      while read -r expected library; do
        source=$(readlink -f "/usr/lib/$library")
        [ -f "$source" ] || { echo "Cubby: missing ROCKNIX GPU library $library" >&2; exit 1; }
        printf '%s  %s\n' "$expected" "$source" | sha256sum -c -s
        target="$ROOT/usr/lib/rocknix-gpu/$library"
        [ ! -L "$target" ]
        [ -e "$target" ] || touch "$target"
        mount --bind "$source" "$target"
        mount -o remount,bind,ro "$target"
      done <<'GPU_LIBRARIES'
7d1102a454df100cbf4ecada381aadf51050c4b1795221c5d881073e728d5448 libEGL.so.1
88e5534e0763a5465be5a9c747cddeef1b06edb97dd4e6ecccc7f36ce21d5dfa libGLESv2.so.2
150d90ace2f01be82f9df042205b2902e30ac5336cc45b915410a7ec8428d775 libgbm.so.1
605e3a5caf1be62bb48d97b1168434257355d56db5e3be9b515cfa742c173118 libmali.so.1
cc5acbd57a64808d8cb3892745c87c30df3b5bae79e57142005ced48b15b8564 libmali-hook.so.1
GPU_LIBRARIES
      # Preserve every original Bubblewrap argument and the sandbox itself. Both
      # aliases are mounts in this private namespace; original runtime bytes remain.
      [ -e "$ROOT/usr/bin/bwrap.cubby-original" ] || touch "$ROOT/usr/bin/bwrap.cubby-original"
      mount --bind "$ROOT/usr/bin/bwrap" "$ROOT/usr/bin/bwrap.cubby-original"
      mount --bind "$RELEASE/device/bwrap-dma-heap.py" "$ROOT/usr/bin/bwrap"
      GRAPHICS_LIBRARY_PATH=/usr/lib/rocknix-gpu:$GRAPHICS_LIBRARY_PATH
      ;;
    *) printf 'Cubby: unsupported graphics driver: %s\n' "$1" >&2; return 1 ;;
  esac
}

RELEASE=$1
MODEL=$(cat /proc/device-tree/model 2>/dev/null | tr -d '\000' || true)
GRAPHICS_DRIVER=$(graphics_driver "$MODEL")
BASE=/storage/cubby
# BusyBox remount looks up canonical mount targets, not release symlink aliases.
ROOT=$(readlink -f "$RELEASE/rootfs")
mkdir -p "$BASE/state" "$ROOT/var/lib/handheld" "$ROOT/opt/cubby" \
  "$ROOT/run/host-runtime" "$ROOT/run/udev" "$ROOT/run/cubby-network" "$ROOT/run/cubby-updater"
# Never unmount another task's mounts. Our service owns this private namespace.
if [ "${CUBBY_MOUNT_NAMESPACE:-}" != yes ]; then
  exec unshare --mount --propagation private env CUBBY_MOUNT_NAMESPACE=yes "$0" "$RELEASE"
fi
stage_mp=
if [ -f "$ROOT/rootfs.sq" ]; then
  stage_mp=$(mktemp -d /run/cubby-sq.XXXXXX)
  mount -t tmpfs -o mode=0755,nodev,nosuid,size=32m tmpfs "$stage_mp"
  mkdir -p "$stage_mp/lower" "$stage_mp/upper" "$stage_mp/work"
  mount -t squashfs -o loop,ro,nodev,nosuid "$ROOT/rootfs.sq" "$stage_mp/lower"
  mount -t overlay -o nodev,nosuid,lowerdir="$stage_mp/lower",upperdir="$stage_mp/upper",workdir="$stage_mp/work" overlay "$ROOT"
  umount -l "$stage_mp/lower" "$stage_mp"
  rmdir "$stage_mp"
  stage_mp=
  mkdir -p "$ROOT/var/lib/handheld" "$ROOT/opt/cubby" \
    "$ROOT/run/host-runtime" "$ROOT/run/udev" "$ROOT/run/cubby-network" "$ROOT/run/cubby-updater"
fi
clock_pid=
if [ "$GRAPHICS_DRIVER" = panfrost ] && [ ! -e /var/run/0-runtime-dir/cubby-ui-ready ] \
    && [ ! -e /run/cubby-boot-clocks ] && [ -w /sys/devices/system/cpu/cpufreq/policy0/scaling_governor ]; then
  (
    set +e
    cpu=/sys/devices/system/cpu/cpufreq/policy0
    gpu=/sys/devices/platform/soc/1800000.gpu/devfreq/1800000.gpu
    [ "$(cat "$cpu/scaling_max_freq" 2>/dev/null)" = 1416000 ] || exit 0
    [ "$(cat "$cpu/boost" 2>/dev/null)" = 0 ] || exit 0
    temp=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 60000)
    [ "$temp" -lt 60000 ] 2>/dev/null || exit 0
    cpu_prev=$(cat "$cpu/scaling_governor" 2>/dev/null)
    [ -n "$cpu_prev" ] || exit 0
    gpu_prev=
    if [ -w "$gpu/governor" ] && grep -qw performance "$gpu/available_governors" 2>/dev/null; then
      gpu_prev=$(cat "$gpu/governor" 2>/dev/null)
    fi
    claim=/run/.cubby-boot-clocks.$$
    lock=/run/cubby-boot-clocks
    printf '%s %s\n' "$cpu_prev" "$gpu_prev" > "$claim" 2>/dev/null || exit 0
    if ! ln "$claim" "$lock" 2>/dev/null; then
      rm -f "$claim"
      exit 0
    fi
    rm -f "$claim"
    restore_clocks() {
      if [ -f "$lock" ]; then
        if [ -n "$cpu_prev" ] && [ "$(cat "$cpu/scaling_governor" 2>/dev/null)" = performance ]; then
          printf '%s\n' "$cpu_prev" > "$cpu/scaling_governor" 2>/dev/null
        fi
        if [ -n "$gpu_prev" ] && [ "$(cat "$gpu/governor" 2>/dev/null)" = performance ]; then
          printf '%s\n' "$gpu_prev" > "$gpu/governor" 2>/dev/null
        fi
        rm -f "$lock"
      fi
    }
    trap restore_clocks EXIT
    trap 'exit 0' TERM INT
    [ "$cpu_prev" = performance ] || printf 'performance\n' > "$cpu/scaling_governor" 2>/dev/null
    [ -z "$gpu_prev" ] || [ "$gpu_prev" = performance ] || printf 'performance\n' > "$gpu/governor" 2>/dev/null
    reasserted=0
    for ((i=0; i<150; i++)); do
      [ ! -f /var/run/0-runtime-dir/cubby-ui-ready ] || break
      t=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 60000)
      [ "$t" -lt 60000 ] 2>/dev/null || break
      if [ "$reasserted" = 0 ] && [ -f /run/rocknix/start.games ]; then
        cur_gov=$(cat "$cpu/scaling_governor" 2>/dev/null)
        if [ -n "$cur_gov" ] && [ "$cur_gov" != performance ]; then
          cpu_prev=$cur_gov
          printf 'performance\n' > "$cpu/scaling_governor" 2>/dev/null
          reasserted=1
        fi
      fi
      sleep .2
    done
  ) &
  clock_pid=$!
fi
# Bubblewrap must be able to make the chroot root a slave mount.
mount --bind "$ROOT" "$ROOT"
mount --rbind /dev "$ROOT/dev"
mount --make-rslave "$ROOT/dev"
mount -t proc proc "$ROOT/proc"
mount --rbind /sys "$ROOT/sys"
mount --make-rslave "$ROOT/sys"
mount --bind /run/udev "$ROOT/run/udev"
mount --bind /var/run/0-runtime-dir "$ROOT/run/host-runtime"
# The accessibility D-Bus returns its native absolute runtime path. /var/run
# inside Debian points to /run: preserve that alias without exposing host /run.
[ ! -e "$ROOT/run/0-runtime-dir" ] || [ -L "$ROOT/run/0-runtime-dir" ]
ln -sfn host-runtime "$ROOT/run/0-runtime-dir"
configure_graphics "$GRAPHICS_DRIVER"
mount --bind "$BASE/state" "$ROOT/var/lib/handheld"
mount --bind "$RELEASE/app" "$ROOT/opt/cubby"
# Copy only public resolver configuration; never host identity or credentials.
rm -f "$ROOT/etc/resolv.conf"
cp /etc/resolv.conf "$ROOT/etc/resolv.conf"
# Keep NetworkManager and its D-Bus outside the browser's chroot. The client
# receives only a private UNIX socket and readiness file, never the system bus or host /etc.
NETWORK_DIR=$(mktemp -d /run/cubby-network.XXXXXX)
network_pid=
browser_pid=
clock_pid=${clock_pid:-}
cleanup() {
  [ -z "$browser_pid" ] || kill "$browser_pid" 2>/dev/null || true
  [ -z "$network_pid" ] || kill "$network_pid" 2>/dev/null || true
  [ -z "$clock_pid" ] || kill "$clock_pid" 2>/dev/null || true
  [ -z "$browser_pid" ] || wait "$browser_pid" 2>/dev/null || true
  [ -z "$network_pid" ] || wait "$network_pid" 2>/dev/null || true
  [ -z "$clock_pid" ] || wait "$clock_pid" 2>/dev/null || true
  rm -f "$NETWORK_DIR/ready" "$NETWORK_DIR/socket"
  rmdir "$NETWORK_DIR"
  if [ -n "${stage_mp:-}" ]; then
    umount -l "$stage_mp/lower" "$stage_mp" 2>/dev/null || true
    rmdir "$stage_mp" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
# Mount this session's empty directory before the helper can bind its socket.
mount --bind "$NETWORK_DIR" "$ROOT/run/cubby-network"
if [ -S /run/cubby-updater/socket ]; then
  mount --bind /run/cubby-updater "$ROOT/run/cubby-updater"
fi
/usr/bin/python3 "$RELEASE/app/rocknix/network.py" --socket "$NETWORK_DIR/socket" --state "$BASE/state" &
network_pid=$!
# Pass the validated device-tree identity explicitly, never via an inherited hint.
chroot "$ROOT" /usr/bin/env CUBBY_IMPORT_GATE=1 LD_LIBRARY_PATH="$GRAPHICS_LIBRARY_PATH" \
  /bin/bash /opt/cubby/rocknix/session.sh "$MODEL" &
browser_pid=$!
for ((n=0; n<250; n++)); do
  kill -0 "$network_pid"
  [ ! -S "$NETWORK_DIR/socket" ] || break
  sleep .02
done
[ -S "$NETWORK_DIR/socket" ]
# A helper that exits just after bind leaves a socket behind. Give it a short
# poll to exit, then approve this session only if both checks still pass.
sleep .02
[ -S "$NETWORK_DIR/socket" ]
kill -0 "$network_pid"
: > "$NETWORK_DIR/ready"
wait "$browser_pid"
