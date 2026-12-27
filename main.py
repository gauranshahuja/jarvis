"""Start JARVIS: double-click run.bat, or  .venv\\Scripts\\python.exe main.py"""

import sys

if sys.stdout is None:          # started with Windows, without a console
    from jarvis.paths import data
    sys.stdout = sys.stderr = open(data("jarvis.log"), "w", encoding="utf-8", buffering=1)

from jarvis.app import main  # noqa: E402

if __name__ == "__main__":
    main()
