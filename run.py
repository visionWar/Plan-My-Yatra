"""Start the API and the web app together:  python run.py   (Ctrl+C stops both).

A hosting service sets PORT: the web app then listens there for visitors, while the API stays
reachable only from the same machine. If either part stops, so does this, so the host restarts both.
"""

import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def commands(env: dict) -> tuple[str, list[str], list[str]]:
    """(address of the API, command for the API, command for the web app)"""
    api_port = env.get("YATRA_API_PORT", "8000")
    public = env.get("PORT")
    api = [sys.executable, "-m", "uvicorn", "app.api:app", "--host", "127.0.0.1", "--port", api_port]
    ui = [sys.executable, "-m", "streamlit", "run", "streamlit_app.py", "--server.port", public or "8501"]
    if public:
        ui += ["--server.address", "0.0.0.0", "--server.headless", "true"]
    return f"http://127.0.0.1:{api_port}", api, ui


def main() -> None:
    address, api_command, ui_command = commands(dict(os.environ))
    os.environ["YATRA_API_URL"] = address
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # how a host asks us to stop
    api = subprocess.Popen(api_command, cwd=ROOT)
    ui = None
    try:
        for _ in range(180):
            if api.poll() is not None:
                sys.exit("The API did not start. Is its port already in use?")
            try:
                urllib.request.urlopen(f"{address}/health", timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        ui = subprocess.Popen(ui_command, cwd=ROOT)
        if not os.getenv("PORT"):
            print("\n  Plan My Yatra is running at http://localhost:8501\n")
        while ui.poll() is None and api.poll() is None:
            time.sleep(1)
        sys.exit("A part of the app stopped.")
    except KeyboardInterrupt:
        pass
    finally:
        for process in (ui, api):
            if process and process.poll() is None:
                process.terminate()


if __name__ == "__main__":
    main()
