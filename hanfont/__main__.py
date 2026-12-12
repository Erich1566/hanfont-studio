"""Allow running the CLI via `python -m hanfont`."""

import sys
from hanfont.cli import main

if __name__ == "__main__":
    sys.exit(main())
