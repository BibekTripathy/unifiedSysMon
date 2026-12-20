"""Concurrent TCP connect scanner: target parsing, safety checks and the probe engine."""
import asyncio
import concurrent.futures
import errno
import functools
import ipaddress
import os
import socket
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import yaml

MAX_HOSTS = 256
MAX_TARGET_ENTRIES = 256
MAX_PROBES = 65_536
MIN_CONCURRENCY = 1
MAX_CONCURRENCY = 500
DEFAULT_CONCURRENCY = 200
MIN_TIMEOUT_MS = 50
MAX_TIMEOUT_MS = 5000
DEFAULT_TIMEOUT_MS = 800
GLOBAL_CONNECTION_LIMIT = 512
BANNER_BYTES = 256
DEFAULT_LOOKUP_DEADLINE_SECONDS = 10
MAX_LOOKUP_DEADLINE_SECONDS = 300
MAX_LOOKUP_THREADS = 8
MAX_NAMES_IN_MESSAGE = 5


class NetscanError(ValueError):
    """Base class for every scan request problem."""


class LookupTimeout(NetscanError):
    """Hostname lookups did not all finish within the total deadline."""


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

def _is_ascii_digits(text: str) -> bool:
    # str.isdigit() also accepts "²" and Arabic digits, which int() may reject or misread.
    return text.isascii() and text.isdigit()


def _parse_port_number(text: str) -> int:
    text = text.strip()
    if not _is_ascii_digits(text):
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
    if not _is_ascii_digits(spec[0]):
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
_SIIT = ipaddress.ip_network("::ffff:0:0:0/96")
_IPV4_COMPATIBLE = ipaddress.ip_network("::/96")
# 64:ff9b:1::/48 (local-use NAT64) is left as an ordinary public address.


def _embedded_ipv4(addr):
    """The IPv4 address hidden inside a mapped, compatible, SIIT, NAT64 or 6to4 IPv6 address."""
    if addr.version != 6:
        return None
    value = int(addr)
    if addr in _IPV4_MAPPED or addr in _NAT64 or addr in _SIIT:
        return ipaddress.IPv4Address(value & 0xFFFFFFFF)
    # ::a.b.c.d (deprecated IPv4-compatible); "::" and "::1" are handled as themselves.
    if addr in _IPV4_COMPATIBLE and value > 1:
        return ipaddress.IPv4Address(value)
    if addr in _6TO4:
        return ipaddress.IPv4Address((value >> 80) & 0xFFFFFFFF)
    return None


