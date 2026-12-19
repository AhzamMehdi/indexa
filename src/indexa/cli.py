"""Command-line interface.

Exit codes (stable, for CI):
  0  audit completed; no finding at or above --fail-on
  1  audit completed; at least one finding at or above --fail-on
  2  usage or configuration error, invalid URL, or unsafe target
  3  the site could not be audited (start URL unreachable)
"""

from __future__ import annotations

import argparse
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
        description="Open-source toolkit for search and AI discoverability.",
    )
    parser.add_argument("--version", action="version", version=f"indexa {__version__}")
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

    serve = sub.add_parser("serve", help="run the HTTP API used by the web interface (needs indexa[web])")
    serve.add_argument("--host", default="127.0.0.1", help="interface to bind (default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true", help="restart on code changes (development)")
    return parser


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


def cmd_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:
        _err("the API server needs extra packages: pip install 'indexa[web]'")
        return EXIT_USAGE
    uvicorn.run("indexa.server.app:create_app", factory=True, host=args.host, port=args.port, reload=args.reload)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    _use_utf8_streams()
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "audit":
        return cmd_audit(args)
    if args.command == "rules":
        return cmd_rules(args)
    if args.command == "report":
        return cmd_report(args)
    if args.command == "config":
        return cmd_config(args)
    if args.command == "serve":
        return cmd_serve(args)
    parser.print_help()
    return EXIT_USAGE
