"""
Background network-scan jobs.

HTTP handlers run in worker threads and a scan can take many seconds, so scans run on
their own thread with its own asyncio event loop. The loop thread starts with the first
job (and again after `shutdown()`), so importing this module costs nothing.
"""
import asyncio
import threading
import time
import uuid

from modules import netscan
from utils.logger import logger

DEFAULT_MAX_JOBS_PER_USER = 2
DEFAULT_MAX_JOBS = 8
MAX_KEPT_JOBS = 20

_JOIN_TIMEOUT_SECONDS = 5


class TooManyJobs(Exception):
    """Raised when a per-user or server-wide running-scan limit is reached (the API answers 429)."""


class _Job:
    def __init__(self, owner_id, plan, targets, ports, concurrency, timeout_ms, banner):
        self.id = uuid.uuid4().hex
        self.owner_id = owner_id
        self.plan = plan
        self.targets = targets
        self.ports = ports
        self.concurrency = concurrency
        self.timeout_ms = timeout_ms
        self.banner = banner
        self.state = "running"
        self.done = 0
        self.counts = {"open": 0, "closed": 0, "filtered": 0, "error": 0}
        self.results = []
        self.started_at = time.time()
        self.finished_at = None
        self.error = None
        self.future = None  # concurrent.futures.Future of the scan coroutine


class JobManager:
    def __init__(self):
        # Guards the registry and every job's fields: handlers read them from other
        # threads while the loop thread updates them.
        self._lock = threading.Lock()
        self._jobs = {}  # id -> _Job, in creation order
        self._connect = None
        self._resolver = None
        self._loop = None
        self._thread = None
        self._global_limit = None

    # ---- test seams -------------------------------------------------------

    def set_connect(self, fn):
        """Replace the connect function used by probes (None restores the default)."""
        self._connect = fn

    def set_resolver(self, fn):
        """Replace the hostname resolver used when planning (None restores the default)."""
        self._resolver = fn

    @property
    def resolver(self):
        return self._resolver

    # ---- loop thread ------------------------------------------------------

    def _ensure_loop(self):
        """Start the loop thread if it is not running. Call with the lock held."""
        if self._thread is not None and self._thread.is_alive():
            return
        ready = threading.Event()
        loop = asyncio.new_event_loop()
        self._loop = loop
        self._thread = threading.Thread(
            target=self._run_loop, args=(loop, ready), name="netscan-loop", daemon=True
        )
        self._thread.start()
        ready.wait()

    def _run_loop(self, loop, ready):
        asyncio.set_event_loop(loop)
        # Created here so it belongs to this loop; shared by every job's probes.
        self._global_limit = asyncio.Semaphore(netscan.GLOBAL_CONNECTION_LIMIT)
        loop.call_soon(ready.set)
        try:
            loop.run_forever()
        finally:
            # Let cancelled scans finish unwinding before the loop is closed.
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

    # ---- jobs -------------------------------------------------------------

    def start(self, owner_id, plan, targets, ports, concurrency, timeout_ms, banner, *,
              max_per_user=DEFAULT_MAX_JOBS_PER_USER, max_total=DEFAULT_MAX_JOBS):
        """Register a job and start scanning. Raises TooManyJobs at either running limit."""
        with self._lock:
            running = [j for j in self._jobs.values() if j.state == "running"]
            mine = sum(1 for j in running if j.owner_id == owner_id)
            if mine >= max_per_user:
                raise TooManyJobs(f"You already have {mine} scans running. "
                                  "Cancel one or wait for it to finish.")
            if len(running) >= max_total:
                raise TooManyJobs(f"The server is already running {len(running)} scans, "
                                  "its limit. Try again when one finishes.")
            job = _Job(owner_id, plan, targets, ports, concurrency, timeout_ms, banner)
            self._jobs[job.id] = job
            self._drop_old_jobs()
            self._ensure_loop()
            # The connect function in force now is the one this job uses throughout.
            job.future = asyncio.run_coroutine_threadsafe(
                self._run(job, self._connect), self._loop
            )
            return self._describe(job, with_results=False)

    def _drop_old_jobs(self):
        """Keep the newest MAX_KEPT_JOBS jobs, dropping the oldest finished ones first."""
        for job_id in [i for i, j in self._jobs.items() if j.state != "running"]:
            if len(self._jobs) <= MAX_KEPT_JOBS:
                break
            del self._jobs[job_id]

    async def _run(self, job, connect):
        def on_result(result):
            with self._lock:
                job.done += 1
                job.counts[result["state"]] += 1
                job.results.append(result)

        try:
            await netscan.run_scan(
                job.plan,
                concurrency=job.concurrency,
                timeout_ms=job.timeout_ms,
                banner=job.banner,
                connect=connect,
                on_result=on_result,
                global_limit=self._global_limit,
            )
            self._finish(job, "completed")
        except asyncio.CancelledError:
            self._finish(job, "cancelled")
            raise
        except Exception:
            logger.exception("Network scan %s failed", job.id)
            with self._lock:
                job.error = "The scan failed unexpectedly; see the server log"
            self._finish(job, "failed")

    def _finish(self, job, state):
        with self._lock:
            if job.state == "running":  # a cancel may already have set the final state
                job.state = state
                job.finished_at = time.time()

    def get(self, owner_id, job_id, include_all=False):
        """The job as a dict, or None if unknown or owned by someone else."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.owner_id != owner_id:
                return None
            return self._describe(job, with_results=True, include_all=include_all)

    def list(self, owner_id):
        """The owner's jobs, newest first, without results."""
        with self._lock:
            mine = [j for j in self._jobs.values() if j.owner_id == owner_id]
            return [self._describe(j, with_results=False) for j in reversed(mine)]

    def cancel(self, owner_id, job_id):
        """Cancel a job; returns its data, or None if unknown or someone else's."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.owner_id != owner_id:
                return None
            if job.state == "running":
                # Marked now (so the slot is free at once); cancelling the future
                # stops the scan on the loop thread.
                job.state = "cancelled"
                job.finished_at = time.time()
                job.future.cancel()
            return self._describe(job, with_results=True)

    def _describe(self, job, with_results, include_all=False):
        """Plain dict for the API. Call with the lock held."""
        data = {
            "id": job.id,
            "state": job.state,
            "targets": job.targets,
            "ports": job.ports,
            "concurrency": job.concurrency,
            "timeout_ms": job.timeout_ms,
            "banner": job.banner,
            "progress": {"done": job.done, "total": job.plan.total},
            "host_count": len(job.plan.hosts),
            "counts": dict(job.counts),
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "error": job.error,
        }
        if with_results:
            data["results"] = [
                dict(r) for r in job.results if include_all or r["state"] == "open"
            ]
        return data

    # ---- lifecycle --------------------------------------------------------

    def shutdown(self):
        """Cancel running jobs and stop the loop thread. A later job starts a new one."""
        with self._lock:
            for job in self._jobs.values():
                if job.state == "running":
                    job.state = "cancelled"
                    job.finished_at = time.time()
                    job.future.cancel()
            loop, thread = self._loop, self._thread
            self._loop = self._thread = None
        if loop is not None:
            loop.call_soon_threadsafe(loop.stop)
        if thread is not None:
            thread.join(timeout=_JOIN_TIMEOUT_SECONDS)

    def reset(self):
        """Stop everything, forget all jobs and restore the default connect/resolver."""
        self.shutdown()
        with self._lock:
            self._jobs.clear()
        self._connect = None
        self._resolver = None


job_manager = JobManager()
