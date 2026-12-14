"""Isolated workstation services. Never attaches to an existing database or MinIO directory."""

from __future__ import annotations

import argparse
import http.client
import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from psycopg import sql

from server.storage import ObjectStore, Settings

ROOT = Path(__file__).resolve().parent
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find_cli():
    for item in [
        os.getenv("CAD_SOLIDCRAFT_CLI"),
        ROOT / ".runtime/bin/solidcraft-cli.exe",
        ROOT / ".runtime/bin/solidcraft-cli",
        shutil.which("solidcraft-cli"),
    ]:
        if item and Path(item).is_file():
            os.environ["CAD_SOLIDCRAFT_CLI"] = str(Path(item).resolve())
            return
    raise RuntimeError("Set CAD_SOLIDCRAFT_CLI to SolidCraft CLI 0.62.0.")


def docker(*args, extra=None):
    proc = subprocess.run(
        ["docker", *args],
        stdout=subprocess.PIPE,
        check=True,
        env={**os.environ, **(extra or {})},
        creationflags=NO_WINDOW,
        timeout=60,
    )
    return proc.stdout.decode().strip()


def database_port(cid):
    return loopback_port(cid, 5432)


def loopback_port(cid, container_port):
    """Wait only for an absent binding, never accept extra or non-loopback addresses."""
    key = json.dumps(f"{container_port}/tcp")
    for attempt in range(12):
        raw = docker(
            "inspect",
            cid,
            "--format",
            "{{json (index .NetworkSettings.Ports " + key + ")}}",
        )
        try:
            endpoints = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Invalid private container port metadata") from exc
        if endpoints is None or endpoints == []:
            if attempt < 11:
                time.sleep(0.25)
            continue
        if not isinstance(endpoints, list) or len(endpoints) != 1:
            raise RuntimeError("Private container must use one loopback endpoint")
        pair = endpoints[0]
        if not isinstance(pair, dict) or pair.get("HostIp") != "127.0.0.1":
            raise RuntimeError("Private container binding is not loopback")
        value = pair.get("HostPort")
        if (
            not isinstance(value, str)
            or not value.isascii()
            or not value.isdecimal()
            or len(value) > 5
            or not 1 <= int(value) <= 65535
        ):
            raise RuntimeError("Invalid private container port number")
        return int(value)
    raise RuntimeError("Private container port has not been published")


def unused_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def local_config(base, temporary):
    path = base / "local.json"
    if path.is_file():
        return json.loads(path.read_bytes())
    config = {
        "id": secrets.token_hex(8),
        "db": secrets.token_hex(24),
        "app": secrets.token_hex(24),
        "user": "cad" + secrets.token_hex(7),
        "secret": secrets.token_hex(24),
    }
    if not temporary:
        # A new volume per independent checkout. Refuse to claim an existing one.
        name = "cad-design-" + config["id"]
        if name in docker("volume", "ls", "--format", "{{.Name}}").splitlines():
            raise RuntimeError("Choose a fresh project folder.")
        docker("volume", "create", "--label", "cad-design=" + config["id"], name)
    with path.open("x", encoding="utf-8") as out:
        json.dump(config, out)
    if os.name != "nt":
        path.chmod(0o600)
    return config


def existing_database(name, owner):
    """Recover a private PG service that outlived an interrupted launcher."""
    matches = docker(
        "ps", "--filter", "label=cad-design=" + owner, "--format", "{{.ID}}"
    ).splitlines()
    if not matches:
        return None
    if len(matches) != 1:
        raise RuntimeError("Ambiguous private database identity")
    cid = matches[0]
    identity = docker(
        "inspect",
        cid,
        "--format",
        "{{.Name}} {{.Config.Image}} {{range .Mounts}}{{.Name}}={{.Destination}}{{end}}",
    )
    if identity != f"/{name} postgres:16-alpine {name}=/var/lib/postgresql/data":
        raise RuntimeError("Refusing to connect to an unrecognized database container")
    return cid


