#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
THEME_NAME="firefox-meridian"

IMPORT_CHROME='@import "firefox-meridian/userChrome.css"; /* firefox-meridian */'
IMPORT_CONTENT='@import "firefox-meridian/userContent.css"; /* firefox-meridian */'
USERJS_BEGIN="// BEGIN firefox-meridian"
USERJS_END="// END firefox-meridian"

MODE="install"
LINK_MODE=0
SKIP_USERJS=0
SKIP_SYNC=0
PIN_ACCENT=0
INSTALL_SYSTEMD=0
CONFIG_DIR=""
EXPLICIT_PROFILES=()

usage() {
  cat <<'EOF'
Usage: ./scripts/install.sh [options]

Options:
  --profile <dir>     Target a specific Firefox profile directory (repeatable)
  --link              Symlink the theme directory for live editing
  --no-userjs         Skip updating user.js
  --no-sync           Skip syncing Meridian TOML settings
  --pin-accent        Pin named accent from appearance.toml instead of portal AccentColor
  --config-dir <dir>  Override Meridian config directory for sync
  --sync-only         Only regenerate meridian-config.css in installed profiles
  --install-systemd   Install and enable systemd user path unit to sync on Meridian config changes
  --uninstall         Remove theme files, CSS imports, and managed user.js block
  -h, --help          Show this help message
EOF
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --profile)
        [[ $# -ge 2 ]] || { echo "error: --profile requires a directory argument" >&2; exit 1; }
        EXPLICIT_PROFILES+=("$2")
        shift 2
        ;;
      --config-dir)
        [[ $# -ge 2 ]] || { echo "error: --config-dir requires a directory argument" >&2; exit 1; }
        CONFIG_DIR="$2"
        shift 2
        ;;
      --link) LINK_MODE=1; shift ;;
      --no-userjs) SKIP_USERJS=1; shift ;;
      --no-sync) SKIP_SYNC=1; shift ;;
      --pin-accent) PIN_ACCENT=1; shift ;;
      --sync-only) MODE="sync"; shift ;;
      --install-systemd) INSTALL_SYSTEMD=1; shift ;;
      --uninstall) MODE="uninstall"; shift ;;
      -h|--help) usage; exit 0 ;;
      *) echo "error: unknown option: $1" >&2; usage >&2; exit 1 ;;
    esac
  done
}

discover_profiles() {
  python3 "${REPO_DIR}/scripts/sync-meridian.py" --list-profiles
}

upsert_css_import() {
  local target_file="$1"
  local import_line="$2"
  python3 - "$target_file" "$import_line" <<'PY'
import sys
from pathlib import Path

target = Path(sys.argv[1])
import_line = sys.argv[2]
marker = "/* firefox-meridian */"

lines = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
filtered = [line for line in lines if marker not in line and "firefox-meridian/" not in line]

insert_at = 0
if filtered and filtered[0].lstrip().startswith("@charset"):
    insert_at = 1
filtered.insert(insert_at, import_line)

target.parent.mkdir(parents=True, exist_ok=True)
target.write_text("\n".join(filtered) + "\n", encoding="utf-8")
PY
}

remove_css_import() {
  local target_file="$1"
  [[ -f "$target_file" ]] || return 0
  python3 - "$target_file" <<'PY'
import sys
from pathlib import Path

target = Path(sys.argv[1])
marker = "/* firefox-meridian */"
lines = target.read_text(encoding="utf-8").splitlines()
remaining = [line for line in lines if marker not in line and "firefox-meridian/" not in line]
if any(line.strip() for line in remaining):
    target.write_text("\n".join(remaining) + "\n", encoding="utf-8")
else:
    target.unlink()
PY
}

upsert_userjs() {
  local userjs_file="$1"
  local source_userjs="${REPO_DIR}/configuration/user.js"
  python3 - "$userjs_file" "$source_userjs" "$USERJS_BEGIN" "$USERJS_END" <<'PY'
import sys
from pathlib import Path

target = Path(sys.argv[1])
source = Path(sys.argv[2])
begin, end = sys.argv[3], sys.argv[4]

managed_lines = [
    line for line in source.read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.lstrip().startswith("//")
]
block = [begin, *managed_lines, end]

existing = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
cleaned = []
inside = False
for line in existing:
    if line.strip() == begin:
        inside = True
        continue
    if line.strip() == end:
        inside = False
        continue
    if not inside:
        cleaned.append(line)

if cleaned and cleaned[-1].strip():
    cleaned.append("")
cleaned.extend(block)
target.write_text("\n".join(cleaned) + "\n", encoding="utf-8")
PY
}

remove_userjs_block() {
  local userjs_file="$1"
  [[ -f "$userjs_file" ]] || return 0
  python3 - "$userjs_file" "$USERJS_BEGIN" "$USERJS_END" <<'PY'
import sys
from pathlib import Path

target = Path(sys.argv[1])
begin, end = sys.argv[2], sys.argv[3]
lines = target.read_text(encoding="utf-8").splitlines()
cleaned = []
inside = False
for line in lines:
    if line.strip() == begin:
        inside = True
        continue
    if line.strip() == end:
        inside = False
        continue
    if not inside:
        cleaned.append(line)

while cleaned and not cleaned[-1].strip():
    cleaned.pop()

if cleaned:
    target.write_text("\n".join(cleaned) + "\n", encoding="utf-8")
else:
    target.unlink()
PY
}

