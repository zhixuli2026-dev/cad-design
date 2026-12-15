"""Serve an isolated, disposable example station on loopback. Stop to discard the entire example."""

import argparse
import os
import time
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from threading import Thread

import uvicorn
from fastapi.testclient import TestClient

from dev import exclusive_checkout, find_cli, isolated, ready, supervise
from server.api import create_app

from . import takeover_cases as c


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=7316)
    parser.add_argument(
        "--stop", action="store_true", help="Stop this example and discard its temporary records"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--receive",
        action="store_true",
        help="Receive the issued second edition in a fresh temporary store",
    )
    mode.add_argument(
        "--insert", action="store_true", help="Start at the saved large-shaft change notice"
    )
    options = parser.parse_args()
    port = options.port
    if not 1024 <= port <= 65535:
        parser.error("Choose an unprivileged local port")
    root = Path(__file__).resolve().parents[1]
    base = root / ".runtime" / f"takeover-demo-{port}"
    active = base / "demo.run"
    end = base / "demo.stop"
    if options.stop:
        if not active.is_file() or not ready(port):
            parser.error("No active example for this checkout and port")
        run = active.read_bytes()
        end.write_bytes(run)
        for _ in range(160):
            if not active.exists() or active.read_bytes() != run:
                print("Example closed.")
                return
            time.sleep(0.25)
        raise RuntimeError("Demo shutdown still pending")
    if not (root / "web/dist/index.html").is_file():
        parser.error("Build the local web bundle first")
    if ready(port):
        parser.error("Port already in use")
    os.environ["CAD_ENABLE_DEEPSEEK"] = "0"
    find_cli()
    run_id = token_hex(16)
    with exclusive_checkout(base):
        try:
            with (
                TemporaryDirectory(prefix="takeover-", dir=base) as tmp,
                isolated(Path(tmp), temporary=True) as settings,
            ):
                with TestClient(create_app(settings), headers=c.HEADERS) as local:
                    if options.receive:
                        from . import receive_cases as intake

                        received, _ = intake.adopt(local, intake.INPUT.read_bytes(), intake.PIN)
                        notice = received["summary"]["notice"]
                        address = f"insert={notice['id']}&stamp={notice['seal']}&received={received['workspace']}"
                    elif options.insert:
                        from . import insert_cases as study

                        context = study.new_station(local)
                        assert not study.opening(local, context["notice"])["history"]
                        notice = context["notice"]["ref"]
                        address = f"insert={notice['id']}&stamp={notice['seal']}"
                    else:
                        first = c.upstream(local)["first"]
                        for question in (c.ROOT, c.LINE):
                            reply = c.ask(local, c.query(first, question))
                            c.save(local, c.command(reply))
                        assert len(c.opening(local, first)["notes"]) == 2
                        address = "takeover=" + first["ref"]["id"]
                active.write_text(run_id, encoding="ascii")
                server = uvicorn.Server(
                    uvicorn.Config(
                        create_app(settings), host="127.0.0.1", port=port, access_log=False
                    )
                )
                Thread(
                    target=supervise, args=(server, end, run_id, port, False), daemon=True
                ).start()
                print("Disposable example. Export any results before stopping.", flush=True)
                print(
                    f"http://127.0.0.1:{port}/?practice=1&records=&{address}",
                    flush=True,
                )
                server.run()
        finally:
            if active.is_file() and active.read_text(encoding="ascii") == run_id:
                active.unlink()
                end.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
