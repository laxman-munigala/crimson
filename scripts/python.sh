# Shared by the scripts that use Python. need_python <requirements file> installs those packages
# into .venv the first time, and again when the file changes.
need_python() {
  command -v python3 >/dev/null || { echo "error: this needs Python 3.12 or newer" >&2; exit 1; }
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || { echo "error: this needs Python 3.12 or newer" >&2; exit 1; }
  local stamp="$root/.venv/$(echo "$1" | tr / -)"
  cmp -s "$root/$1" "$stamp" && return
  echo "Setting up Python packages (first time only)" >&2
  # Python itself fails here when venv support is missing, and leaves a folder that doesn't work.
  if ! "$root/.venv/bin/python" -c 'import pip, sys; sys.exit(sys.prefix == sys.base_prefix)' 2>/dev/null; then
    if ! python3 -m venv --clear "$root/.venv" >&2; then
      rm -rf "$root/.venv"
      echo "error: Python can't create a virtual environment. On Ubuntu or Debian: sudo apt install python3-venv" >&2
      exit 1
    fi
  fi
  "$root/.venv/bin/python" -m pip install -q --disable-pip-version-check -r "$root/$1" >&2
  cp "$root/$1" "$stamp"
}
