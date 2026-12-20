import os
import time
import psutil
from utils.logger import logger

class ProcessService:
    def __init__(self):
        self._primed = False

    def reset_priming(self):
        """Forget the CPU priming pass so the next listing primes again."""
        self._primed = False

    def list_processes(self, limit=50):
        if not self._primed:
            # Prime CPU data (first pass)
            for p in psutil.process_iter(['pid']):
                try:
                    p.cpu_percent(interval=None)
                except:
                    continue
            time.sleep(0.5)
            self._primed = True

        processes = []
        for proc in psutil.process_iter(['pid', 'name', 'username', 'status', 'cpu_percent', 'memory_percent']):
            try:
                processes.append(proc.info)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
        
        # Sort by CPU usage and limit
        processes.sort(key=lambda x: x.get('cpu_percent') or 0, reverse=True)
        return processes[:limit]

    def protected_pids(self):
        """PIDs that must never be terminated: 0, 1, this process and its ancestors."""
        pids = {0, 1, os.getpid()}
        try:
            pids.update(p.pid for p in psutil.Process(os.getpid()).parents())
        except psutil.Error:
            # Still guard 0, 1 and ourselves rather than blocking every kill.
            logger.warning("Could not read parent processes for the kill guard", exc_info=True)
        return pids

    def kill_process(self, pid):
        """Terminate `pid`. psutil errors (NoSuchProcess, AccessDenied) propagate."""
        psutil.Process(pid).terminate()
        return f"Process {pid} terminated"

process_service = ProcessService()
