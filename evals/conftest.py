from __future__ import annotations

import threading
import time

import httpx
import pytest
import uvicorn

from apps.legacy_core.app import app

CORE_URL = "http://127.0.0.1:8765"


@pytest.fixture(scope="session")
def core_server():
    try:
        if httpx.get(f"{CORE_URL}/health", timeout=0.3).status_code == 200:
            yield CORE_URL
            return
    except Exception:
        pass
    config = uvicorn.Config(app, host="127.0.0.1", port=8765, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(80):
        try:
            if httpx.get(f"{CORE_URL}/health", timeout=0.2).status_code == 200:
                break
        except Exception:
            time.sleep(0.05)
    else:
        raise RuntimeError("legacy core failed to start")
    yield CORE_URL
    server.should_exit = True
