"""Docker Desktop on Windows. Real production image, isolated PostgreSQL and S3."""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest

from dev import docker, isolated


@contextmanager
def service(settings, image):
    env = {
        "CAD_PG_DSN": settings.dsn.replace("127.0.0.1", "host.docker.internal"),
        "CAD_S3_URL": settings.url.replace("127.0.0.1", "host.docker.internal"),
        "CAD_S3_BUCKET": settings.bucket,
        "CAD_S3_KEY": settings.key,
        "CAD_S3_SECRET": settings.secret,
    }
    cid = docker(
        "run",
        "-d",
        "--pull",
        "never",
        "--rm",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs",
        "/tmp:rw,exec,nosuid,nodev,size=1g",
        "-p",
        "127.0.0.1::7310",
        *[arg for key in env for arg in ("-e", key)],
        image,
        extra=env,
    )
    try:
        port = int(docker("port", cid, "7310/tcp").split(":")[-1])
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            timeout=90,
            headers={"X-Cad-Intent": "local-workbench"},
        ) as api:
            for _ in range(125):
                try:
                    if api.get("/").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.4)
            else:
                pytest.fail("Linux app failed to become ready")
            yield api
    finally:
        if (
            cid
            in docker(
                "ps", "--no-trunc", "--filter", "id=" + cid, "--format", "{{.ID}}"
            ).splitlines()
        ):
            docker("stop", "-t", "5", cid)


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Set CAD_LINUX_TEST=1 after building the Linux amd64 image on Docker Desktop",
)
def test_linux_cold_reopen(tmp_path):
    image = "cad-design-workbench:v01"
    path = "/api/projects/bracket"
    editor = str(uuid4())

    def check(data, n):
        report = data["instances"]["single"]["report"]
        assert report["engine"] == "0.62.0" and report["ok"] and all(report["checks"].values())
        assert report["samples"] == [n] * 3 and report["mountZ"] == [0] * 3
        assert [h["center"] for h in report["holes"]] == [[25, -15], [25, -45]]
        assert all(h["through"] and h["depth"] == n for h in report["holes"])

    def propose(api, base, epoch, n):
        payload = {
            "client": editor,
            "epoch": epoch,
            "base": base["revision"],
            "instance": "single",
            "face": "mount",
            "definition": base["instances"]["single"]["id"],
            "instruction": f"改到 {n} mm，安装面和两通孔不动",
        }
        response = api.post(path + "/preview", json=payload)
        response.raise_for_status()
        data = response.json()
        check(data, n)
        return {
            "candidate": data["candidate"],
            "operation": str(uuid4()),
            "client": editor,
            "epoch": epoch,
            "base": base["revision"],
        }

    with isolated(tmp_path / "storage", temporary=True) as settings:
        with service(settings, image) as api:
            base = api.get(path).raise_for_status().json()
            check(base, 6)
            original = api.get(path + "/files/1/single/design.sc").raise_for_status().content
            accept = propose(api, base, 1, 8)
            assert (
                api.post(path + "/commit", json=accept).raise_for_status().json()["revision"] == 2
            )
        # A new container has neither process memory nor local files from the prior app.
        with service(settings, image) as api:
            assert api.post(path + "/commit", json=accept).raise_for_status().json()["replayed"]
            current = api.get(path).raise_for_status().json()
            assert current["revision"] == 2
            check(current, 8)
            propose(api, current, 2, 7)
            propose(api, current, 3, 9)
            reset = {
                "base": 2,
                "epoch": 4,
                "client": editor,
                "operation": str(uuid4()),
                "restore": 1,
            }
            assert api.post(path + "/commit", json=reset).raise_for_status().json()["revision"] == 3
            check(api.get(path).raise_for_status().json(), 6)
            restored = api.get(path + "/files/3/single/design.sc").raise_for_status().content
            assert original == restored
