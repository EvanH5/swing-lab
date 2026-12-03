"""Where the logged data lives.

PROJECT (the folder that holds data/) is, in order:
  1. $GPP_PROJECT, if set
  2. this repository, if it has a data/ folder (the default)
  3. ~/Swing Lab
VAULT is an optional notes folder ($GPP_VAULT) where the logger can also write a session summary.
CODE is always this repository.
"""
import os
from pathlib import Path

CODE = Path(__file__).resolve().parent.parent
FALLBACK = Path.home() / "Swing Lab"


def _project():
    env = os.environ.get("GPP_PROJECT")
    if env:
        return Path(env).expanduser()
    if (CODE / "data").is_dir():
        return CODE
    return FALLBACK


PROJECT = _project()
VAULT = Path(os.environ["GPP_VAULT"]).expanduser() if os.environ.get("GPP_VAULT") else PROJECT / "notes"

if __name__ == "__main__":          # used by the .command launchers
    import sys
    print({"code": CODE, "project": PROJECT, "vault": VAULT}.get(sys.argv[1] if len(sys.argv) > 1 else "project"))
