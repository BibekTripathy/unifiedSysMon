import functools
import platform
import socket
import sys
import psutil
import time

def get_cpu_info():
    return {
        "total": psutil.cpu_percent(interval=None),
        "per_core": psutil.cpu_percent(interval=None, percpu=True)
    }

def get_memory_info():
    mem = psutil.virtual_memory()
    return {
        "total": mem.total,
        "used": mem.used,
        "available": mem.available,
        "percent": mem.percent
    }

def get_disk_info():
    partitions = psutil.disk_partitions()
    disk_data = []

    for p in partitions:
        try:
            usage = psutil.disk_usage(p.mountpoint)
            disk_data.append({
                "device": p.device,
                "mountpoint": p.mountpoint,
                "total": usage.total,
                "used": usage.used,
                "percent": usage.percent
            })
        except:
            continue

    return disk_data

def get_network_info():
    net = psutil.net_io_counters()
    return {
        "bytes_sent": net.bytes_sent,
        "bytes_recv": net.bytes_recv,
        "packets_sent": net.packets_sent,
        "packets_recv": net.packets_recv,
        "errin": net.errin,
        "errout": net.errout,
        "dropin": net.dropin,
        "dropout": net.dropout
    }

def get_uptime():
    return time.time() - psutil.boot_time()

def get_swap_info():
    swap = psutil.swap_memory()
    return {"total": swap.total, "used": swap.used, "percent": swap.percent}


def get_disk_io():
    # Cumulative counters since boot; clients turn them into rates.
    # psutil returns None on machines without disk counters.
    counters = psutil.disk_io_counters()
    if counters is None:
        return None
    return {"read_bytes": counters.read_bytes, "write_bytes": counters.write_bytes}


def get_load_avg():
    # Missing on some platforms; the caller turns the error into null.
    try:
        one, five, fifteen = psutil.getloadavg()
    except (AttributeError, OSError):
        return None
    return [float(one), float(five), float(fifteen)]


def get_temperatures():
    """Highest valid reading per sensor group, e.g. {"coretemp": 62.0}."""
    read_sensors = getattr(psutil, "sensors_temperatures", None)
    if read_sensors is None:  # Windows and macOS builds of psutil
        return {}
    result = {}
    for group, entries in read_sensors().items():
        # Sensors report 0, negative or huge values when unplugged or broken.
        valid = [
            e.current for e in entries
            if e.current is not None and 0 < e.current < 150
        ]
        if valid:
            result[group] = round(max(valid), 1)
    return result


def _read_cpu_model():
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for line in f:
                    if line.lower().startswith("model name"):
                        return line.split(":", 1)[1].strip() or None
        except OSError:
            pass
    return platform.processor() or None


@functools.lru_cache(maxsize=1)
def get_host_info():
    # Hostname, OS and CPU model do not change while the app runs, so read
    # them once instead of on every 3-second poll.
    return {
        "hostname": socket.gethostname(),
        "os": f"{platform.system()} {platform.release()}",
        "arch": platform.machine(),
        "cpu_count": psutil.cpu_count(logical=True),
        "cpu_model": _read_cpu_model(),
    }
