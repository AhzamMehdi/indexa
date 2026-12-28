"""``indexa visibility``: measure how AI assistants mention and cite a brand."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_USAGE, EXIT_FAILED = 0, 2, 3
FORMATS = ("text", "json", "markdown")


def add_parser(sub: argparse._SubParsersAction) -> None:
    vis = sub.add_parser("visibility", help="measure how AI assistants mention and cite a brand, using your connected AI")
    actions = vis.add_subparsers(dest="visibility_command", metavar="<action>")

    packs = actions.add_parser("packs", help="list the built-in prompt packs, or show one")
    packs.add_argument("pack", nargs="?", help="a pack ID or YAML file to show")

    actions.add_parser("engines", help="show which AI engines can be asked, and their prices")

    run = actions.add_parser(
        "run",
        help="ask AI engines a prompt pack and measure the answers",
        description="Ask each engine each prompt several times, store every answer, and report how often the brand "
        "is mentioned and its site cited. Shows the estimated cost and asks before sending anything.",
    )
    _add_brand_and_prompts(run)
    _add_engines(run)
    cost = run.add_argument_group("cost")
    cost.add_argument("--budget", type=float, help="stop once this many US dollars are spent (default: twice the estimate)")
    cost.add_argument("--no-budget", action="store_true", help="don't stop on spending")
    cost.add_argument("--estimate", action="store_true", help="only show the estimated cost")
    cost.add_argument("-y", "--yes", action="store_true", help="don't ask before spending (for scripts)")
    output = run.add_argument_group("output")
    output.add_argument("--format", choices=FORMATS, default="text")
    output.add_argument("-o", "--output", help="write the report to a file")
    output.add_argument("-q", "--quiet", action="store_true", help="no progress lines")

    paste = actions.add_parser(
        "paste",
        help="measure the AI apps themselves: write the questions to a file, then paste in their answers",
        description="Paste mode, for the apps people use (ChatGPT, Perplexity, Gemini...), which can't be measured "
        "automatically. Writes a Markdown file with every question. Ask each one in the app, paste the answer into "
        "the file, then run `indexa visibility import FILE`. Free: nothing is sent anywhere.",
    )
    _add_brand_and_prompts(paste)
    asking = paste.add_argument_group("apps")
    asking.add_argument("--app", action="append", default=[], required=True, metavar="APP", help="the app to ask (repeatable): " + ", ".join(_app_ids()))
    asking.add_argument("--samples", type=int, default=1, help="answers per question and app, each in a new chat (1-10, default 1)")
    paste.add_argument("-o", "--output", help="the file to write (default: indexa-answers-<run id>.md)")

    imp = actions.add_parser("import", help="read a filled-in answers file from `indexa visibility paste` and report")
    imp.add_argument("file")
    imp.add_argument("--keep-open", action="store_true", help="don't finish the run, so more answers can be added")
    imp.add_argument("--format", choices=FORMATS, default="text")
    imp.add_argument("-o", "--output", help="write the report to a file")

    sched = actions.add_parser("schedule", help="repeat a run every week, 2 weeks or month, within a spending limit")
    sched_actions = sched.add_subparsers(dest="schedule_command", metavar="<action>")
    sched_actions.add_parser("list", help="show schedules, their next runs and this month's spending")
    add = sched_actions.add_parser(
        "add",
        help="save a run to repeat (shows the estimated cost and asks first)",
        description="Save a run to repeat. Each run stops at --limit; before each one the cost is estimated again, and "
        "if it's over the limit, or an engine isn't connected, that run is skipped. The first run happens at the next "
        "check: within the hour with background runs on, otherwise when Indexa is next open.",
    )
    _add_brand_and_prompts(add)
    _add_engines(add)
    repeat = add.add_argument_group("schedule")
    repeat.add_argument("--every", choices=("week", "2weeks", "month"), required=True)
    repeat.add_argument("--limit", type=float, help="most to spend on each run, in US dollars (default: twice the estimate)")
    repeat.add_argument("-y", "--yes", action="store_true", help="don't ask before saving (for scripts)")
    for name, about in (("pause", "stop a schedule running until resumed"), ("resume", "turn a paused schedule back on"), ("remove", "delete a schedule (its runs stay)")):
        sched_actions.add_parser(name, help=about).add_argument("schedule_id")
    limit = sched_actions.add_parser("limit", help="cap what all scheduled runs spend in a calendar month")
    limit.add_argument("amount", help="US dollars, or none")
    due = sched_actions.add_parser("run-due", help="run every schedule that's due now (what the hourly background check runs)")
    due.add_argument("--quiet", action="store_true", help="no output; results go to the schedule log")
    due.add_argument("--home", help=argparse.SUPPRESS)
    background = sched_actions.add_parser("background", help="turn the hourly background check on or off")
    background.add_argument("state", nargs="?", choices=("on", "off", "status"), default="status")

    actions.add_parser("runs", help="list saved runs")

    compare = actions.add_parser("compare", help="what changed between two saved runs, on the questions both asked")
    compare.add_argument("before", help="the earlier run's ID")
    compare.add_argument("after", help="the later run's ID")
    compare.add_argument("--brand", metavar="FILE", help="match with this brand profile (default: the later run's)")
    compare.add_argument("--format", choices=FORMATS, default="text")
    compare.add_argument("-o", "--output")

    trend = actions.add_parser("trend", help="every saved run for a brand, with its headline rates")
    trend.add_argument("brand_name")
    trend.add_argument("--format", choices=("text", "json"), default="text")

    report = actions.add_parser("report", help="show a saved run's report")
    report.add_argument("run_id")
    report.add_argument("--brand", metavar="FILE", help="re-analyse with this brand profile (e.g. after adding an alias)")
    report.add_argument("--format", choices=FORMATS, default="markdown")
    report.add_argument("-o", "--output")


def _app_ids() -> list[str]:
    from indexa.visibility.manual import APPS

    return list(APPS)


def _add_brand_and_prompts(parser: argparse.ArgumentParser) -> None:
    brand = parser.add_argument_group("brand")
    brand.add_argument("--brand", metavar="FILE", help="brand profile (YAML or JSON: brand_name, website, aliases, competitors...)")
    brand.add_argument("--brand-name", help="the brand's name (default: from --site)")
    brand.add_argument("--site", help="the brand's website, e.g. example.com")
    brand.add_argument("--alias", action="append", default=[], help="another name the brand goes by (repeatable)")
    brand.add_argument("--competitor", action="append", default=[], metavar="NAME[=SITE]", help="a competitor to track (repeatable)")
    prompts = parser.add_argument_group("prompts")
    prompts.add_argument("--pack", help="built-in pack ID or YAML file (see `indexa visibility packs`)")
    prompts.add_argument("--prompt", action="append", default=[], help="a prompt of your own instead of a pack (repeatable)")
    prompts.add_argument("--var", action="append", default=[], metavar="NAME=VALUE", help="fill a pack variable; NAME@hi=... for one language")
    prompts.add_argument("--language", action="append", default=[], help="only ask prompts in this language (repeatable)")


def _add_engines(parser: argparse.ArgumentParser) -> None:
    engines = parser.add_argument_group("engines")
    engines.add_argument(
        "--engine",
        action="append",
        default=[],
        metavar="PROVIDER[:MODEL]",
        help="e.g. anthropic, openai:gpt-6.3-astra, openrouter:perplexity/sonar, ollama:llama3.2 (default: every connected provider with web search)",
    )
    engines.add_argument("--samples", type=int, default=3, help="answers per prompt and engine (1-10, default 3)")
    engines.add_argument("--country", help="two-letter country code to localise web search, e.g. IN")
    engines.add_argument("--city", help="city to localise web search")


def _err(message: str) -> None:
    print(f"indexa: {message}", file=sys.stderr)


def _write(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
        print(f"Wrote {output}", file=sys.stderr)
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


def main(args: argparse.Namespace) -> int:
    action = getattr(args, "visibility_command", None)
    handlers = {
        "packs": _packs,
        "engines": _engines,
        "run": _run,
        "paste": _paste,
        "schedule": _schedule,
        "import": _import,
        "runs": _runs,
        "report": _report,
        "compare": _compare,
        "trend": _trend,
    }
    if action not in handlers:
        print("usage: indexa visibility {" + ",".join(handlers) + "} ...  (indexa visibility run --help)", file=sys.stderr)
        return EXIT_USAGE
    return handlers[action](args)


def _packs(args: argparse.Namespace) -> int:
    from indexa.visibility.packs import PackError, builtin_packs, find_pack, language_name

    if args.pack:
        try:
            pack = find_pack(args.pack)
        except PackError as exc:
            _err(str(exc))
            return EXIT_USAGE
        print(f"{pack.name} ({pack.id}, v{pack.version}, {pack.license or 'no licence given'})")
        if pack.description:
            print(pack.description)
        if pack.review_status == "draft":
            print("Translations are drafts that still need a fluent speaker's review.")
        if pack.variables:
            print("\nVariables (--var NAME=VALUE):")
            for name, about in pack.variables.items():
                print(f"  {name}: {about}")
        print()
        for intent in pack.intents:
            print(intent)
            for p in pack.prompts:
                if p.intent == intent:
                    print(f"  [{language_name(p.language)}] {p.text}")
        return EXIT_OK
    for pack in builtin_packs():
        languages = ", ".join(language_name(lang) for lang in (pack.languages or sorted({p.language for p in pack.prompts})))
        print(f"{pack.id:<24} {pack.name}")
        print(f"{'':<24} {len(pack.intents)} questions · {languages} · needs: {', '.join(pack.variables) or 'nothing'}")
    print("\nShow one with `indexa visibility packs <id>`; use your own YAML file with --pack path/to/pack.yaml.")
    return EXIT_OK


def _engines(args: argparse.Namespace) -> int:
    from indexa.ai import credentials
    from indexa.visibility import costs
    from indexa.visibility.engines import ENGINES, ollama_models

    for provider in ENGINES:
        info = costs.provider_info(provider)
        if provider == "ollama":
            models = asyncio.run(ollama_models())
            state = "not running" if models is None else (f"{len(models)} models: {', '.join(models[:6])}" if models else "running, no models")
            print(f"{info['label']:<22} {state} · no web search: answers come only from the model's training")
            continue
        connection = credentials.get(provider)
        state = "connected" if connection.connected else "not connected"
        print(f"{info['label']:<22} {state} · default model {info['default_model']}")
        for model, price in info["models"].items():
            search = price.get("search", info["search"])
            print(f"{'':<23}{model:<28} ${price['input']:g} in / ${price['output']:g} out per 1M tokens, ${search:g} per search")
    print(f"\nPrices checked {costs.pricing()['checked']}; see src/indexa/visibility/pricing.json for sources.")
    print("Choose engines with --engine, e.g. --engine anthropic --engine openrouter:perplexity/sonar")
    return EXIT_OK


def _profile(args: argparse.Namespace):
    from indexa.visibility.brand import BrandError, domain_of, load_profile, parse_profile

    data: dict[str, Any] = load_profile(args.brand).to_dict() if args.brand else {}
    if args.brand_name:
        data["brand_name"] = args.brand_name
    if args.site:
        data["website"] = args.site
    if not data.get("brand_name") and data.get("website"):
        label = domain_of(data["website"]).split(".")[0]
        if label:
            data["brand_name"] = label
            print(f"Using \"{label}\" as the brand name (set --brand-name to change it).", file=sys.stderr)
    data["aliases"] = [*data.get("aliases", []), *args.alias]
    competitors = list(data.get("competitors", []))
    for item in args.competitor:
        name, _, site = item.partition("=")
        competitors.append({"name": name.strip(), "website": site.strip()})
    data["competitors"] = competitors
    try:
        return parse_profile(data)
    except BrandError as exc:
        raise BrandError(f"{exc} (give --brand-name or --site, or a --brand file)") from None


def _variables(pairs: list[str]) -> dict[str, str]:
    out = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        if not sep or not name.strip():
            raise ValueError(f"--var needs NAME=VALUE, got {pair!r}")
        out[name.strip()] = value.strip()
    return out


def _print_estimate(estimate: dict[str, Any], budget: float | None) -> None:
    print(
        f"\nAbout to ask {len(estimate['engines'])} engine{'s' if len(estimate['engines']) != 1 else ''} "
        f"{estimate['prompts']} prompts × {estimate['samples']} samples = {estimate['answers']} answers.",
        file=sys.stderr,
    )
    for row in estimate["engines"]:
        print(
            f"  {row['label']:<44} {row['answers']:>4} answers  ~${row['per_answer_usd']:.3f} each  ~${row['total_usd']:.2f}"
            f"  ({row['basis']})",
            file=sys.stderr,
        )
    for warning in estimate["warnings"]:
        print(f"  Note: {warning}", file=sys.stderr)
    print(
        f"Estimated total: ~${estimate['total_usd']:.2f} (prices checked {estimate['prices_checked']}). "
        "Actual cost depends on how much each engine searches and writes.",
        file=sys.stderr,
    )
    if budget is not None:
        print(f"It stops sending new questions once ${budget:.2f} is spent.", file=sys.stderr)


def _run(args: argparse.Namespace) -> int:
    from indexa.visibility import analysis, report, runner, store
    from indexa.visibility.brand import BrandError
    from indexa.visibility.engines import Location
    from indexa.visibility.packs import PackError

    try:
        profile = _profile(args)
        pack = _pack_from_args(args)
        engines = [runner.parse_engine(e) for e in args.engine] if args.engine else runner.connected_engines()
        location = Location(country=args.country or "", city=args.city or "") if (args.country or args.city) else None
        plan = runner.make_plan(
            profile, pack, engines, samples=args.samples, variables=_variables(args.var), languages=args.language or None, location=location
        )
    except (BrandError, PackError, ValueError) as exc:
        _err(str(exc))
        return EXIT_USAGE
    problems = runner.check_engines(plan)
    if problems and not args.estimate:
        for problem in problems:
            _err(problem)
        return EXIT_USAGE

    estimate = asyncio.run(runner.estimate(plan))
    if args.no_budget:
        budget = None
    elif args.budget is not None:
        if args.budget <= 0:
            _err("--budget must be more than 0 (or use --no-budget)")
            return EXIT_USAGE
        budget = args.budget
    else:
        budget = round(estimate["total_usd"] * 2, 2) if estimate["total_usd"] > 0 else None
    _print_estimate(estimate, budget)
    if args.estimate:
        for problem in problems:
            print(f"  Before running: {problem}", file=sys.stderr)
        return EXIT_OK
    if not args.yes:
        if not sys.stdin.isatty():
            _err("add --yes to accept the estimated cost when not running in a terminal")
            return EXIT_USAGE
        if input("Continue? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing was sent.", file=sys.stderr)
            return EXIT_OK

    run = runner.new_run(plan, estimate, budget)
    built = {spec.id: runner.build_engine(spec) for spec in plan.engines}
    labels = {spec.id: spec.label for spec in plan.engines}

    def progress(state: dict[str, Any], sample: dict[str, Any]) -> None:
        if args.quiet:
            return
        if sample["outcome"] == "error":
            status = f"error: {sample.get('error', '')}"
        elif sample["outcome"] in analysis.ANSWERED:
            found = analysis.analyse(sample, profile)
            status = ", ".join(
                [("mentioned" if found["mentioned"] else "not mentioned")] + (["site cited"] if found["cited"] else [])
            )
        else:
            status = sample["outcome"]
        print(
            f"[{state['done']}/{state['planned']}] {labels[sample['engine']]} · {sample['intent']} ({sample['language']}) "
            f"#{sample['sample']}: {status}",
            file=sys.stderr,
        )

    print(f"Run {run['id']} started. Press Ctrl+C to stop; answers so far are kept.", file=sys.stderr)
    try:
        run = asyncio.run(runner.execute(plan, run, built, on_sample=progress))
    except KeyboardInterrupt:
        run = store.load_run(run["id"])
        run.update(status="stopped", stop_reason="cancelled", finished_at=store.now())
        store.save_run(run)
        print("\nStopped.", file=sys.stderr)
    for engine_id, message in run.get("engine_errors", {}).items():
        _err(f"{labels.get(engine_id, engine_id)} stopped: {message}")
    if run.get("stop_reason") == "budget":
        _err(f"stopped at the ${budget:.2f} budget")

    result = analysis.build_report(run, store.load_samples(run["id"]), profile)
    if args.format == "json":
        _write(json.dumps(result, ensure_ascii=False, indent=2), args.output)
    elif args.format == "markdown":
        _write(report.to_markdown(result), args.output)
    else:
        _write(report.summary_text(result), args.output)
    print(f"Saved as run {run['id']}. Full report: indexa visibility report {run['id']}", file=sys.stderr)
    return EXIT_FAILED if run["status"] == "failed" else EXIT_OK


def _runs(args: argparse.Namespace) -> int:
    from indexa.visibility import store

    runs = store.list_runs()
    if not runs:
        print("No runs yet. Start one with `indexa visibility run`.")
        return EXIT_OK
    for r in runs:
        if r.get("mode") == "manual":
            spent = f"pasted {r.get('done') or 0}/{r.get('planned') or 0}"
        else:
            spent = f"${r['spent_usd']:.2f}" if isinstance(r.get("spent_usd"), (int, float)) else "–"
        scheduled = f"  ({r['schedule_id']})" if r.get("schedule_id") else ""
        print(f"{r['id']}  {r['status']:<9} {r['brand'] or '?':<20} {r['pack'] or '':<40} {spent}{scheduled}")
    return EXIT_OK


def _report(args: argparse.Namespace) -> int:
    from indexa.visibility import analysis, report, store
    from indexa.visibility.brand import BrandError, load_profile, parse_profile

    try:
        run = store.load_run(args.run_id)
        profile = load_profile(args.brand) if args.brand else parse_profile(run["brand"])
    except store.RunNotFound:
        _err(f"no saved run {args.run_id!r} (see `indexa visibility runs`)")
        return EXIT_USAGE
    except BrandError as exc:
        _err(str(exc))
        return EXIT_USAGE
    result = analysis.build_report(run, store.load_samples(run["id"]), profile)
    if args.format == "json":
        _write(json.dumps(result, ensure_ascii=False, indent=2), args.output)
    elif args.format == "text":
        _write(report.summary_text(result), args.output)
    else:
        _write(report.to_markdown(result), args.output)
    return EXIT_OK


def _compare(args: argparse.Namespace) -> int:
    from indexa.visibility import compare, report, store
    from indexa.visibility.brand import BrandError, load_profile

    try:
        profile = load_profile(args.brand) if args.brand else None
        result = compare.compare_saved(args.before, args.after, profile)
    except store.RunNotFound as exc:
        _err(f"no saved run {exc.args[0]!r} (see `indexa visibility runs`)")
        return EXIT_USAGE
    except BrandError as exc:
        _err(str(exc))
        return EXIT_USAGE
    if args.format == "json":
        _write(json.dumps(result, ensure_ascii=False, indent=2), args.output)
    elif args.format == "markdown":
        _write(report.compare_to_markdown(result), args.output)
    else:
        _write(report.compare_text(result), args.output)
    return EXIT_OK


def _trend(args: argparse.Namespace) -> int:
    from indexa.visibility import compare, report

    result = compare.trend(args.brand_name)
    _write(json.dumps(result, ensure_ascii=False, indent=2) if args.format == "json" else report.trend_text(result), None)
    return EXIT_OK


def _pack_from_args(args: argparse.Namespace):
    from indexa.visibility.packs import find_pack, inline_pack

    if args.prompt and args.pack:
        raise ValueError("use --pack or --prompt, not both")
    if not args.prompt and not args.pack:
        raise ValueError("choose prompts with --pack (see `indexa visibility packs`) or --prompt")
    return inline_pack(args.prompt) if args.prompt else find_pack(args.pack)


def _paste(args: argparse.Namespace) -> int:
    from indexa.visibility import manual
    from indexa.visibility.brand import BrandError
    from indexa.visibility.packs import PackError

    try:
        profile = _profile(args)
        run = manual.new_run(
            profile, _pack_from_args(args), args.app, samples=args.samples, variables=_variables(args.var), languages=args.language or None
        )
    except (BrandError, PackError, ValueError) as exc:  # VisibilityError is a ValueError
        _err(str(exc))
        return EXIT_USAGE
    path = Path(args.output or f"indexa-answers-{run['id']}.md")
    try:
        path.write_text(manual.to_file(run), encoding="utf-8")
    except OSError as exc:
        _err(f"couldn't write {path}: {exc.strerror or exc}")
        return EXIT_USAGE
    apps = ", ".join(e["label"] for e in run["engines"])
    print(f"Wrote {run['planned']} questions to ask ({apps}) to {path}")
    print(f"Ask each one in the app, paste the answers into the file, then run:\n  indexa visibility import {path}")
    for tip in manual.TIPS:
        print(f"  - {tip}")
    return EXIT_OK


def _import(args: argparse.Namespace) -> int:
    from indexa.visibility import analysis, manual, report, store
    from indexa.visibility.brand import parse_profile

    try:
        content = Path(args.file).read_text(encoding="utf-8")
    except OSError as exc:
        _err(f"couldn't read {args.file}: {exc.strerror or exc}")
        return EXIT_USAGE
    try:
        run, answered = manual.import_file(content, finish_run=not args.keep_open)
    except store.RunNotFound as exc:
        _err(f"the file is for run {exc.args[0]}, which isn't saved on this computer")
        return EXIT_USAGE
    except manual.ManualError as exc:
        _err(str(exc))
        return EXIT_USAGE
    print(f"Saved {answered} of {run['planned']} answers to run {run['id']} ({run['status']}).", file=sys.stderr)
    if not answered:
        _err("no answers in the file yet: paste each answer under its question's Answer: line")
        return EXIT_USAGE
    built = analysis.build_report(run, store.load_samples(run["id"]), parse_profile(run["brand"]))
    if args.format == "json":
        _write(json.dumps(built, ensure_ascii=False, indent=2), args.output)
    elif args.format == "markdown":
        _write(report.to_markdown(built), args.output)
    else:
        _write(report.summary_text(built), args.output)
    return EXIT_OK


# -- schedules ------------------------------------------------------------------------


def _when(iso: str) -> str:
    from datetime import datetime

    return datetime.fromisoformat(iso).astimezone().strftime("%d %b %Y, %H:%M")


def _schedule(args: argparse.Namespace) -> int:
    from indexa.visibility import schedule

    action = args.schedule_command or "list"
    try:
        if action == "list":
            return _schedule_list()
        if action == "add":
            return _schedule_add(args)
        if action == "run-due":
            return _schedule_run_due(args)
        if action == "background":
            if args.state == "on":
                print(schedule.install_background())
            elif args.state == "off":
                print(schedule.uninstall_background())
            else:
                _print_background(schedule.background_status())
            return EXIT_OK
        if action == "limit":
            amount = None if args.amount.strip().lower() in ("none", "off", "0") else float(args.amount)
            schedule.set_monthly_limit(amount)
            print(f"Scheduled runs can spend at most ${amount:.2f} a month." if amount else "No monthly limit for scheduled runs.")
            return EXIT_OK
        item = {"pause": schedule.pause, "resume": schedule.resume}.get(action)
        if item:
            changed = item(args.schedule_id)
            print(f"{changed['id']} {'resumed: next run ' + _when(changed['next_run_at']) if changed['enabled'] else 'paused'}.")
            return EXIT_OK
        if action == "remove":
            schedule.remove(args.schedule_id)
            print(f"Removed {args.schedule_id}. Its runs are still saved.")
            return EXIT_OK
    except (schedule.ScheduleError, ValueError) as exc:
        _err(str(exc))
        return EXIT_USAGE
    return EXIT_USAGE


def _print_background(status: dict[str, Any]) -> None:
    if not status["supported"]:
        print("Background runs aren't supported here; schedules run while Indexa is open.")
    elif status["installed"]:
        print(f"Background runs: on ({status['method']} checks every hour).")
    else:
        print("Background runs: off. Schedules run only while Indexa is open. Turn them on with `indexa visibility schedule background on`.")


def _schedule_list() -> int:
    from indexa.visibility import schedule

    data = schedule.load()
    if not data["schedules"]:
        print("No schedules. Add one with `indexa visibility schedule add ... --every week`, or tick \"Repeat\" when starting a run in the app.")
    for raw in data["schedules"]:
        item = schedule.view(raw)
        state = f"next {_when(item['next_run_at'])}" if item["enabled"] else "paused"
        print(f"{item['id']}  {item['every_label']:<13} up to ${item['cap_usd']:.2f} a run   {state}")
        print(f"    {item['label']}")
        if item["last"]:
            last = item["last"]
            print(f"    last run: {last['run_id']} {last['status']}, ${float(last['spent_usd'] or 0):.2f}")
        latest = item["events"][0] if item["events"] else None
        if latest and latest["kind"] == "skipped":
            print(f"    last check, {_when(latest['at'])}: skipped, {latest['reason']}")
    limit = data.get("monthly_limit_usd")
    print(f"This month, scheduled runs have spent ${schedule.month_spent():.2f}" + (f" of the ${limit:.2f} limit." if limit else " (no monthly limit)."))
    _print_background(schedule.background_status())
    return EXIT_OK


def _schedule_add(args: argparse.Namespace) -> int:
    from indexa.visibility import runner, schedule
    from indexa.visibility.brand import BrandError
    from indexa.visibility.packs import PackError

    try:
        profile = _profile(args)
        _pack_from_args(args)  # checks --pack / --prompt
        pack_ref = args.pack
        if pack_ref and Path(pack_ref).is_file():
            pack_ref = str(Path(pack_ref).resolve())  # the scheduled check may run from another folder
        engines = [runner.parse_engine(e).id for e in args.engine] if args.engine else [e.id for e in runner.connected_engines()]
        stored = {
            "brand": profile.to_dict(),
            "pack": None if args.prompt else pack_ref,
            "prompts": args.prompt or None,
            "variables": _variables(args.var),
            "languages": args.language or None,
            "engines": engines,
            "samples": args.samples,
            "country": args.country,
            "city": args.city,
        }
        plan = schedule.build_plan(stored)
    except (BrandError, PackError, ValueError) as exc:  # ScheduleError and VisibilityError are ValueErrors
        _err(str(exc))
        return EXIT_USAGE
    problems = runner.check_engines(plan)
    if problems:
        for problem in problems:
            _err(problem)
        return EXIT_USAGE
    estimate = asyncio.run(runner.estimate(plan))
    limit = args.limit if args.limit is not None else round(estimate["total_usd"] * 2, 2) or 0.01
    _print_estimate(estimate, limit)
    if limit < estimate["total_usd"]:
        _err(f"--limit ${limit:.2f} is below the estimate, so every run would be skipped; raise it")
        return EXIT_USAGE
    print(f"Repeats {schedule.EVERY[args.every]}; each run stops at ${limit:.2f} and is skipped if its estimate is over that.", file=sys.stderr)
    if not args.yes:
        if not sys.stdin.isatty():
            _err("add --yes to save the schedule when not running in a terminal")
            return EXIT_USAGE
        if input("Save this schedule? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Not saved.", file=sys.stderr)
            return EXIT_OK
    try:
        item = schedule.add(stored, args.every, limit)
    except ValueError as exc:
        _err(str(exc))
        return EXIT_USAGE
    print(f"Saved {item['id']}: {item['label']}, {schedule.EVERY[args.every]}.")
    if schedule.background_status()["installed"]:
        print("The first run happens at the next hourly check.")
    else:
        print("The first run happens when Indexa is next open, or now with `indexa visibility schedule run-due`.")
        print("To run schedules while Indexa is closed: `indexa visibility schedule background on`.")
    return EXIT_OK


def _schedule_run_due(args: argparse.Namespace) -> int:
    import os

    if args.home:
        os.environ["INDEXA_HOME"] = args.home  # the background check carries the home the person installed it from
    from indexa.visibility import schedule

    say = (lambda _line: None) if args.quiet else print
    try:
        results = asyncio.run(schedule.run_due(say=say))
    except Exception as exc:  # nobody may be watching: keep a record
        schedule.log(f"check failed: {type(exc).__name__}: {exc}")
        if not args.quiet:
            _err(f"the check failed: {exc}")
        return EXIT_FAILED
    if not results and not args.quiet:
        print("Nothing is due.")
    return EXIT_OK
