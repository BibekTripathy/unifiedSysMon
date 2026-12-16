"""Concurrent TCP connect scanner: target parsing, safety checks and the probe engine."""
import asyncio
import errno
import ipaddress
import os
import socket
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import yaml

MAX_HOSTS = 256
MAX_PROBES = 65_536
MIN_CONCURRENCY = 1
MAX_CONCURRENCY = 500
DEFAULT_CONCURRENCY = 200
MIN_TIMEOUT_MS = 50
MAX_TIMEOUT_MS = 5000
DEFAULT_TIMEOUT_MS = 800
GLOBAL_CONNECTION_LIMIT = 512
BANNER_BYTES = 256


class NetscanError(ValueError):
    """Base class for every scan request problem."""


class InvalidTarget(NetscanError):
    pass


class InvalidPorts(NetscanError):
    pass


class ScanTooLarge(NetscanError):
    pass


class TargetNotAllowed(NetscanError):
    pass


# ---------------------------------------------------------------- config files

def _config_dir() -> Path:
    # Same lookup as modules/mapper.py: the PyInstaller bundle keeps backend/config.
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "backend" / "config"
    return Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) / "config"


def _read_yaml(name: str):
    try:
        with open(_config_dir() / name, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except (OSError, yaml.YAMLError):
        return {}


def load_presets() -> dict[str, list[int]]:
    data = _read_yaml("port_presets.yaml")
    presets = {}
    for name, ports in data.items():
        if isinstance(ports, list):
            presets[str(name)] = sorted({int(p) for p in ports})
    return presets


# ---------------------------------------------------------------------- ports

def _parse_port_number(text: str) -> int:
    text = text.strip()
    if not text.isdigit():
        raise InvalidPorts(f"Invalid port: {text!r}")
    number = int(text)
    if not 1 <= number <= 65535:
        raise InvalidPorts(f"Port out of range (1-65535): {number}")
    return number


def parse_ports(spec: str) -> list[int]:
    if not isinstance(spec, str) or not spec.strip():
        raise InvalidPorts("No ports given")
    spec = spec.strip()

    # A single word that is not a number is a preset name.
    if not spec[0].isdigit():
        presets = load_presets()
        if spec not in presets:
            raise InvalidPorts(f"Unknown port preset: {spec!r}")
        return presets[spec]

    ports = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            raise InvalidPorts("Empty entry in port list")
        if "-" in part:
            low_text, _, high_text = part.partition("-")
            low = _parse_port_number(low_text)
            high = _parse_port_number(high_text)
            if low > high:
                raise InvalidPorts(f"Reversed port range: {part!r}")
            ports.update(range(low, high + 1))
        else:
            ports.add(_parse_port_number(part))
    return sorted(ports)


# ------------------------------------------------------------------ addresses

def _nets(*cidrs):
    return [ipaddress.ip_network(c) for c in cidrs]


# Never scanned, even when public targets are allowed.
_ALWAYS_REFUSED = _nets("169.254.0.0/16", "fe80::/10", "0.0.0.0/8", "::/128",
                        "224.0.0.0/4", "ff00::/8", "255.255.255.255/32")
# Scanned by default (loopback, private, shared address space).
_DEFAULT_ALLOWED = _nets("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                         "100.64.0.0/10", "::1/128", "fc00::/7")
_IPV4_MAPPED = ipaddress.ip_network("::ffff:0:0/96")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_6TO4 = ipaddress.ip_network("2002::/16")


def _embedded_ipv4(addr):
    """The IPv4 address hidden inside a mapped, NAT64 or 6to4 IPv6 address, else None."""
    if addr.version != 6:
        return None
    value = int(addr)
    if addr in _IPV4_MAPPED or addr in _NAT64:
        return ipaddress.IPv4Address(value & 0xFFFFFFFF)
    if addr in _6TO4:
        return ipaddress.IPv4Address((value >> 80) & 0xFFFFFFFF)
    return None


def is_allowed_address(ip: str, allow_public: bool) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    inner = _embedded_ipv4(addr)
    if inner is not None:
        addr = inner
    if any(addr in net for net in _ALWAYS_REFUSED if net.version == addr.version):
        return False
    if any(addr in net for net in _DEFAULT_ALLOWED if net.version == addr.version):
        return True
    return allow_public


# ----------------------------------------------------------------------- plan

@dataclass
class ScanPlan:
    hosts: list
    ports: list

    @property
    def total(self) -> int:
        return len(self.hosts) * len(self.ports)


def _default_resolver(name: str) -> list[str]:
    infos = socket.getaddrinfo(name, None, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(info[4][0] for info in infos))


def _cidr_hosts(entry: str):
    """Usable hosts of a CIDR, refusing huge ranges before listing them."""
    try:
        network = ipaddress.ip_network(entry, strict=False)
    except ValueError:
        raise InvalidTarget(f"Invalid target: {entry!r}")
    # num_addresses is at most 2 more than the usable host count.
    if network.num_addresses > MAX_HOSTS + 2:
        raise ScanTooLarge(f"{entry} has too many hosts (limit {MAX_HOSTS})")
    return [str(h) for h in network.hosts()]


def build_plan(targets: str, ports: str, *, resolver=None, allow_public: bool = False) -> ScanPlan:
    port_list = parse_ports(ports)
    entries = (targets or "").replace(",", " ").split()
    if not entries:
        raise InvalidTarget("No targets given")
    resolve = resolver or _default_resolver

    resolved: dict[str, list[str]] = {}  # one resolver call per hostname
    hosts: dict[str, None] = {}  # dict keeps first-seen order and drops duplicates
    for entry in entries:
        if "/" in entry:
            found = _cidr_hosts(entry)
        else:
            try:
                found = [str(ipaddress.ip_address(entry))]
            except ValueError:
                if entry not in resolved:
                    resolved[entry] = _resolve_name(entry, resolve)
                found = resolved[entry]
        for address in found:
            if not is_allowed_address(address, allow_public):
                raise TargetNotAllowed(f"Target not allowed: {address}")
            hosts[address] = None
        if len(hosts) > MAX_HOSTS:
            raise ScanTooLarge(f"Too many hosts (limit {MAX_HOSTS})")

    if len(hosts) * len(port_list) > MAX_PROBES:
        raise ScanTooLarge(f"Too many probes (limit {MAX_PROBES})")
    return ScanPlan(hosts=list(hosts), ports=port_list)


def _resolve_name(name: str, resolve) -> list[str]:
    try:
        addresses = resolve(name)
    except OSError:
        raise InvalidTarget(f"Cannot resolve host: {name!r}")
    addresses = list(dict.fromkeys(addresses or []))
    if not addresses:
        raise InvalidTarget(f"Cannot resolve host: {name!r}")
    for address in addresses:
        try:
            ipaddress.ip_address(address)
        except ValueError:
            raise InvalidTarget(f"Cannot resolve host: {name!r}")
    return addresses


# ------------------------------------------------------------------- services

def guess_service(port: int, banner: str | None) -> str | None:
    if banner:
        if banner.startswith("SSH-"):
            return "SSH"
        if banner.startswith("HTTP/"):
            return "HTTP"
        if banner.startswith("220"):
            upper = banner.upper()
            if "FTP" in upper:
                return "FTP"
            if "SMTP" in upper:
                return "SMTP"
    name = _read_yaml("criticalPorts.yaml").get(port)
    return str(name) if name else None


# ---------------------------------------------------------------------- probe

def _printable(data: bytes) -> str | None:
    text = "".join(chr(b) for b in data if 32 <= b < 127 or b in (9,))
    text = text.strip()
    return text or None


async def _read_banner(reader, timeout_ms: int) -> str | None:
    wait = min(1.0, timeout_ms / 1000)
    try:
        data = await asyncio.wait_for(reader.read(BANNER_BYTES), wait)
    except (asyncio.TimeoutError, OSError):
        return None
    return _printable(data or b"")


async def _close(writer) -> None:
    try:
        writer.close()
        await writer.wait_closed()
    except Exception:
        pass  # the connection is being thrown away anyway


async def probe(host, port, *, timeout_ms, banner=False, connect=None) -> dict:
    connect = connect or asyncio.open_connection
    result = {"host": host, "port": port, "state": "error", "latency_ms": None,
              "banner": None, "service": None}
    started = time.perf_counter()
    try:
        reader, writer = await asyncio.wait_for(connect(host, port), timeout_ms / 1000)
    except asyncio.TimeoutError:
        result["state"] = "filtered"
        return result
    except ConnectionRefusedError:
        result["state"] = "closed"
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return result
    except OSError:  # includes EMFILE (too many open files)
        return result

    result["state"] = "open"
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
    try:
        if banner:
            result["banner"] = await _read_banner(reader, timeout_ms)
    finally:
        await _close(writer)
    result["service"] = guess_service(port, result["banner"])
    return result


# ------------------------------------------------------------------- run_scan

async def run_scan(plan, *, concurrency, timeout_ms, banner=False, connect=None,
                   on_result=None, global_limit=None) -> list[dict]:
    local_limit = asyncio.Semaphore(concurrency)

    async def one(host, port):
        async with local_limit:
            if global_limit is not None:
                async with global_limit:
                    result = await probe(host, port, timeout_ms=timeout_ms,
                                         banner=banner, connect=connect)
            else:
                result = await probe(host, port, timeout_ms=timeout_ms,
                                     banner=banner, connect=connect)
        if on_result is not None:
            on_result(result)
        return result

    tasks = [asyncio.ensure_future(one(h, p)) for h in plan.hosts for p in plan.ports]
    try:
        return list(await asyncio.gather(*tasks))
    except BaseException:
        # Cancelling the caller (or a failing callback) must stop every probe.
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
