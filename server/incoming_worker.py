"""Entry point for a single bounded STEP check, with a private directory and no app credentials."""

import json
import os
import sys
from pathlib import Path


def limit_memory():
    budget = 1024 * 1024 * 1024
    if os.name != "nt":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (budget, budget))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_CPU, (20, 21))
        resource.setrlimit(resource.RLIMIT_FSIZE, (8 * 1024 * 1024,) * 2)
        return
    import ctypes as c
    from ctypes import wintypes as w

    class BasicLimits(c.Structure):
        _fields_ = [
            ("user_time", c.c_int64),
            ("job_time", c.c_int64),
            ("flags", w.DWORD),
            ("working_min", c.c_size_t),
            ("working_max", c.c_size_t),
            ("active", w.DWORD),
            ("affinity", c.c_size_t),
            ("priority", w.DWORD),
            ("scheduling", w.DWORD),
        ]

    class Limits(c.Structure):
        _fields_ = [
            ("basic", BasicLimits),
            ("io", c.c_uint64 * 6),
            ("process_memory", c.c_size_t),
            ("job_memory", c.c_size_t),
            ("peak_process", c.c_size_t),
            ("peak_job", c.c_size_t),
        ]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    # Keep the unnamed job handle open until this worker exits.
    handle = kernel.CreateJobObjectW(None, None)
    limits = Limits()
    limits.basic.flags = 0x100 | 0x8
    limits.basic.active = 1
    limits.process_memory = budget
    if not (
        handle
        and kernel.SetInformationJobObject(handle, 9, c.byref(limits), c.sizeof(limits))
        and kernel.AssignProcessToJobObject(handle, kernel.GetCurrentProcess())
    ):
        raise OSError("worker job limits unavailable")


def main():
    limit_memory()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from server.incoming_check import Rejected, evaluate

    try:
        data = evaluate(json.loads(Path("job.json").read_bytes()))
    except Rejected as exc:
        data = {"error": str(exc)}
    except (ValueError, RuntimeError, OSError, ArithmeticError):
        data = {"error": "无法完整解析或核对实体，请确认 STEP 和几何质量"}
    Path("result.json").write_bytes(
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    )


if __name__ == "__main__":
    main()
