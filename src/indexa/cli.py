"""Command-line interface.

``indexa`` on its own starts the local app and opens it in the browser.

Exit codes (stable, for CI):
  0  audit completed; no finding at or above --fail-on
  1  audit completed; at least one finding at or above --fail-on
  2  usage or configuration error, invalid URL, or unsafe target
  3  the site could not be audited (start URL unreachable)
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import io
import json
import sys
from pathlib import Path

from indexa import __version__
from indexa.config import (
    PAGESPEED_STRATEGIES,
    SEVERITY_THRESHOLDS,
    ConfigError,
    Settings,
    load_settings,
    validate,
)

EXIT_OK, EXIT_FINDINGS, EXIT_USAGE, EXIT_UNREACHABLE = 0, 1, 2, 3
FORMATS = ("text", "json", "markdown")
_EXTENSION_FORMATS = {".json": "json", ".md": "markdown", ".markdown": "markdown", ".txt": "text"}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="indexa",
        description="See how search engines and AI systems find, read and describe your website. "
        "Run `indexa` on its own to open the app in your browser.",
    )
    parser.add_argument("--version", action="version", version=f"indexa {__version__}")
    _add_ui_flags(parser)  # `indexa --port 9000` works like `indexa ui --port 9000`
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    audit = sub.add_parser("audit", help="crawl a website and report technical and AI-readiness issues")
    audit.add_argument("url", help="URL to audit, e.g. https://example.com (https:// is assumed if omitted)")
    audit.add_argument("--max-pages", type=int, help="maximum URLs to fetch (default 100)")
    audit.add_argument("--max-depth", type=int, help="maximum link depth from the start URL (default 10)")
    audit.add_argument("--concurrency", type=int, help="parallel requests to the site (default 4)")
    audit.add_argument("--timeout", type=float, help="per-request timeout in seconds (default 15)")
    audit.add_argument("--format", choices=FORMATS, help="output format (default: from --output extension, else text)")
    audit.add_argument("-o", "--output", help="write the report to this file instead of stdout")
    audit.add_argument(
        "--pagespeed",
        nargs="?",
        const="mobile",
        choices=PAGESPEED_STRATEGIES,
        help="also measure the start page with Google PageSpeed Insights (sends the URL to Google); "
        "optional value: mobile (default), desktop or both",
    )
    audit.add_argument("--ignore-robots", action="store_true", help="crawl URLs disallowed by robots.txt (your own site only)")
    audit.add_argument("--no-sitemaps", action="store_true", help="do not read sitemaps")
    audit.add_argument(
        "--allow-private",
        action="store_true",
        help="allow localhost and private-network targets, for auditing a local development server",
    )
    audit.add_argument("--fail-on", choices=SEVERITY_THRESHOLDS, help="exit 1 if any finding is this severe (default never)")
    audit.add_argument("--config", help=f"config file (default ./indexa.toml if present)")
    audit.add_argument("-q", "--quiet", action="store_true", help="no progress output")
    audit.add_argument("--no-color", action="store_true", help="disable coloured terminal output")

    rules = sub.add_parser("rules", help="list every audit rule")
    rules.add_argument("--format", choices=FORMATS, default="text")

    report = sub.add_parser("report", help="re-render a saved JSON report")
    report.add_argument("file", help="path to a JSON report produced by 'indexa audit --format json'")
    report.add_argument("--format", choices=("text", "markdown"), default="text")
    report.add_argument("-o", "--output", help="write to this file instead of stdout")
    report.add_argument("--no-color", action="store_true")

    config = sub.add_parser("config", help="show the effective configuration")
    config.add_argument("--config", help="config file to load")

    ui = sub.add_parser("ui", help="open the Indexa app in your browser (the default when no command is given)")
    _add_ui_flags(ui)

    connect = sub.add_parser("connect", help="connect an AI provider or PageSpeed Insights")
    connect.add_argument("provider", nargs="?", help=f"one of: {', '.join(_provider_ids())}")
    connect.add_argument(
        "--sign-in",
        action="store_true",
        help="sign in instead of pasting a key (Anthropic: uses `ant auth login`; OpenRouter: browser sign-in)",
    )
    connect.add_argument("--no-verify", action="store_true", help="store the key without checking it first")

    disconnect = sub.add_parser("disconnect", help="forget a stored key or sign-in")
    disconnect.add_argument("provider", help=f"one of: {', '.join(_provider_ids())}")

    sub.add_parser("connections", help="show which AI providers and services are connected")

    link_cmd = sub.add_parser(
        "link", help="let an AI coding app (Claude Code, Codex, Cursor, Gemini CLI) use Indexa's checks"
    )
    link_cmd.add_argument("app", nargs="?", help=f"one of: {', '.join(_app_ids())}; omit to see what's linked")
    link_cmd.add_argument("--allow-private", action="store_true", help="let the app check localhost and private networks")
    link_cmd.add_argument("--print", action="store_true", help="only show how to link by hand")

    unlink_cmd = sub.add_parser("unlink", help="remove Indexa from an AI coding app")
    unlink_cmd.add_argument("app", help=f"one of: {', '.join(_app_ids())}")

    mcp_cmd = sub.add_parser("mcp", help="run Indexa's MCP server on stdin/stdout (started by linked apps)")
    mcp_cmd.add_argument("--allow-private", action="store_true", help="allow checking localhost and private networks")

    from indexa.visibility import commands as visibility_commands

    visibility_commands.add_parser(sub)
    from indexa.skills import commands as skills_commands

    skills_commands.add_parser(sub)
    from indexa.experiments import commands as experiment_commands

    experiment_commands.add_parser(sub)
    return parser


def _app_ids() -> list[str]:
    from indexa.ai.links import APPS

    return list(APPS)


def _add_ui_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--port", type=int, help="port on 127.0.0.1 (default: first free from 8484)")
    parser.add_argument("--no-browser", action="store_true", help="don't open a browser window")
    parser.add_argument(
        "--allow-private",
        action="store_true",
        help="allow checking localhost and private-network sites, e.g. your development server",
    )


def _provider_ids() -> list[str]:
    from indexa.ai.providers import PROVIDERS

    return list(PROVIDERS)


def _use_utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _err(message: str) -> None:
    print(f"indexa: {message}", file=sys.stderr)


def _write(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def _apply_flags(settings: Settings, args: argparse.Namespace) -> None:
    audit = settings.audit
    for name in ("max_pages", "max_depth", "concurrency", "timeout", "fail_on"):
        value = getattr(args, name)
        if value is not None:
            setattr(audit, name, value)
    if args.ignore_robots:
        audit.respect_robots = False
    if args.no_sitemaps:
        audit.use_sitemaps = False
    if args.pagespeed:
        settings.pagespeed.enabled = True
        settings.pagespeed.strategy = args.pagespeed
    validate(settings)


def _progress(quiet: bool):
    if quiet or not sys.stderr.isatty():
        return None

    def report(count: int, url: str) -> None:
        line = f"Crawling: {count} URLs fetched, last {url}"
        sys.stderr.write("\r" + line[:110].ljust(110))
        sys.stderr.flush()

    return report


def cmd_audit(args: argparse.Namespace) -> int:
    from indexa.api import audit
    from indexa.crawler.crawler import CrawlError, CrawlLimits
    from indexa.net.safety import InvalidURLError, SafetyPolicy, UnsafeTargetError
    from indexa.report.render import color_enabled, to_markdown, to_text

    try:
        settings = load_settings(args.config)
        _apply_flags(settings, args)
    except ConfigError as exc:
        _err(str(exc))
        return EXIT_USAGE

    fmt = args.format or _EXTENSION_FORMATS.get(Path(args.output).suffix.lower() if args.output else "", "text")
    conf = settings.audit
    limits = CrawlLimits(
        max_pages=conf.max_pages,
        max_depth=conf.max_depth,
        concurrency=conf.concurrency,
        timeout=float(conf.timeout),
        respect_robots=conf.respect_robots,
        use_sitemaps=conf.use_sitemaps,
        user_agent=conf.user_agent,
    )
    policy = SafetyPolicy(allow_private=args.allow_private, allowed_ports=frozenset(conf.allowed_ports))
    strategies = settings.pagespeed_strategies()
    progress = _progress(args.quiet)

    if not args.quiet and strategies:
        print("Running PageSpeed Insights (this sends the start URL to Google and takes up to a minute)...", file=sys.stderr)
    try:
        report = audit(
            args.url,
            limits=limits,
            policy=policy,
            pagespeed=strategies,
            pagespeed_api_key=settings.pagespeed_api_key,
            interface="cli",
            progress=progress,
        )
    except (InvalidURLError, UnsafeTargetError) as exc:
        _err(f"cannot audit {args.url}: {exc}")
        if isinstance(exc, UnsafeTargetError) and not args.allow_private:
            _err("to audit a local development server, add --allow-private")
        return EXIT_USAGE
    except CrawlError as exc:
        _err(str(exc))
        return EXIT_UNREACHABLE
    except KeyboardInterrupt:
        _err("interrupted")
        return 130
    finally:
        if progress:
            sys.stderr.write("\r" + " " * 110 + "\r")

    if fmt == "json":
        text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    elif fmt == "markdown":
        text = to_markdown(report)
    else:
        text = to_text(report, color=not args.no_color and not args.output and color_enabled())
    _write(text, args.output)
    if args.output and not args.quiet:
        counts = report["summary"]["findings"]
        print(
            f"Wrote {fmt} report to {args.output}: {counts['error']} errors, {counts['warning']} warnings, "
            f"{counts['notice']} notices.",
            file=sys.stderr,
        )
    return exit_code(report, conf.fail_on)


def exit_code(report: dict, fail_on: str) -> int:
    if fail_on == "never":
        return EXIT_OK
    order = ("notice", "warning", "error")
    threshold = order.index(fail_on)
    counts = report["summary"]["findings"]
    return EXIT_FINDINGS if any(counts[s] for s in order[threshold:]) else EXIT_OK


def cmd_rules(args: argparse.Namespace) -> int:
    from indexa.audit.models import CATEGORIES
    from indexa.audit.registry import all_rules

    rules = all_rules()
    if args.format == "json":
        payload = [
            {
                "id": r.id,
                "title": r.title,
                "category": r.category,
                "severity": r.severity.value,
                "description": r.description,
                "recommendation": r.recommendation,
                "references": list(r.references),
                "requires": r.requires,
            }
            for r in rules
        ]
        _write(json.dumps(payload, indent=2) + "\n", None)
    elif args.format == "markdown":
        lines = [
            "# Audit rules",
            "",
            "Generated by `indexa rules --format markdown`. Rule IDs are stable and never reused.",
            "Severity is the default; a few rules raise or lower it for specific cases (noted in the description).",
        ]
        current = None
        for r in rules:
            if r.category != current:
                current = r.category
                lines += ["", f"## {CATEGORIES[current]}"]
            lines += ["", f"### `{r.id}`: {r.title}", "", f"**Default severity:** {r.severity.value}"]
            if r.requires:
                lines += ["", f"**Runs only with:** `--{r.requires}`"]
            lines += ["", r.description, "", f"**Suggested fix:** {r.recommendation}"]
            if r.references:
                lines += ["", "References: " + ", ".join(f"<{ref}>" for ref in r.references)]
        _write("\n".join(lines) + "\n", None)
    else:
        for r in rules:
            print(f"{r.id:<42} {r.severity.value:<8} {r.title}")
        print(f"\n{len(rules)} rules. Use --format markdown for descriptions.")
    return EXIT_OK


def cmd_report(args: argparse.Namespace) -> int:
    from indexa.report.render import color_enabled, to_markdown, to_text

    try:
        report = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _err(f"cannot read {args.file}: {exc}")
        return EXIT_USAGE
    if report.get("report_type") != "website-audit" or not str(report.get("schema_version", "")).startswith("1."):
        _err(f"{args.file} is not a version 1 website-audit report")
        return EXIT_USAGE
    if args.format == "markdown":
        text = to_markdown(report)
    else:
        text = to_text(report, color=not args.no_color and not args.output and color_enabled())
    _write(text, args.output)
    return EXIT_OK


def cmd_config(args: argparse.Namespace) -> int:
    try:
        settings = load_settings(args.config)
    except ConfigError as exc:
        _err(str(exc))
        return EXIT_USAGE
    print(json.dumps(settings.to_display(), indent=2))
    return EXIT_OK


def cmd_ui(args: argparse.Namespace) -> int:
    from indexa.server.launch import PortUnavailableError, run

    try:
        run(port=args.port, open_browser=not args.no_browser, allow_private=args.allow_private)
    except PortUnavailableError as exc:
        _err(str(exc))
        return EXIT_USAGE
    except KeyboardInterrupt:
        pass
    return EXIT_OK


def cmd_connections(args: argparse.Namespace) -> int:
    from indexa.ai import credentials
    from indexa.ai.providers import PROVIDERS
    from indexa.ai.verify import check

    for provider in PROVIDERS.values():
        if provider.needs_key:
            credential = credentials.get(provider.id)
            mark, detail = ("✓" if credential.connected else "·"), credential.describe()
        else:
            result = asyncio.run(check(provider.id, None))
            mark, detail = ("✓" if result.ok else "·"), result.message
        print(f" {mark} {provider.name:<28} {detail}")
    print("\nConnect one with `indexa connect <provider>`, or open Settings in the app.")
    return EXIT_OK


def _choose(prompt: str, options: list[str]) -> int | None:
    for number, option in enumerate(options, 1):
        print(f"  {number}. {option}")
    try:
        answer = input(f"{prompt} [1-{len(options)}]: ").strip()
    except EOFError:
        return None
    return int(answer) - 1 if answer.isdigit() and 1 <= int(answer) <= len(options) else None


def cmd_connect(args: argparse.Namespace) -> int:
    from indexa.ai import credentials
    from indexa.ai.providers import PROVIDERS
    from indexa.ai.verify import check

    provider_id = args.provider
    if provider_id is None:
        providers = list(PROVIDERS.values())
        choice = _choose("Connect which provider?", [f"{p.name}: {p.note}" for p in providers])
        if choice is None:
            _err("no provider chosen")
            return EXIT_USAGE
        provider_id = providers[choice].id
    if provider_id not in PROVIDERS:
        _err(f"unknown provider {provider_id!r} (choose from {', '.join(PROVIDERS)})")
        return EXIT_USAGE
    provider = PROVIDERS[provider_id]

    if not provider.needs_key:
        result = asyncio.run(check(provider_id, None))
        print(result.message)
        return EXIT_OK if result.ok else EXIT_UNREACHABLE

    sign_in = args.sign_in
    if provider.sign_in and not sign_in:
        how = "Sign in with the Anthropic CLI (ant auth login)" if provider.sign_in == "ant" else "Sign in with your browser"
        choice = _choose(f"How do you want to connect {provider.name}?", [how, "Paste an API key"])
        if choice is None:
            _err("no option chosen")
            return EXIT_USAGE
        sign_in = choice == 0
    elif sign_in and not provider.sign_in:
        _err(f"{provider.name} has no sign-in; paste a key instead")
        return EXIT_USAGE

    try:
        if sign_in and provider.sign_in == "ant":
            return _connect_ant(provider_id)
        if sign_in and provider.sign_in == "openrouter":
            return _connect_openrouter()
        print(f"Create a key at {provider.key_url}")
        key = getpass.getpass(f"Paste your {provider.name} key (it won't be shown): ").strip()
        if not key:
            _err("no key entered")
            return EXIT_USAGE
        if not args.no_verify:
            result = asyncio.run(check(provider_id, key))
            if not result.ok:
                _err(result.message)
                return EXIT_USAGE
        credentials.store_key(provider_id, key)
    except credentials.CredentialStoreError as exc:
        _err(str(exc))
        return EXIT_USAGE
    except (KeyboardInterrupt, EOFError):
        _err("cancelled")
        return 130
    print(f"Connected {provider.name}. The key is stored in {credentials.store_name()}.")
    return EXIT_OK


def _connect_ant(provider_id: str) -> int:
    from indexa.ai import credentials
    from indexa.ai.verify import check

    print("Indexa uses the sign-in from Anthropic's `ant` command-line tool. If you haven't yet, run:")
    print("    ant auth login")
    print("It signs you in to the Claude Console in your browser; API usage is billed to that organization.")
    input("Press Enter when you're signed in... ")
    result = asyncio.run(check(provider_id, None))
    if not result.ok:
        _err(result.message)
        return EXIT_USAGE
    credentials.use_sign_in(provider_id)
    print(f"Connected Anthropic using your `ant` sign-in. {result.message}")
    return EXIT_OK


def _connect_openrouter() -> int:
    """Browser sign-in with a one-off callback server on localhost."""
    import threading
    import webbrowser
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import parse_qs, urlparse

    from indexa.ai import credentials
    from indexa.ai.openrouter import OpenRouterError, PendingFlows, exchange

    flows = PendingFlows()
    flow = flows.start()
    received: dict[str, str | None] = {}
    done = threading.Event()

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (http.server API)
            query = parse_qs(urlparse(self.path).query)
            if urlparse(self.path).path != "/callback":
                self.send_error(404)
                return
            received["code"] = (query.get("code") or [None])[0]
            received["state"] = (query.get("state") or [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<p style='font-family:system-ui'>You can close this tab and return to the terminal.</p>")
            done.set()

        def log_message(self, *args):  # keep the terminal quiet
            pass

    server = HTTPServer(("127.0.0.1", 0), Callback)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = flow.authorize_url(f"http://localhost:{port}/callback")
    print("Opening OpenRouter in your browser. If nothing opens, visit:")
    print(f"    {url}")
    webbrowser.open(url)
    try:
        if not done.wait(timeout=600):
            _err("timed out waiting for the browser sign-in")
            return EXIT_USAGE
    finally:
        server.shutdown()
    try:
        if not received.get("code"):
            raise OpenRouterError("OpenRouter didn't return a sign-in code (was access denied?).")
        finished = flows.finish(received.get("state"))
        key = asyncio.run(exchange(received["code"], finished))
        credentials.store_key("openrouter", key)
    except OpenRouterError as exc:
        _err(str(exc))
        return EXIT_USAGE
    print(f"Connected OpenRouter. The key is stored in {credentials.store_name()}.")
    return EXIT_OK


def cmd_link(args: argparse.Namespace) -> int:
    from indexa.ai import links

    if args.app is None:
        for app_id, app in links.APPS.items():
            status = links.link_status(app_id)
            state = "linked" if status["linked"] else ("not linked" if status["installed"] else "not installed")
            print(f" {'✓' if status['linked'] else '·'} {app.name:<12} {state}")
        print("\nLink one with `indexa link <app>`: " + ", ".join(links.APPS))
        print("Its AI can then run Indexa's checks, under your own plan with that app.")
        return EXIT_OK
    if args.app not in links.APPS:
        _err(f"unknown app {args.app!r} (choose from {', '.join(links.APPS)})")
        return EXIT_USAGE
    if args.print:
        print(links.manual_steps(args.app, allow_private=args.allow_private))
        return EXIT_OK
    try:
        print(links.link(args.app, allow_private=args.allow_private))
    except links.LinkError as exc:
        _err(str(exc))
        return EXIT_USAGE
    return EXIT_OK


def cmd_unlink(args: argparse.Namespace) -> int:
    from indexa.ai import links

    try:
        print(links.unlink(args.app))
    except links.LinkError as exc:
        _err(str(exc))
        return EXIT_USAGE
    return EXIT_OK


def cmd_mcp(args: argparse.Namespace) -> int:
    from indexa.mcp_server import run

    try:
        run(allow_private=args.allow_private)
    except KeyboardInterrupt:
        pass
    return EXIT_OK


def cmd_disconnect(args: argparse.Namespace) -> int:
    from indexa.ai import credentials
    from indexa.ai.providers import PROVIDERS

    if args.provider not in PROVIDERS:
        _err(f"unknown provider {args.provider!r} (choose from {', '.join(PROVIDERS)})")
        return EXIT_USAGE
    try:
        removed = credentials.delete(args.provider)
    except credentials.CredentialStoreError as exc:
        _err(str(exc))
        return EXIT_USAGE
    name = PROVIDERS[args.provider].name
    remaining = credentials.get(args.provider)
    print(f"Disconnected {name}." if removed else f"{name} had no stored key or sign-in.")
    if remaining.connected:
        print(f"It is still connected {remaining.describe()}; remove that variable to disconnect it fully.")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    _use_utf8_streams()
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        return cmd_ui(args)
    if args.command == "audit":
        return cmd_audit(args)
    if args.command == "rules":
        return cmd_rules(args)
    if args.command == "report":
        return cmd_report(args)
    if args.command == "config":
        return cmd_config(args)
    if args.command == "ui":
        return cmd_ui(args)
    if args.command == "connect":
        return cmd_connect(args)
    if args.command == "disconnect":
        return cmd_disconnect(args)
    if args.command == "connections":
        return cmd_connections(args)
    if args.command == "link":
        return cmd_link(args)
    if args.command == "unlink":
        return cmd_unlink(args)
    if args.command == "mcp":
        return cmd_mcp(args)
    if args.command == "visibility":
        from indexa.visibility import commands as visibility_commands

        return visibility_commands.main(args)
    if args.command in ("skills", "fix"):
        from indexa.skills import commands as skills_commands

        return skills_commands.main(args)
    if args.command == "experiment":
        from indexa.experiments import commands as experiment_commands

        return experiment_commands.main(args)
    parser.print_help()
    return EXIT_USAGE
