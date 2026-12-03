"""Entry point:  python __main__.py   (run from inside this folder)."""

import sys
from pathlib import Path

# `ui` and `core` are top-level packages next to this file.
_here = Path(__file__).resolve().parent
if str(_here) not in sys.path:
    sys.path.insert(0, str(_here))

try:  # optional: load API keys etc. from a .env file
    from dotenv import find_dotenv, load_dotenv

    for _candidate in (find_dotenv(usecwd=True), _here / ".env", _here.parent / ".env"):
        if _candidate and Path(_candidate).is_file():
            load_dotenv(_candidate, override=False)
except ImportError:
    pass

from ui.app import run  # noqa: E402

if __name__ == "__main__":
    run()
