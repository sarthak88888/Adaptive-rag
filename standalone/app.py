"""The whole project as one Streamlit app, for hosts that run a single process.

Starts the FastAPI backend in a background thread, then shows the normal chat UI, which
talks to it over localhost. Locally: streamlit run standalone/app.py
"""
import os
import runpy
import secrets
import sys
import threading
import time
from pathlib import Path

import requests
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.getenv("BACKEND_PORT", "8765"))
URL = f"http://127.0.0.1:{PORT}"


@st.cache_resource(show_spinner="Starting up...")
def start_backend() -> None:
    """Runs once per server process, however many people open the page."""
    try:
        for name, value in st.secrets.items():
            if isinstance(value, (str, int, float)):
                os.environ[name] = str(value)
    except FileNotFoundError:
        pass  # no secrets file: settings come from .env
    # The backend is only reachable from inside this process's machine.
    os.environ["API_KEY"] = secrets.token_hex(24)
    os.environ.setdefault("RERANK_ENABLED", "false")  # needs about 650 MB

    sys.path.insert(0, str(ROOT))
    import uvicorn

    from src.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, access_log=False))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(120):
        try:
            if requests.get(f"{URL}/health", timeout=2).ok:
                return
        except requests.exceptions.RequestException:
            time.sleep(0.5)
    raise RuntimeError("The backend did not start. See the logs.")


start_backend()
runpy.run_path(
    str(ROOT / "streamlit_app" / "app.py"),
    init_globals={"BACKEND": {"API_URL": URL, "API_KEY": os.environ["API_KEY"]}},
)
