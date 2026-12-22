import time
from datetime import datetime
from rich.live import Live
from rich.table import Table
from rich.panel import Panel
from rich.layout import Layout
from rich.console import Group
from rich import box
from rich.markup import escape

from modules.scanner import scan_listening_ports
from modules.mapper import processes_map
from modules.comparator import compare_scans
from modules.display import safe_text, strip_controls
from utils.logger import logger


SCOPE_COLOURS = {"all_interfaces": "red", "address": "yellow", "loopback": "green"}


def format_endpoint(entry):
    """ip:port/protocol, with IPv6 addresses in brackets."""
    ip = entry.get("ip", "")
    if ":" in ip:
        ip = f"[{ip}]"
    return f"{ip}:{entry['port']}/{entry['protocol']}"


def describe_changes(added, removed, changed):
    """One plain-text line per change, no markup or timestamp.

    Control characters are removed here; markup is escaped by whoever prints the line.
    """
    lines = []
    for p in added:
        lines.append(f"[+] New port found: {format_endpoint(p)} ({p.get('process_name', 'unknown')})")
    for p in removed:
        lines.append(f"[-] Port closed: {format_endpoint(p)} ({p.get('process_name', 'unknown')})")
    for p in changed:
        lines.append(f"[~] {format_endpoint(p)} changed: {p['old_process']} -> {p['new_process']}")
    return [strip_controls(line) for line in lines]


def generate_table(data):
    table = Table(title="Live Port Monitor", box=box.ROUNDED, expand=True)
    table.add_column("Proto", style="cyan", width=6)
    table.add_column("Port", style="bold", width=8)
    table.add_column("Service", style="green")
    table.add_column("IP", style="green")
    table.add_column("Scope", style="blue")
    table.add_column("Process", style="magenta")
    table.add_column("User", style="yellow")
    table.add_column("PID", style="dim")

    # Sort data by port for stability
    data.sort(key=lambda x: x.get("port", 0))

    for d in data:
        row_data = [
            d.get("protocol", "N/A"),
            str(d.get("port", "N/A")),
            d.get("service_guess", "Unknown"),
            d.get("ip", "N/A"),
            d.get("scope", "N/A"),
            d.get("process_name", d.get("process", "Unknown")),
            d.get("username", d.get("user", "Unknown")),
            str(d.get("pid", "N/A")),
        ]
        # every value comes from the system, so make all of them safe before adding colour
        row_data = [safe_text(value) for value in row_data]

        colour = SCOPE_COLOURS.get(d.get("scope"), "white")
        row_data[3] = f"[{colour}]{row_data[3]}[/{colour}]"

        table.add_row(*row_data)

    return table


def start_monitor(interval=2, console=None):
    if not console:
        from rich.console import Console
        console = Console()

    event_log = []
    max_log_lines = 5
    
    # Initial scan
    console.print("[blue]Initializing monitor...[/blue]")
    # One dict per scan: each PID is looked up once, as in /api/scan.
    process_cache = {}
    raw_ports = scan_listening_ports(process_cache)
    current_scan = processes_map(raw_ports, process_cache)
    previous_scan = current_scan

    with Live(console=console, screen=True, auto_refresh=False) as live:
        while True:
            try:
                # 1. Perform Scan
                # A new cache each loop, so a PID reused by another process is looked up again.
                process_cache = {}
                raw_ports = scan_listening_ports(process_cache)
                current_scan = processes_map(raw_ports, process_cache)

                # 2. Compare
                added, removed, changed = compare_scans(previous_scan, current_scan)
                
                timestamp = datetime.now().strftime("%H:%M:%S")

                # describe_changes gives plain lines; colour is added by prefix
                for line in reversed(describe_changes(added, removed, changed)):
                    colour = {"+": "green", "-": "red"}.get(line[1], "yellow")
                    event_log.insert(0, f"[{timestamp}] [{colour}]{escape(line)}[/{colour}]")

                # Trim log
                if len(event_log) > max_log_lines:
                    event_log = event_log[:max_log_lines]

                # 3. Render
                table = generate_table(current_scan)
                
                log_content = "\n".join(event_log) if event_log else "[dim]No recent events[/dim]"
                log_panel = Panel(log_content, title="Activity Log", border_style="blue", height=max_log_lines + 2)

                render_group = Group(
                    table,
                    log_panel,
                    f"\n[dim]Refreshing every {interval}s. Press Ctrl+C to exit.[/dim]"
                )

                live.update(render_group, refresh=True)
                
                # Update state
                previous_scan = current_scan
                time.sleep(interval)

            except KeyboardInterrupt:
                break
            except Exception as e:
                logger.error(f"Monitor error: {e}", exc_info=True)
                # Don't crash the UI immediately, maybe just log it
                time.sleep(interval)

    console.print("[blue]Monitor stopped.[/blue]")
