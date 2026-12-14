"""One bounded background computation per database. No DB transaction during CAD or S3 work."""

import base64
import logging
import multiprocessing
import shutil
import tempfile
import threading
from time import monotonic

import psycopg

from . import retainer, shaft
from . import retainer_exports as jobs
from . import retainer_records as records
from .engine import digest, encoded
from .projects import Conflict

TIMEOUT = 360
MIN_FREE = 256 * 1024**2
LOGGER = logging.getLogger(__name__)


class Stopped(Exception):
    pass


def compute(pipe, evidence, command, raw):
    """Own this computation's OCCT state and locks. No project clients cross the pipe."""

    def progress(phase):
        pipe.send((phase, None))
        if not pipe.recv():
            raise Stopped

    try:
        with shaft.record_session():
            save = records.Save.model_validate(command)
            records.recheck(evidence, save, raw, fresh=True)
            proof = retainer.generate(save.job, progress=progress)
            payload = base64.b64decode(proof["archive"], validate=True)
            if len(payload) > jobs.LIMIT or digest(payload) != proof["sha256"]:
                raise ValueError
            pipe.send(("result", payload))
    except (Stopped, EOFError, BrokenPipeError):
        return
    except Exception:  # noqa: BLE001 - isolate all native exceptions at the child boundary
        # Do not put paths, CLI output, CAD content or database details into user status.
        pipe.send(("error", None))
    finally:
        pipe.close()


def isolated(value, raw, advance, stopping):
    ctx = multiprocessing.get_context("spawn")
    reader, writer = ctx.Pipe()
    evidence = {k: value[k] for k in ("report", "location")}
    process = ctx.Process(target=compute, args=(writer, evidence, value["save"], raw), daemon=True)
    deadline = monotonic() + TIMEOUT
    expected = iter(("fence", "parts", "checking", "result"))
    try:
        process.start()
        writer.close()
        while monotonic() < deadline:
            if stopping.is_set():
                raise Stopped
            if reader.poll(0.3):
                key, data = reader.recv()
                if key != next(expected):
                    raise ValueError("固定研究复算或出件失败")
                if key == "result":
                    return data
                try:
                    advance(key)
                except Stopped:
                    reader.send(False)
                    raise
                reader.send(True)
            elif not process.is_alive():
                raise ValueError("计算进程已退出")
        raise TimeoutError
    finally:
        writer.close()
        reader.close()
        if process.pid:
            process.join(timeout=2)
            if process.is_alive():
                process.terminate()
                process.join(timeout=3)
            if not process.is_alive():
                process.close()


def claim(db):
    # The advisory lock belongs to this session. Finding a running row while
    # holding it means the previous session ended without publishing a result.
    while True:
        job = db.execute(
            "SELECT * FROM cad_retainer_exports WHERE "
            + jobs.ACTIVE
            + " ORDER BY created_at,id LIMIT 1"
        ).fetchone()
        if not job:
            return None
        if job["runs"] >= 3:
            fail(db, job, "interrupted")
            continue
        current = db.execute(
            "UPDATE cad_retainer_exports SET phase='original',runs=runs+1,updated_at=clock_timestamp() "
            "WHERE id=%s AND " + jobs.ACTIVE + " RETURNING *",
            (job["id"],),
        ).fetchone()
        if current:
            return current


def fail(db, job, reason):
    db.execute(
        "UPDATE cad_retainer_exports SET phase='failed',failure=%s,updated_at=clock_timestamp() "
        "WHERE id=%s AND runs=%s AND " + jobs.ACTIVE,
        (reason, job["id"], job["runs"]),
    )


def execute(projects, db, job, stopping):
    reason = "source"

    def advance(phase):
        if stopping.is_set():
            raise Stopped
        if not db.execute(
            "UPDATE cad_retainer_exports SET phase=%s,updated_at=clock_timestamp() "
            "WHERE id=%s AND runs=%s AND " + jobs.ACTIVE,
            (phase, job["id"], job["runs"]),
        ).rowcount:
            raise Stopped

    try:
        if shutil.disk_usage(tempfile.gettempdir()).free < MIN_FREE:
            fail(db, job, "space")
            return
        ref = records.Ref(id=job["record_id"], seal=job["seal"])
        row, value, _, raw = records.material(projects, ref)
        jobs.bound(row, value, job)
        if value["report"]["issues"]:
            raise Conflict("固定条件不满足")
        reason = "compute"
        payload = isolated(value, raw, advance, stopping)
        jobs.verified_zip(payload, value)
        advance("storing")
        reason = "storage"
        # Check this record again after computation, never follow the series head.
        again, _, _, _ = records.material(projects, ref)
        if again["seal"] != row["seal"]:
            raise Conflict("工位保存依据已改变")
        entry = projects.store.save_export(row["id"], job["id"], payload)
        proof = encoded({**jobs.binding(job), "file": entry})
        db.execute(
            "UPDATE cad_retainer_exports SET phase='ready',updated_at=clock_timestamp(),receipt=%s,checksum=%s "
            "WHERE id=%s AND runs=%s AND phase='storing'",
            (proof, digest(proof), job["id"], job["runs"]),
        )
    except Stopped:
        # Cancellation won the state transition, or shutdown relinquished the lease.
        return
    except psycopg.Error:
        raise
    except TimeoutError:
        fail(db, job, "timeout")
    except Exception as exc:  # noqa: BLE001 - a bad job must not prevent the next one
        LOGGER.warning("M12 export stage %s failed (%s)", reason, type(exc).__name__)
        fail(db, job, reason)


class Runner:
    def __init__(self, projects):
        self.projects = projects
        self.stopping = threading.Event()
        self.wake = threading.Event()
        self.thread = threading.Thread(target=self.watch, daemon=True, name="m12-exports")

    def start(self):
        self.wake.set()
        self.thread.start()

    def stop(self):
        self.stopping.set()
        self.wake.set()
        self.thread.join(timeout=4)

    def drain(self):
        with self.projects.connect() as db:
            db.autocommit = True
            if not db.execute(
                "SELECT 1 FROM cad_retainer_exports WHERE " + jobs.ACTIVE + " LIMIT 1"
            ).fetchone():
                return True
            if not db.execute("SELECT pg_try_advisory_lock(%s,2) AS ok", (jobs.SERIAL,)).fetchone()[
                "ok"
            ]:
                return False
            # The dedicated session releases the lock even after process failure.
            while not self.stopping.is_set():
                job = claim(db)
                if job is None:
                    break
                execute(self.projects, db, job, self.stopping)
            return True

    def watch(self):
        delay = 0
        while not self.stopping.is_set():
            self.wake.wait(delay)
            self.wake.clear()
            if self.stopping.is_set():
                break
            try:
                delay = 20 if self.drain() else 3
            except (psycopg.Error, OSError) as exc:
                LOGGER.warning("M12 export queue retry (%s)", type(exc).__name__)
                delay = 5
