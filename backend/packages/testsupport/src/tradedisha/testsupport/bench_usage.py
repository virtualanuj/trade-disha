"""What a running process has used (spec §13.6): CPU, memory and disk, for the benchmark.

On macOS from `proc_pid_rusage`, which reads the kernel's own counters without pausing the
process (`vmmap` pauses it, which a live feed would feel). In a container from its cgroup's
files, read through `docker exec`.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

RUSAGE_INFO_V4 = 4
# struct rusage_info_v4 (<sys/resource.h>) after its 16-byte uuid: every field a uint64
_FIELDS = (
    *("user_time", "system_time", "pkg_idle_wkups", "interrupt_wkups", "pageins"),
    *("wired_size", "resident_size", "phys_footprint", "start_abstime", "exit_abstime"),
    *("child_user_time", "child_system_time", "child_pkg_idle_wkups"),
    *("child_interrupt_wkups", "child_pageins", "child_elapsed_abstime"),
    *("bytes_read", "bytes_written", "qos_default", "qos_maintenance", "qos_background"),
    *("qos_utility", "qos_legacy", "qos_user_initiated", "qos_user_interactive"),
    *("billed_system_time", "serviced_system_time", "logical_writes"),
    *("max_phys_footprint", "instructions", "cycles", "billed_energy", "serviced_energy"),
    *("interval_max_phys_footprint", "runnable_time"),
)


class _RusageV4(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16), *((f, ctypes.c_uint64) for f in _FIELDS)]


class _Timebase(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


@dataclass(frozen=True)
class Usage:
    """Totals since the process started, but for `memory`, which is now. `instructions`
    is None where the platform has no count."""

    cpu_s: float
    memory: int
    memory_peak: int
    disk_written: int
    instructions: int | None = None


def process_usage(pid: int) -> Usage:
    """A process of this user's on macOS. Memory is its footprint, what Activity Monitor
    shows: shared library pages are not counted."""
    if sys.platform != "darwin":
        raise RuntimeError("process counters are read on macOS only; use the docker command")
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    info = _RusageV4()
    if lib.proc_pid_rusage(ctypes.c_int(pid), RUSAGE_INFO_V4, ctypes.byref(info)) != 0:
        raise ProcessLookupError(f"no counters for process {pid}: ended, or another user's")
    base = _Timebase()
    lib.mach_timebase_info(ctypes.byref(base))
    ticks = info.user_time + info.system_time  # Mach time units, not nanoseconds
    return Usage(
        cpu_s=ticks * base.numer / base.denom / 1e9,
        memory=info.phys_footprint,
        memory_peak=info.max_phys_footprint,
        disk_written=info.bytes_written,
        instructions=info.instructions,
    )


def _pairs(text: str) -> dict[str, int]:
    return {k: int(v) for k, _, v in (line.partition(" ") for line in text.splitlines()) if v}


def parse_cgroup(cpu_stat: str, memory_stat: str, memory_peak: str, io_stat: str) -> Usage:
    """A cgroup v2's files. `memory` leaves out the page cache, which the kernel gives back;
    `memory_peak` holds it, so it can read high under a generous cap."""
    stat = _pairs(memory_stat)
    written = sum(
        int(part.removeprefix("wbytes=")) for part in io_stat.split() if part.startswith("wbytes=")
    )
    return Usage(
        cpu_s=_pairs(cpu_stat)["usage_usec"] / 1e6,
        memory=stat["anon"] + stat.get("kernel", 0),
        memory_peak=int(memory_peak),
        disk_written=written,
    )


def container_usage(container: str, run: Callable[[list[str]], str]) -> Usage:
    """A running container's cgroup; `run` runs a command and returns its output."""

    def read(name: str) -> str:
        return run(["docker", "exec", container, "cat", f"/sys/fs/cgroup/{name}"])

    return parse_cgroup(read("cpu.stat"), read("memory.stat"), read("memory.peak"), read("io.stat"))


def listening_pid(port: int) -> int:
    """The process listening on a local port."""
    done = subprocess.run(
        ["lsof", "-nP", f"-tiTCP:{port}", "-sTCP:LISTEN"],
        check=False,
        capture_output=True,
        text=True,
    )
    pids = done.stdout.split()
    if not pids:
        raise ProcessLookupError(f"nothing listens on port {port}: is the app running?")
    return int(pids[0])


def network_in(pid: int) -> int | None:
    """Bytes the process has received over its open connections, from `nettop`; None when it
    does not say."""
    done = subprocess.run(
        ["nettop", "-P", "-L", "1", "-p", str(pid), "-J", "bytes_in", "-x"],
        check=False,
        capture_output=True,
        text=True,
    )
    for line in done.stdout.splitlines():
        cells = line.split(",")
        if len(cells) > 1 and cells[1].isdigit():
            return int(cells[1])
    return None
