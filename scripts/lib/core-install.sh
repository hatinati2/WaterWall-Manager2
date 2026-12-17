#!/usr/bin/env bash
# Pinned official WaterWall Core release installer helpers.
# This file is sourced by the Manager 2 installer; it does not change host state.

WWM2_CORE_VERSION="1.6.4"
WWM2_CORE_RELEASE="v1.6.4"

wwm2_select_core_asset() {
  local machine
  machine="$(uname -m)"
  case "$machine" in
    x86_64|amd64)
      WWM2_CORE_ARCH="linux-x64"
      WWM2_CORE_ASSET="Waterwall-linux-gcc-x64.zip"
      WWM2_CORE_SHA256="c271b060f65e383ca0ddcb15e7f8687aeee1dca65794ef311505f65242788815"
      ;;
    aarch64|arm64)
      WWM2_CORE_ARCH="linux-arm64"
      WWM2_CORE_ASSET="Waterwall-linux-gcc-arm64.zip"
      WWM2_CORE_SHA256="612f67655757e5746c4dd4003f43e3adfbdf6816c925e135cf7c2f3539ea37ea"
      ;;
    *)
      printf 'Unsupported CPU architecture for the pinned WaterWall Core release: %s\n' "$machine" >&2
      return 2
      ;;
  esac
  WWM2_CORE_RELEASE_URL="https://github.com/radkesvat/WaterWall/releases/download/$WWM2_CORE_RELEASE/$WWM2_CORE_ASSET"
  export WWM2_CORE_VERSION WWM2_CORE_RELEASE WWM2_CORE_ARCH WWM2_CORE_ASSET
  export WWM2_CORE_SHA256 WWM2_CORE_RELEASE_URL
}

wwm2_download_core_archive() {
  local archive="$1"
  curl --fail --location --silent --show-error --retry 2 --connect-timeout 10 --max-time 240 \
    "$WWM2_CORE_RELEASE_URL" --output "$archive" || {
      printf '%s\n' "Could not download the official WaterWall Core release." >&2
      return 1
    }
  if ! printf '%s  %s\n' "$WWM2_CORE_SHA256" "$archive" | sha256sum --check --status; then
    rm -f -- "$archive"
    printf '%s\n' "The WaterWall Core archive checksum did not match the official release digest." >&2
    return 1
  fi
}

wwm2_extract_core_binary() {
  local archive="$1"
  local output="$2"
  python3 - "$archive" "$output" <<'PY'
from pathlib import Path
import shutil
import stat
import sys
from zipfile import ZipFile, BadZipFile

archive, output = map(Path, sys.argv[1:])
try:
    with ZipFile(archive) as bundle:
        files = [entry for entry in bundle.infolist() if not entry.is_dir()]
        if len(files) != 1 or files[0].filename != "Waterwall":
            raise ValueError("The official Core archive must contain exactly one Waterwall executable.")
        entry = files[0]
        if stat.S_ISLNK((entry.external_attr >> 16) & 0xFFFF):
            raise ValueError("The Core archive contains a symbolic link.")
        if entry.file_size < 1_000_000 or entry.file_size > 100_000_000:
            raise ValueError("The Core executable size is outside the expected release bounds.")
        with bundle.open(entry) as source, output.open("xb") as destination:
            shutil.copyfileobj(source, destination)
        if output.stat().st_size != entry.file_size:
            raise ValueError("The extracted Core executable size did not match the archive metadata.")
except (BadZipFile, OSError, ValueError) as exc:
    output.unlink(missing_ok=True)
    print(f"Could not safely extract the official WaterWall Core archive: {exc}", file=sys.stderr)
    raise SystemExit(1)
PY
  chmod 0755 "$output"
}

wwm2_verify_core_binary() {
  local binary="$1"
  local version_output
  version_output="$("$binary" --version 2>&1)" || {
    printf '%s\n' "The downloaded WaterWall Core binary could not be executed on this server." >&2
    return 1
  }
  if [[ "$version_output" != "Waterwall version $WWM2_CORE_VERSION" ]]; then
    printf '%s\n' "The WaterWall Core binary reported an unexpected version." >&2
    return 1
  fi
}
