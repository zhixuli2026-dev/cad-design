"""Offline intent and UI math tests do not require a SolidCraft installation."""

import time
from threading import Thread

import httpx
import pytest
import uvicorn

from dev import find_cli, isolated, unused_port
from server.api import create_app


@pytest.fixture(scope="module", autouse=True)
def native_dependency(request):
    if request.module.__name__.split(".")[-1] in {
        "test_service",
        "test_engine",
        "test_incoming",
        "test_reviews",
    }:
        find_cli()


HEADERS = {"X-Cad-Intent": "local-workbench"}


@pytest.fixture(scope="module")
def isolated_settings(tmp_path_factory):
    with isolated(tmp_path_factory.mktemp("database"), temporary=True) as settings:
        yield settings


@pytest.fixture(scope="module")
def web(isolated_settings):
    app = create_app(isolated_settings)
    port = unused_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started or not thread.is_alive():
                break
            time.sleep(0.25)
        assert server.started
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", headers=HEADERS, timeout=90, trust_env=False
        ) as client:
            yield client
    finally:
        server.should_exit = True
        thread.join(timeout=20)
