#!/usr/bin/env bash
# Deprecated: Core control is now handled by the restricted Unix-socket broker.
set -Eeuo pipefail
printf '%s\n' "The Core controller is installed by Manager 2. Run service actions from the panel." >&2
exit 64
