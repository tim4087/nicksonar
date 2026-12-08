#!/usr/bin/env bash
# nicksonar bootstrap installer.
#
#   curl -fsSL https://raw.githubusercontent.com/tim4087/nicksonar/main/install.sh | bash
#
# Or, from a checkout:  bash install.sh
set -euo pipefail

SOURCE_URL="https://raw.githubusercontent.com/tim4087/nicksonar/main/nicksonar"

if [[ ${EUID} -eq 0 ]]; then
  DEST="/usr/local/bin"
else
  DEST="${HOME}/.local/bin"
fi

tmp=""
cleanup() { [[ -n $tmp ]] && rm -f "$tmp"; }
trap cleanup EXIT

if [[ -f ./nicksonar && -d ./tests ]]; then
  src="./nicksonar"
else
  tmp="$(mktemp /tmp/nicksonar.XXXXXX)"
  curl -fsSL "$SOURCE_URL" -o "$tmp"
  src="$tmp"
fi

mkdir -p "$DEST"
install -m 0755 "$src" "$DEST/nicksonar"

if ! "$DEST/nicksonar" --version >/dev/null 2>&1; then
  echo "warning: installed, but 'nicksonar --version' failed — check python3" >&2
  exit 1
fi

echo "installed: $DEST/nicksonar ($("$DEST/nicksonar" --version))"
case ":$PATH:" in
  *":$DEST:"*) ;;
  *) echo "note: $DEST is not in your PATH" ;;
esac
echo "first run will download the site database (480+ sites, ~100 KiB)"
