from __future__ import annotations

import os
import sys
from pathlib import Path

from streamlit.web import cli as stcli


def main() -> None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    os.chdir(base)
    ui_path = str(base / "ui.py")
    sys.argv = [
        "streamlit",
        "run",
        ui_path,
        "--global.developmentMode=false",
        "--server.address=127.0.0.1",
        "--server.port=8501",
        "--browser.serverAddress=127.0.0.1",
        "--browser.gatherUsageStats=false",
    ]
    raise SystemExit(stcli.main())


if __name__ == "__main__":
    main()
