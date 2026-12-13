"""Offline intent and UI math tests do not require a SolidCraft installation."""

import json
import time
from hashlib import sha256
from pathlib import Path
from threading import Thread
from uuid import uuid4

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
        "test_revisions",
        "test_adjust",
        "test_neighbors",
        "test_deviation",
        "test_travel",
        "test_sight",
        "test_inspection",
        "test_carrier",
        "test_carrier_model",
        "test_chain",
        "test_chain_geometry",
        "test_joint",
        "test_joint_model",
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


DATA = Path(__file__).resolve().parents[1] / "docs/evidence/data"
ROOT = "/api/projects/support"
QUICK = ROOT + "/incoming"


def register(web, filename, issue, *, base=1, x=25, y=0, z=60):
    sub = {"bridge": "v011", "tab": "v015", "gauge": "v015"}.get(filename, "v013")
    raw = (DATA / sub / (filename + ".step")).read_bytes()
    placement = {
        "x": x,
        "y": y,
        "z": z,
        "rx": 0,
        "ry": 0,
        "rz": 90,
        "sha256": sha256(raw).hexdigest(),
        "base": base,
    }
    headers = {
        "X-Cad-Placement": json.dumps(placement),
        "Content-Type": "application/octet-stream",
        "X-Cad-Intent": "local-workbench",
    }
    response = web.post(QUICK, content=raw, headers=headers).raise_for_status()
    headers["X-Cad-Review"] = json.dumps(
        {
            "operation": str(uuid4()),
            "proof": response.headers["X-Cad-Report"],
            "title": issue,
            "issue": issue.split()[0],
            "source": "量测组",
        }
    )
    return (
        web.post(QUICK + "/reviews", content=raw, headers=headers).raise_for_status().json()["item"]
    )


@pytest.fixture
def saved_pair():
    return register
