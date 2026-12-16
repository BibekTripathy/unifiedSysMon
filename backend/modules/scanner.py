import ipaddress
import psutil
import socket
from utils.logger import logger


def process_for(pid, process_cache):
    """psutil.Process for pid, built once per scan. Raises psutil errors.

    `process_cache` is a dict owned by one scan, so concurrent scans never share it.
    """
    if pid not in process_cache:
        process_cache[pid] = psutil.Process(pid)
    return process_cache[pid]


def classify_address(ip):
    """Return (scope, exposed) for a bind address."""
    try:
        # Link-local IPv6 addresses carry a "%zone" suffix that ipaddress rejects.
        addr = ipaddress.ip_address(str(ip).split("%", 1)[0])
    except ValueError:
        return "address", True
    if addr.version == 6 and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    if addr.is_unspecified:
        return "all_interfaces", True
    if addr.is_loopback:
        return "loopback", False
    return "address", True


def scan_listening_ports(process_cache=None):
    """List listening TCP sockets and unconnected UDP sockets.

    Errors from psutil propagate so callers can report them. The mapper adds
    the remaining process details. Pass the same `process_cache` dict to
    processes_map() so each PID is looked up once per scan.
    """
    if process_cache is None:
        process_cache = {}
    results = []
    for conn in psutil.net_connections(kind="inet"):
        if not conn.laddr or len(conn.laddr) < 2:
            continue
        if conn.type == socket.SOCK_STREAM and conn.status == psutil.CONN_LISTEN:
            proto = "TCP"
        elif conn.type == socket.SOCK_DGRAM and not conn.raddr:
            proto = "UDP"
        else:
            continue
        ip_str = str(conn.laddr[0])
        scope, exposed = classify_address(ip_str)
        try:
            process_name = process_for(conn.pid, process_cache).name() if conn.pid else "Unknown"
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            process_name = "Unknown"
        results.append(
            {
                "protocol": proto,
                "port": conn.laddr[1],
                "ip": ip_str,
                "scope": scope,
                "exposed": exposed,
                "pid": conn.pid,
                "process_name": process_name,
            }
        )

    logger.info(f"Discovered {len(results)} listening ports")
    return results


def is_port_open(port, protocol="tcp"):
    sock = None
    try:
        if protocol.lower() == "tcp":
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1)
            result = sock.connect_ex(("127.0.0.1", port))
            return result == 0
        else:
            return False
    except Exception as e:
        logger.debug(f"Check port {port}/{protocol} failed: {e}")
        return False
    finally:
        if sock:
            sock.close()