@contextmanager
def isolated(base: Path, *, temporary: bool):
    """Private local or temporary dependencies. Original services remain untouched."""
    base = base.resolve()
    if temporary and base.exists() and any(base.iterdir()):
        raise ValueError("Temporary storage must be empty")
    base.mkdir(exist_ok=True, parents=True, mode=0o700)
    minio = (
        os.environ.get("CAD_MINIO_BIN")
        or shutil.which("minio")
        or (r"C:\minio\minio.exe" if os.name == "nt" else None)
    )
    if not minio or not Path(minio).is_file():
        raise RuntimeError("Set CAD_MINIO_BIN to a local MinIO executable.")
    profile = local_config(base, temporary)
    name = "cad-design-" + profile["id"]
    volume = ["--tmpfs", "/var/lib/postgresql/data:rw,size=256m"]
    if not temporary:
        owner = docker("volume", "inspect", name, "--format", '{{index .Labels "cad-design"}}')
        if owner != profile["id"]:
            raise RuntimeError("Unrecognized storage volume")
        volume = ["--mount", f"type=volume,src={name},dst=/var/lib/postgresql/data"]
    active = None if temporary else existing_database(name, profile["id"])
    cid = None
    minio_proc = None
    try:
        cid = active or docker(
            "run",
            "--rm",
            "--pull",
            "never",
            "--name",
            name,
            "-d",
            "--label",
            "cad-design=" + profile["id"],
            "-p",
            "127.0.0.1::5432",
            "-e",
            "POSTGRES_USER=cadbootstrap",
            "-e",
            "POSTGRES_DB=caddev",
            "-e",
            "POSTGRES_PASSWORD",
            *volume,
            "postgres:16-alpine",
            extra={"POSTGRES_PASSWORD": profile["db"]},
        )
        port = database_port(cid)
        s3port = unused_port()
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "PROGRAMDATA", "LANG"}
        }
        env.update(
            {
                k: str(base)
                for k in ["TEMP", "TMP", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA"]
            }
        )
        env.update(
            MINIO_ROOT_USER=profile["user"],
            MINIO_ROOT_PASSWORD=profile["secret"],
            MINIO_BROWSER="off",
            MINIO_UPDATE="off",
        )
        minio_proc = subprocess.Popen(
            [
                str(Path(minio).resolve()),
                "server",
                "--address",
                f"127.0.0.1:{s3port}",
                str(base / "objects"),
            ],
            cwd=base,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
        for _ in range(75):
            try:
                admin = psycopg.connect(
                    host="127.0.0.1",
                    port=port,
                    user="cadbootstrap",
                    dbname="caddev",
                    password=profile["db"],
                    connect_timeout=2,
                )
                break
            except psycopg.OperationalError:
                time.sleep(0.3)
        else:
            raise RuntimeError("Isolated PostgreSQL not ready")
        with admin:
            if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname='caduser'").fetchone():
                admin.execute(
                    sql.SQL("CREATE ROLE caduser LOGIN PASSWORD {}").format(
                        sql.Literal(profile["app"])
                    )
                )
                admin.execute("GRANT CREATE,USAGE ON SCHEMA public TO caduser")
        settings = Settings(
            dsn=f"postgresql://caduser:{profile['app']}@127.0.0.1:{port}/caddev",
            url=f"http://127.0.0.1:{s3port}",
            bucket=name,
            key=profile["user"],
            secret=profile["secret"],
        )
        store = ObjectStore(settings)
        for _ in range(25):
            if minio_proc.poll() is not None:
                raise RuntimeError("Isolated MinIO exited")
            try:
                buckets = store.client.list_buckets()["Buckets"]
                break
            except (BotoCoreError, ClientError):
                time.sleep(0.3)
        else:
            raise RuntimeError("Isolated MinIO not ready")
        if not any(b["Name"] == name for b in buckets):
            store.client.create_bucket(Bucket=name)
            store.client.put_bucket_versioning(
                Bucket=name, VersioningConfiguration={"Status": "Enabled"}
            )
        store.check_versioning()
        yield settings
    finally:
        try:
            if minio_proc is not None and minio_proc.poll() is None:
                minio_proc.terminate()
                minio_proc.wait(10)
        finally:
            if cid and not active:
                docker("stop", "-t", "5", cid)


@contextmanager
def exclusive_checkout(base):
    # The OS releases this lock if the launcher exits unexpectedly. Never run
    # two MinIO processes against one object directory.
    base.mkdir(exist_ok=True, parents=True, mode=0o700)
    with (base / "launcher.lock").open("a+b") as fp:
        fp.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as err:
            raise RuntimeError("This checkout is already in use.") from err
        yield


def ready(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request("GET", "/api/health")
        reply = connection.getresponse()
        return reply.status == 200 and json.loads(reply.read(512)).get("service") == "cad-design"
    except (OSError, ValueError, http.client.HTTPException, AttributeError):
        return False
    finally:
        connection.close()


def supervise(server, marker, run_id, port, open_tab):
    """Only honor local stop requests for this run, never a stale request."""
    while not server.should_exit:
        if marker.is_file() and marker.read_text(encoding="ascii").strip() == run_id:
            server.should_exit = True
            break
        if open_tab and server.started:
            open_tab = False
            webbrowser.open(f"http://127.0.0.1:{port}/")
        time.sleep(0.5)


def main():
    import uvicorn

    from server.api import create_app

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=7310)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--open", action="store_true", help="Open the local workstation in a browser"
    )
    action.add_argument(
        "--stop", action="store_true", help="Gracefully stop this checkout's dev service"
    )
    args = parser.parse_args()
    base = ROOT / ".data"
    current = base / f"service-{args.port}.run"
    marker = base / f"service-{args.port}.stop"
    if args.stop:
        if not current.is_file() or not ready(args.port):
            print("This checkout has no active development server.")
            return
        marker.write_bytes(current.read_bytes())
        for _ in range(100):
            if not current.exists():
                print("Stopped the local CAD Design services.")
                return
            time.sleep(0.25)
        raise RuntimeError("Shutdown is still pending. Check the development server log.")
    if ready(args.port):
        if current.is_file() and args.open:
            webbrowser.open(f"http://127.0.0.1:{args.port}/")
            return
        parser.error("CAD Design is already running on this port.")
    if not (ROOT / "web/dist/index.html").is_file():
        parser.error("Build the browser bundle with npm --prefix web run build first.")
    find_cli()
    run_id = secrets.token_hex(16)
    try:
        with exclusive_checkout(base), isolated(base, temporary=False) as settings:
            current.write_text(run_id, encoding="ascii")
            config = uvicorn.Config(
                create_app(settings), host="127.0.0.1", port=args.port, access_log=False
            )
            server = uvicorn.Server(config)
            watcher = threading.Thread(
                target=supervise, args=(server, marker, run_id, args.port, args.open), daemon=True
            )
            watcher.start()
            server.run()
    finally:
        if current.is_file() and current.read_text(encoding="ascii") == run_id:
            current.unlink()
            marker.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