def _address_policy(ip: str, allow_public: bool) -> str:
    """One of "ok", "invalid", "never" (always refused) or "public" (needs the flag)."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "invalid"
    inner = _embedded_ipv4(addr)
    if inner is not None:
        addr = inner
    if any(addr in net for net in _ALWAYS_REFUSED if net.version == addr.version):
        return "never"
    if any(addr in net for net in _DEFAULT_ALLOWED if net.version == addr.version):
        return "ok"
    return "ok" if allow_public else "public"


def is_allowed_address(ip: str, allow_public: bool) -> bool:
    return _address_policy(ip, allow_public) == "ok"


def _check_address(address: str, allow_public: bool) -> None:
    policy = _address_policy(address, allow_public)
    if policy == "never":
        raise TargetNotAllowed(
            f"{address} is a link-local, multicast or unspecified address and is never scanned")
    if policy != "ok":
        raise TargetNotAllowed(
            f"{address} is a public address; set UNIFIEDSYSMON_NETSCAN_ALLOW_PUBLIC=1 "
            "on the server to allow public targets")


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


def _is_ip(entry: str) -> bool:
    try:
        ipaddress.ip_address(entry)
        return True
    except ValueError:
        return False


def _lookup_all(names: list[str], resolve, deadline_seconds: float) -> dict:
    """Resolve every name at once under ONE shared deadline.

    Returns name -> addresses, or name -> the OSError the resolver raised. Raises
    LookupTimeout if any name is still unresolved when the deadline passes.
    """
    if not names:
        return {}  # no hostnames: no threads
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=min(MAX_LOOKUP_THREADS, len(names)))
    try:
        futures = {name: pool.submit(resolve, name) for name in names}
        concurrent.futures.wait(futures.values(), timeout=deadline_seconds)
        # Decide what is unresolved before shutdown: shutdown cancels the queued futures.
        stuck = [name for name, future in futures.items() if not future.done()]
    finally:
        # Do not wait for stuck lookups: abandon them, their threads end on their own.
        pool.shutdown(wait=False, cancel_futures=True)

    if stuck:
        shown = ", ".join(repr(n) for n in stuck[:MAX_NAMES_IN_MESSAGE])
        if len(stuck) > MAX_NAMES_IN_MESSAGE:
            shown += f" and {len(stuck) - MAX_NAMES_IN_MESSAGE} more"
        raise LookupTimeout(f"Looking up host names took longer than {deadline_seconds:g} "
                            f"seconds: {shown}. Use IP addresses instead, or try again.")

    results = {}
    for name, future in futures.items():
        error = future.exception()
        if error is None:
            results[name] = future.result()
        elif isinstance(error, OSError):
            results[name] = error
        else:
            raise error
    return results


def build_plan(targets: str, ports: str, *, resolver=None, allow_public: bool = False,
               lookup_deadline=None) -> ScanPlan:
    port_list = parse_ports(ports)
    entries = (targets or "").replace(",", " ").split()
    if not entries:
        raise InvalidTarget("No targets given")
    if len(entries) > MAX_TARGET_ENTRIES:  # before any DNS lookup
        raise ScanTooLarge(f"Too many target entries (limit {MAX_TARGET_ENTRIES})")
    resolve = resolver or _default_resolver
    if lookup_deadline is None:
        lookup_deadline = DEFAULT_LOOKUP_DEADLINE_SECONDS
    # Clamp so a direct call with inf or a huge value cannot overflow concurrent.futures.wait.
    lookup_deadline = min(lookup_deadline, MAX_LOOKUP_DEADLINE_SECONDS)

    # Cheap checks first: IP literals and CIDR ranges are parsed, sized and checked against
    # the address policy before any DNS lookup, so their errors never wait for a resolver.
    literal_hosts: dict[str, list[str]] = {}
    literal_addresses: set[str] = set()  # distinct literal hosts so far
    for entry in entries:
        if "/" in entry:
            literal_hosts[entry] = _cidr_hosts(entry)
        elif _is_ip(entry):
            literal_hosts[entry] = [str(ipaddress.ip_address(entry))]
        else:
            continue
        for address in literal_hosts[entry]:
            _check_address(address, allow_public)
        literal_addresses.update(literal_hosts[entry])
        # Fail now: slow hostname lookups must not delay a request that is already too big.
        if len(literal_addresses) > MAX_HOSTS:
            raise ScanTooLarge(f"Too many hosts (limit {MAX_HOSTS})")

    # One lookup per distinct hostname, all under one deadline.
    names = list(dict.fromkeys(e for e in entries if e not in literal_hosts))
    looked_up = _lookup_all(names, resolve, lookup_deadline)

    hosts: dict[str, None] = {}  # dict keeps first-seen order and drops duplicates
    for entry in entries:
        if entry in literal_hosts:
            found = literal_hosts[entry]
        else:
            found = _check_resolved(entry, looked_up[entry])
            for address in found:
                _check_address(address, allow_public)
        for address in found:
            hosts[address] = None
        if len(hosts) > MAX_HOSTS:
            raise ScanTooLarge(f"Too many hosts (limit {MAX_HOSTS})")

    if len(hosts) * len(port_list) > MAX_PROBES:
        raise ScanTooLarge(f"Too many probes (limit {MAX_PROBES})")
    return ScanPlan(hosts=list(hosts), ports=port_list)


def _check_resolved(name: str, addresses) -> list[str]:
    """Turn a lookup result (or the OSError it raised) into addresses, or InvalidTarget."""
    if isinstance(addresses, OSError):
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

@functools.lru_cache(maxsize=1)
def _service_names() -> dict:
    # Read once: guess_service runs on the event loop, so no disk access per open port.
    return _read_yaml("criticalPorts.yaml")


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
    name = _service_names().get(port)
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
        await asyncio.wait_for(writer.wait_closed(), 1.0)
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
    # A fixed number of workers pull (host, port) pairs from one shared iterator, so
    # memory stays proportional to concurrency, not to the number of probes.
    pairs = ((h, p) for h in plan.hosts for p in plan.ports)
    results = []

    async def worker():
        for host, port in pairs:  # the generator is shared: each pair is taken once
            if global_limit is not None:
                async with global_limit:
                    result = await probe(host, port, timeout_ms=timeout_ms,
                                         banner=banner, connect=connect)
            else:
                result = await probe(host, port, timeout_ms=timeout_ms,
                                     banner=banner, connect=connect)
            results.append(result)
            if on_result is not None:
                on_result(result)

    workers = [asyncio.ensure_future(worker()) for _ in range(min(concurrency, plan.total) or 1)]
    try:
        await asyncio.gather(*workers)
    except BaseException:
        # Cancelling the caller (or a failing callback) must stop every worker.
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
        raise
    return results
