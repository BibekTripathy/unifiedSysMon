import sys
import json
import argparse
import asyncio
import ipaddress
import os
import time
from datetime import datetime
from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn
from rich.markup import escape
from rich.prompt import Prompt, IntPrompt, Confirm
from rich.table import Table
from modules.scanner import scan_listening_ports
from modules.mapper import processes_map
from modules.comparator import load_scan_from_file, compare_scans
from modules.display import safe_text
from modules.monitor import start_monitor, SCOPE_COLOURS, format_endpoint
from utils.logger import logger
import settings
from modules import netscan

console = Console()
use_color = True
last_scan_results = []


def configure_output(color):
    """Switch between coloured output and plain output (--no-color)."""
    global console, use_color
    use_color = color
    # Prompts take this console too, so prompting and printing share the same plain output.
    console = Console(no_color=not color)


def markup(text, style):
    """Wrap text in rich markup, or return it unchanged when colour is off."""
    return f"[{style}]{text}[/{style}]" if use_color else text


def col_style(style):
    """Column style kwargs; empty when colour is off so columns stay plain."""
    return {"style": style} if use_color else {}


def render_table(data, detailed=False):
    if not data:
        console.print(markup("No listening ports found", "yellow"))
        return

    table = Table(title=" Listening Ports")

    table.add_column("Proto", **col_style("cyan"))
    table.add_column("Port", **col_style("bold"))
    table.add_column("Service", **col_style("green"))
    table.add_column("IP", **col_style("green"))
    table.add_column("Scope", **col_style("blue"))
    table.add_column("Process", width=20, **col_style("magenta"))
    table.add_column("User", **col_style("yellow"))

    if detailed:
        table.add_column("PID", **col_style("dim"))
        table.add_column("Exe", width=30, **col_style("dim"))
        table.add_column("Status", **col_style("dim"))

    for d in data:
        row_data = [
            d.get("protocol", "N/A"),
            str(d.get("port", "N/A")),
            d.get("service_guess", "Unknown"),
            d.get("ip", "N/A"),
            d.get("scope", "N/A"),
            d.get("process_name", d.get("process", "Unknown")),
            d.get("username", d.get("user", "Unknown")),
        ]

        if detailed:
            row_data.extend(
                [
                    str(d.get("pid", "N/A")),
                    d.get("exe_path", d.get("exe", "N/A")) or "N/A",
                    d.get("status", "N/A"),
                ]
            )

        # every value comes from the system, so make all of them safe before adding colour
        row_data = [safe_text(value) for value in row_data]

        # colour code according to scope (plain under --no-color)
        scope = d.get("scope", "")
        row_data[3] = markup(row_data[3], SCOPE_COLOURS.get(scope, "white"))

        table.add_row(*row_data)

    console.print(table)
    console.print(markup(f"Found {len(data)} listening port(s)", "dim"))


def print_diff_report(added, removed, changed):
    if not added and not removed and not changed:
        console.print(markup("No changes detected compared to baseline.", "bold green"))
        return

    # plain mode also drops the bold header style, matching the old simple output
    header = {} if use_color else {"header_style": ""}
    table = Table(title="Scan Comparison Report", **header)
    table.add_column("Type", **col_style("bold"))
    table.add_column("Address")
    table.add_column("Details")

    for p in added:
        table.add_row(
            markup("[+] New", "green"),
            safe_text(format_endpoint(p)),
            safe_text(f"Process: {p.get('process_name', 'N/A')}"),
        )

    for p in removed:
        table.add_row(
            markup("[-] Closed", "red"),
            safe_text(format_endpoint(p)),
            safe_text(f"Was: {p.get('process_name', 'N/A')}"),
        )

    for p in changed:
        table.add_row(
            markup("[~] Changed", "yellow"),
            safe_text(format_endpoint(p)),
            # escape the joined text: two halves can form a tag together
            safe_text(f"{p['old_process']} -> {p['new_process']}"),
        )

    console.print(table)


def export_to_json(data, filename=None, force=False):
    if not data:
        console.print(markup("No scan data to export. Please run a scan first.", "yellow"))
        return

    if not filename:
        default_filename = (
            f"scan_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        filename = Prompt.ask(
            "Enter filename to save JSON", default=default_filename, console=console
        )

    if os.path.exists(filename) and not force:
        confirm = Confirm.ask(
            markup(f"File '{filename}' already exists. Overwrite?", "yellow"),
            console=console,
        )
        if not confirm:
            console.print(markup("Export cancelled.", "blue"))
            return

    if os.path.exists(filename) and force:
        logger.info(f"File {filename} exists. Overwriting old data due to --force.")

    export_data = {
        "scan_time": datetime.now().isoformat(),
        "total_ports": len(data),
        "ports": data,
    }

    try:
        with open(filename, "w") as f:
            json.dump(export_data, f, indent=2, default=str)
        logger.info(f"Results exported to {filename}")
        console.print(markup(f"✓ Results successfully exported to {filename}", "green"))
    except Exception as e:
        logger.error(f"Failed to export to {filename}: {e}")
        console.print(markup(f"✗ Failed to export: {e}", "red"))