run_sync() {
  local -a cmd=("python3" "${REPO_DIR}/scripts/sync-meridian.py")
  [[ -n "$CONFIG_DIR" ]] && cmd+=("--config-dir" "$CONFIG_DIR")
  [[ "$PIN_ACCENT" -eq 1 ]] && cmd+=("--pin-accent")
  cmd+=("$@")
  "${cmd[@]}"
}

install_profile() {
  local profile_dir="$1"
  local chrome_dir="${profile_dir}/chrome"
  local theme_dir="${chrome_dir}/${THEME_NAME}"

  mkdir -p "$chrome_dir"
  rm -rf "$theme_dir"

  if [[ "$LINK_MODE" -eq 1 ]]; then
    ln -s "$REPO_DIR" "$theme_dir"
  else
    mkdir -p "$theme_dir"
    cp -a "${REPO_DIR}/userChrome.css" "${REPO_DIR}/userContent.css" "${REPO_DIR}/theme" "${REPO_DIR}/icons" "$theme_dir/"
  fi

  upsert_css_import "${chrome_dir}/userChrome.css" "$IMPORT_CHROME"
  upsert_css_import "${chrome_dir}/userContent.css" "$IMPORT_CONTENT"

  if [[ "$SKIP_USERJS" -eq 0 ]]; then
    upsert_userjs "${profile_dir}/user.js"
  fi

  if [[ "$SKIP_SYNC" -eq 0 ]]; then
    run_sync --profile "$profile_dir"
  fi

  echo "Installed ${THEME_NAME} -> ${profile_dir}"
}

uninstall_profile() {
  local profile_dir="$1"
  local chrome_dir="${profile_dir}/chrome"

  rm -rf "${chrome_dir}/${THEME_NAME}"
  remove_css_import "${chrome_dir}/userChrome.css"
  remove_css_import "${chrome_dir}/userContent.css"
  remove_userjs_block "${profile_dir}/user.js"

  if [[ -d "$chrome_dir" && -z "$(ls -A "$chrome_dir")" ]]; then
    rmdir "$chrome_dir"
  fi

  echo "Removed ${THEME_NAME} from ${profile_dir}"
}

has_user_systemd() {
  command -v systemctl >/dev/null 2>&1 && [[ -S "${XDG_RUNTIME_DIR:-}/bus" ]]
}

install_systemd_units() {
  local unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  mkdir -p "$unit_dir"

  sed "s|@SYNC_SCRIPT@|${REPO_DIR}/scripts/sync-meridian.py|g" \
    "${REPO_DIR}/systemd/firefox-meridian-sync.service" \
    > "${unit_dir}/firefox-meridian-sync.service"
  cp "${REPO_DIR}/systemd/firefox-meridian-sync.path" \
    "${unit_dir}/firefox-meridian-sync.path"

  if has_user_systemd; then
    systemctl --user daemon-reload
    systemctl --user enable --now firefox-meridian-sync.path
    echo "Enabled systemd user path unit: firefox-meridian-sync.path"
  else
    echo "Installed systemd unit files in ${unit_dir} (no active user systemd bus)."
  fi
}

uninstall_systemd_units() {
  local unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  local path_unit="${unit_dir}/firefox-meridian-sync.path"
  local service_unit="${unit_dir}/firefox-meridian-sync.service"

  [[ -f "$path_unit" || -f "$service_unit" ]] || return 0

  if has_user_systemd; then
    systemctl --user disable --now firefox-meridian-sync.path 2>/dev/null || true
  fi
  rm -f "$path_unit" "$service_unit"
  if has_user_systemd; then
    systemctl --user daemon-reload
  fi
  echo "Removed systemd user units from ${unit_dir}"
}

main() {
  parse_args "$@"

  local -a profiles=()
  if [[ ${#EXPLICIT_PROFILES[@]} -gt 0 ]]; then
    profiles=("${EXPLICIT_PROFILES[@]}")
  else
    while IFS= read -r line; do
      [[ -n "$line" ]] && profiles+=("$line")
    done < <(discover_profiles)
  fi

  if [[ ${#profiles[@]} -eq 0 ]]; then
    echo "error: no Firefox profiles found (pass --profile <dir> to specify one)" >&2
    exit 1
  fi

  for profile_dir in "${profiles[@]}"; do
    if [[ ! -d "$profile_dir" ]]; then
      echo "error: profile directory does not exist: ${profile_dir}" >&2
      exit 1
    fi
    case "$MODE" in
      install) install_profile "$profile_dir" ;;
      uninstall) uninstall_profile "$profile_dir" ;;
      sync) run_sync --profile "$profile_dir" ;;
    esac
  done

  if [[ "$MODE" == "uninstall" && ${#EXPLICIT_PROFILES[@]} -eq 0 ]]; then
    uninstall_systemd_units
  elif [[ "$INSTALL_SYSTEMD" -eq 1 && "$MODE" != "uninstall" ]]; then
    install_systemd_units
  fi

  if [[ "$MODE" == "install" ]]; then
    echo "Restart Firefox to apply the theme."
  elif [[ "$MODE" == "uninstall" ]]; then
    echo "Restart Firefox to finish removing the theme."
  fi
}

main "$@"
