#!/bin/sh
# Entry point inside the Flatpak sandbox.

# Keep projects in the same host folder as the other Linux packages instead of ~/.var/app.
export NANDLAND_STUDIO_DATA="${NANDLAND_STUDIO_DATA:-${HOST_XDG_DATA_HOME:-$HOME/.local/share}/nandland-studio}"

exec /app/lib/nandland-studio/NandlandStudio "$@"