def run_scan(detailed=False, quiet=False):
    global last_scan_results
    if not quiet:
        console.print(markup("Scanning for listening ports...", "bold blue"))
    try:
        # One dict per scan: each PID is looked up once, as in /api/scan.
        process_cache = {}
        ports = scan_listening_ports(process_cache)
        if not ports:
            if not quiet:
                console.print(markup("No listening ports found", "yellow"))
            last_scan_results = []
            return []

        mapped = processes_map(ports, process_cache)
        last_scan_results = mapped

        if not quiet:
            render_table(mapped, detailed=detailed)

        return mapped

    except Exception as e:
        logger.error(f"Scan failed: {e}", exc_info=True)
        if not quiet:
            console.print(markup(f"Error during scan: {e}", "red"))
        return []


def print_menu():
    console.print(markup("\nPort Scanner Menu", "bold green"))
    console.print("1. Scan Ports (Basic)")
    console.print("2. Scan Ports (Detailed)")
    console.print("3. Export Last Scan to JSON")
    console.print("4. Watch Mode (Live Monitor)")
    console.print("5. Exit")


def interactive_mode():
    console.print(f"{markup('Port Scanner', 'bold')} - Interactive Mode")

    while True:
        print_menu()
        choice = IntPrompt.ask(
            "Select an option", choices=["1", "2", "3", "4", "5"], show_choices=False,
            console=console,
        )

        if choice == 1:
            run_scan(detailed=False)
        elif choice == 2:
            run_scan(detailed=True)
        elif choice == 3:
            export_to_json(last_scan_results)
        elif choice == 4:
            start_monitor(console=console)
        elif choice == 5:
            console.print(markup("Goodbye!", "blue"))
            sys.exit(0)

        console.input(markup("\nPress Enter to continue...", "dim"))


STATE_COLOURS = {"open": "green", "closed": "red", "filtered": "yellow", "error": "magenta"}


def _host_sort_key(host):
    """Numeric host order, IPv4 before IPv6 (version 4 < 6)."""
    ip = ipaddress.ip_address(host)
    return (ip.version, int(ip))


def render_netscan_table(results, show_all, with_banner):
    """Print the results table; only open ports unless show_all."""
    shown = [r for r in results if show_all or r["state"] == "open"]
    shown.sort(key=lambda r: (_host_sort_key(r["host"]), r["port"]))
    if not shown:
        console.print(markup("No open ports found (use --all to list every probe)", "yellow"))
        return

    table = Table(title=" Network Scan")
    table.add_column("Host", **col_style("cyan"))
    table.add_column("Port", justify="right", **col_style("bold"))
    table.add_column("State")
    table.add_column("Latency (ms)", justify="right", **col_style("dim"))
    table.add_column("Service", **col_style("green"))
    if with_banner:
        table.add_column("Banner", overflow="fold", **col_style("dim"))

    for r in shown:
        latency = "-" if r["latency_ms"] is None else f"{r['latency_ms']:.1f}"
        row = [
            r["host"],
            str(r["port"]),
            markup(r["state"], STATE_COLOURS.get(r["state"], "white")),
            latency,
            r["service"] or "",
        ]
        if with_banner:
            row.append(escape(r["banner"] or ""))
        table.add_row(*row)
    console.print(table)


def print_netscan_summary(results, total, started, interrupted):
    counts = {state: 0 for state in ("open", "closed", "filtered", "error")}
    for r in results:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    elapsed = time.monotonic() - started
    parts = ", ".join(f"{n} {state}" for state, n in counts.items())
    note = " (interrupted)" if interrupted else ""
    console.print(
        markup(f"{parts} | {len(results)} of {total} probes | {elapsed:.1f} s{note}", "dim")
    )


def run_netscan(args):
    """The `netscan` subcommand. Returns the process exit code."""
    if not netscan.MIN_CONCURRENCY <= args.concurrency <= netscan.MAX_CONCURRENCY:
        console.print(markup(
            f"Error: --concurrency must be {netscan.MIN_CONCURRENCY}-{netscan.MAX_CONCURRENCY}", "red"))
        return 2
    if not netscan.MIN_TIMEOUT_MS <= args.timeout_ms <= netscan.MAX_TIMEOUT_MS:
        console.print(markup(
            f"Error: --timeout-ms must be {netscan.MIN_TIMEOUT_MS}-{netscan.MAX_TIMEOUT_MS}", "red"))
        return 2

    allow_public = settings.env("NETSCAN_ALLOW_PUBLIC") == "1"
    try:
        # All target checks happen here, before any connection is made.
        plan = netscan.build_plan(args.targets, args.ports, allow_public=allow_public)
    except netscan.TargetNotAllowed as e:
        console.print(markup(
            f"Error: {e}", "red"))
        return 2
    except netscan.NetscanError as e:
        console.print(markup(f"Error: {e}", "red"))
        return 2

    console.print(markup(
        f"Scanning {len(plan.hosts)} host(s) x {len(plan.ports)} port(s) = {plan.total} probes",
        "bold blue"))

    results = []
    started = time.monotonic()
    interrupted = False
    # Colour mode gets a live bar; plain mode prints a line every 10 %.
    fancy = use_color and console.is_terminal
    progress = Progress(
        TextColumn("{task.description}"), BarColumn(),
        TextColumn("{task.completed}/{task.total}"), TimeElapsedColumn(),
        console=console, transient=True, disable=not fancy,
    )
    task_id = progress.add_task("Probing", total=plan.total)
    next_mark = [10]

    def on_result(result):
        results.append(result)
        progress.update(task_id, completed=len(results))
        if not fancy:
            percent = len(results) * 100 // plan.total
            if percent >= next_mark[0]:
                console.print(f"progress: {len(results)}/{plan.total} ({percent}%)")
                next_mark[0] = percent // 10 * 10 + 10

    try:
        with progress:
            asyncio.run(netscan.run_scan(
                plan, concurrency=args.concurrency, timeout_ms=args.timeout_ms,
                banner=args.banner, on_result=on_result))
    except KeyboardInterrupt:
        interrupted = True
        console.print(markup("\nInterrupted; showing probes that finished.", "yellow"))

    render_netscan_table(results, args.all, args.banner)
    print_netscan_summary(results, plan.total, started, interrupted)
    return 130 if interrupted else 0


def main():
    parser = argparse.ArgumentParser(description="Port Scanner")
    parser.add_argument(
        "-s", "--scan", action="store_true", help="Run scan immediately"
    )
    parser.add_argument(
        "-d", "--detailed", action="store_true", help="Include detailed process info"
    )
    parser.add_argument("-j", "--json", help="Export results to specified JSON file")
    parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Overwrite existing files without asking",
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="Suppress console table output"
    )
    parser.add_argument(
        "-c", "--compare", help="Compare current scan with a baseline JSON file"
    )
    parser.add_argument(
        "-w", "--watch", action="store_true", help="Run in live monitor mode"
    )
    parser.add_argument(
        "-i", "--interval", type=int, default=2, help="Refresh interval for watch mode (seconds)"
    )
    parser.add_argument(
        "--no-color", action="store_true", help="Plain output without colours or styles"
    )

    subparsers = parser.add_subparsers(dest="command")
    net = subparsers.add_parser("netscan", help="Scan other hosts for open TCP ports")
    net.add_argument("targets", help="IPs, CIDRs or hostnames, comma or space separated")
    net.add_argument("--ports", default="top100",
                     help="e.g. 22,80,8000-8100 or a preset name (default: top100)")
    net.add_argument("--concurrency", type=int, default=netscan.DEFAULT_CONCURRENCY,
                     help=f"probes in flight at once (default {netscan.DEFAULT_CONCURRENCY})")
    net.add_argument("--timeout-ms", type=int, default=netscan.DEFAULT_TIMEOUT_MS,
                     help=f"per-probe timeout (default {netscan.DEFAULT_TIMEOUT_MS})")
    net.add_argument("--banner", action="store_true", help="read a banner from open ports")
    net.add_argument("--all", action="store_true", help="show closed/filtered probes too")
    # also accepted after the subcommand; own dest so it cannot reset the top-level flag
    net.add_argument("--no-color", dest="netscan_no_color", action="store_true",
                     help="Plain output without colours or styles")

    args = parser.parse_args()

    if args.no_color or getattr(args, "netscan_no_color", False):
        configure_output(color=False)

    if args.command == "netscan":
        sys.exit(run_netscan(args))

    elif args.watch:
        start_monitor(interval=args.interval, console=console)

    elif args.compare:
        baseline = load_scan_from_file(args.compare)
        if baseline is None:
            sys.exit(1)

        current = run_scan(detailed=args.detailed, quiet=True)
        added, removed, changed = compare_scans(baseline, current)
        print_diff_report(added, removed, changed)
        if args.json:
            export_to_json(current, filename=args.json, force=args.force)

    elif args.scan or args.json:
        results = run_scan(detailed=args.detailed, quiet=args.quiet)
        if args.json:
            export_to_json(results, filename=args.json, force=args.force)
    else:
        interactive_mode()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print(markup("\nGoodbye!", "blue"))
        sys.exit(0)
