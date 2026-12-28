"""``indexa skills`` and ``indexa fix``: AI skills from the command line.

Every run shows what will be sent and what it can cost, and asks before
sending anything. Results are suggestions to review: nothing is applied to a
site, and code in them is only printed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_PARTIAL, EXIT_USAGE, EXIT_UNREACHABLE = 0, 1, 2, 3
FORMATS = ("markdown", "json")


def add_parser(sub: argparse._SubParsersAction) -> None:
    skills = sub.add_parser("skills", help="run AI skills (fixes, structured data, llms.txt, briefs) on data Indexa gathers")
    actions = skills.add_subparsers(dest="skills_command", metavar="<action>")

    actions.add_parser("list", help="list the built-in skills and your own")
    show = actions.add_parser("show", help="show what a skill needs, sends and returns")
    show.add_argument("skill", help="a skill ID or folder")
    check = actions.add_parser("check", help="check a skill folder (for writing your own)")
    check.add_argument("folder")

    run = actions.add_parser(
        "run",
        help="run one or more skills",
        description="Gather the inputs (crawling the site or reading a saved AI visibility run), show what will be sent "
        "and what it can cost, then send it to your AI provider with no tools or web access. Replies that don't match "
        "the skill's schema, or that cite data that wasn't sent, are rejected.",
    )
    run.add_argument("skill", nargs="+", help="skill IDs or folders (at most 20)")
    _add_common(run)
    run.add_argument("--run", dest="run_id", metavar="RUN", help="an AI visibility run, for skills that read one")
    run.add_argument("--set", dest="fields", action="append", default=[], metavar="NAME=VALUE", help="tell a skill something, e.g. --set stack=WordPress")

    actions.add_parser("results", help="list past skill runs")
    result = actions.add_parser("result", help="show a past skill run")
    result.add_argument("job", help="a run ID from `indexa skills results`")
    result.add_argument("--format", choices=FORMATS, default="markdown")
    result.add_argument("-o", "--output", help="write to a file")

    fix = sub.add_parser(
        "fix",
        help="audit a site and write fixes for what it finds (uses your connected AI; without one, lists the audit's recommendations)",
        description="Crawl and audit a site, then ask your AI provider for specific fixes: steps for your platform, code "
        "to adapt and how to check each one. Nothing is changed on the site. Without a connected AI provider (or with "
        "--no-ai) it lists the audit's standard recommendations instead, at no cost.",
    )
    _add_common(fix, site_positional=True)
    fix.add_argument("--stack", help="what the site is built with, e.g. 'WordPress with Yoast'")
    fix.add_argument("--no-ai", action="store_true", help="only the audit's standard recommendations; nothing is sent to an AI provider")


def _add_common(parser: argparse.ArgumentParser, *, site_positional: bool = False) -> None:
    if site_positional:
        parser.add_argument("site", help="the site to audit, e.g. https://example.com")
    else:
        parser.add_argument("--site", help="the site to crawl and audit, for skills that read one")
    parser.add_argument("--page", help="a page to focus on (it must be among the pages crawled)")
    parser.add_argument("--max-pages", type=int, default=25, help="pages to crawl (default 25)")
    parser.add_argument("--engine", help="provider or provider:model, e.g. anthropic or openai:gpt-6.3-astra (default: the first connected)")
    cost = parser.add_argument_group("cost")
    cost.add_argument("--limit", type=float, help="the most to spend, in US dollars (default: the worst-case estimate)")
    cost.add_argument("--estimate", action="store_true", help="only show what would be sent and what it can cost")
    cost.add_argument("--show-input", action="store_true", help="print exactly what would be sent, then stop")
    cost.add_argument("-y", "--yes", action="store_true", help="don't ask before spending (for scripts)")
    out = parser.add_argument_group("output")
    out.add_argument("--format", choices=FORMATS, default="markdown")
    out.add_argument("-o", "--output", help="write the results to a file")
    parser.add_argument("--allow-private", action="store_true", help="allow checking localhost and private networks")
    parser.add_argument("-q", "--quiet", action="store_true", help="no progress messages")


def _err(message: str) -> None:
    print(f"indexa: {message}", file=sys.stderr)


def _note(message: str, quiet: bool = False) -> None:
    if not quiet:
        print(message, file=sys.stderr)


def _write(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
        print(f"Wrote {output}", file=sys.stderr)
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


def main(args: argparse.Namespace) -> int:
    if args.command == "fix":
        return _fix(args)
    handlers = {"list": _list, "show": _show, "check": _check, "run": _run, "results": _results, "result": _result}
    action = getattr(args, "skills_command", None)
    if action not in handlers:
        print("usage: indexa skills {" + ",".join(handlers) + "} ...  (indexa skills run --help)", file=sys.stderr)
        return EXIT_USAGE
    return handlers[action](args)


# ---------------------------------------------------------------- catalogue


def _list(_args) -> int:
    from indexa.skills.spec import builtin_skills, user_skills, user_skills_dir

    for skill in builtin_skills():
        print(f"{skill.id:<24} {skill.name} (v{skill.version})")
        print(f"{'':<24} {skill.summary}")
    mine, problems = user_skills()
    taken = {s.id for s in builtin_skills()}
    for skill in mine:
        clash = " — not used: a built-in skill has this ID" if skill.id in taken else ""
        print(f"{skill.id:<24} {skill.name} (v{skill.version}, yours){clash}")
        print(f"{'':<24} {skill.summary}")
    for problem in problems:
        _err(f"skipped {problem}")
    print(f"\nShow one with `indexa skills show <id>`. Your own skills go in {user_skills_dir()} (one folder each).")
    return EXIT_OK


def _show(args) -> int:
    from indexa.skills.spec import INPUTS, SkillError, find_skill

    try:
        skill = find_skill(args.skill)
    except SkillError as exc:
        _err(str(exc))
        return EXIT_USAGE
    print(f"{skill.name} ({skill.id}, v{skill.version}, {skill.license}, {skill.source})\n{skill.summary}\n")
    print("Sends to your AI provider:")
    for name in skill.inputs:
        print(f"  - {INPUTS[name]}")
    if skill.fields:
        print("\nYou can tell it (--set NAME=VALUE):")
        for f in skill.fields:
            print(f"  {f.name}{' (required)' if f.required else ''}: {f.label}" + (f". {f.help}" if f.help else ""))
    print(f"\nReplies are capped at {skill.max_output_tokens:,} tokens and must match its JSON schema:")
    print(json.dumps(skill.output_schema, indent=2, ensure_ascii=False))
    return EXIT_OK


def _check(args) -> int:
    from indexa.skills.spec import SkillError, load_skill

    try:
        skill = load_skill(args.folder)
    except SkillError as exc:
        _err(str(exc))
        return EXIT_USAGE
    inputs, fields = len(skill.inputs), len(skill.fields)
    print(f"{skill.id} v{skill.version} is valid: {inputs} input{'s' * (inputs != 1)}, {fields} field{'s' * (fields != 1)}.")
    return EXIT_OK


# ---------------------------------------------------------------- running


def _parse_fields(pairs: list[str]) -> dict[str, str]:
    out = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        if not sep or not name.strip():
            raise ValueError(f"--set needs NAME=VALUE, got {pair!r}")
        out[name.strip()] = value.strip()
    return out


def _fix(args) -> int:
    from indexa.skills.spec import find_skill

    if not args.no_ai and not args.engine:
        from indexa.skills.runner import RunError, choose_engine

        try:
            choose_engine(None)
        except RunError:
            args.no_ai = True
            _note("No AI provider is connected, so this lists the audit's own recommendations (nothing is sent to an AI).", args.quiet)
    if args.no_ai:
        return _fix_without_ai(args)
    args.skill = [find_skill("seo-remediation").id]
    args.run_id = None
    args.fields = [f"stack={args.stack}"] if args.stack else []
    return _run(args)


def _fix_without_ai(args) -> int:
    from indexa.crawler.crawler import CrawlError
    from indexa.net.safety import InvalidURLError, SafetyPolicy, UnsafeTargetError
    from indexa.skills import inputs as fetchers
    from indexa.skills.render import recommendations, recommendations_markdown

    try:
        data = asyncio.run(fetchers.fetch_site(args.site, max_pages=args.max_pages, policy=SafetyPolicy(allow_private=args.allow_private)))
    except (InvalidURLError, UnsafeTargetError) as exc:
        _err(f"cannot audit {args.site}: {exc}")
        return EXIT_USAGE
    except CrawlError as exc:
        _err(str(exc))
        return EXIT_UNREACHABLE
    if args.format == "json":
        _write(json.dumps({"site": data.report["site"], "recommendations": recommendations(data.report)}, indent=2, ensure_ascii=False), args.output)
    else:
        _write(recommendations_markdown(data.report), args.output)
    return EXIT_OK


def _run(args) -> int:
    from indexa.net.safety import SafetyPolicy
    from indexa.skills import runner
    from indexa.skills.render import markdown
    from indexa.skills.spec import SkillError, find_skill

    try:
        skills = [find_skill(ref) for ref in args.skill]
        fields = _parse_fields(args.fields)
    except (SkillError, ValueError) as exc:
        _err(str(exc))
        return EXIT_USAGE
    request = runner.Request(skills, site=args.site, run_id=args.run_id, page=args.page, fields=fields, max_pages=args.max_pages)
    try:
        request.check()
        spec = runner.choose_engine(args.engine)
    except runner.RunError as exc:
        _err(str(exc))
        return EXIT_USAGE

    _note("Gathering the inputs (nothing is sent to an AI provider yet)…", args.quiet)
    try:
        prepared = asyncio.run(runner.prepare(request, policy=SafetyPolicy(allow_private=args.allow_private)))
    except runner.RunError as exc:
        _err(str(exc))
        return EXIT_UNREACHABLE if "couldn't crawl" in str(exc) else EXIT_USAGE
    except KeyboardInterrupt:
        _err("interrupted")
        return 130

    if args.show_input:
        for p in prepared:
            print(f"===== {p.skill.id} v{p.skill.version}: system instruction =====")
            print(p.system if not p.problem else f"(not sent: {p.problem})")
            if not p.problem:
                print(f"===== {p.skill.id}: message =====")
                print(p.prompt)
        return EXIT_OK

    estimate = runner.estimate(prepared, spec)
    _print_estimate(estimate)
    if not estimate["runnable"]:
        _err("none of these skills can run")
        return EXIT_USAGE
    if args.estimate:
        return EXIT_OK
    budget = runner.suggested_budget(estimate) if args.limit is None else args.limit
    if budget < 0:
        _err("--limit can't be negative")
        return EXIT_USAGE
    if not estimate["free"]:
        print(f"It stops before any skill that could take the total over ${budget:.2f}.", file=sys.stderr)
    if not args.yes and not estimate["free"]:
        if not sys.stdin.isatty():
            _err("add --yes to accept the estimated cost when not running in a terminal")
            return EXIT_USAGE
        if input("Send it? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing was sent.", file=sys.stderr)
            return EXIT_OK

    job = runner.new_job(request, prepared, spec, estimate, budget)
    _note(f"Running {estimate['runnable']} skill{'s' if estimate['runnable'] != 1 else ''} with {spec.label}…", args.quiet)
    try:
        asyncio.run(runner.run(job, prepared, spec, say=None if args.quiet else (lambda m: print(m, file=sys.stderr))))
    except KeyboardInterrupt:
        _err(f"stopped; results so far are saved as {job['id']}")
        return 130
    text = json.dumps(job, indent=2, ensure_ascii=False) if args.format == "json" else markdown(job)
    _write(text, args.output)
    statuses = [r["status"] for r in job["results"]]
    _note(
        f"Saved as {job['id']} (${job['spent_usd']:.4f} spent): {statuses.count('accepted')} accepted"
        + "".join(f", {statuses.count(s)} {s}" for s in ("rejected", "failed", "skipped") if statuses.count(s)),
        args.quiet,
    )
    return EXIT_OK if all(s == "accepted" for s in statuses) else EXIT_PARTIAL


def _print_estimate(estimate: dict[str, Any]) -> None:
    out = sys.stderr
    print(f"\nWith {estimate['engine']['label']} ({estimate['engine']['model']}):", file=out)
    for row in estimate["skills"]:
        if "problem" in row:
            print(f"  {row['name']}: can't run ({row['problem']})", file=out)
            continue
        sent = row["inputs"]
        parts = []
        if "pages_sent" in sent:
            parts.append(f"{sent['pages_sent']} pages")
        if "findings" in sent:
            parts.append(f"{sent['findings']['sent']} of {sent['findings']['total']} findings")
        if "answers" in sent:
            parts.append(f"{sent['answers']['sent']} answers")
        cost = "free" if estimate["free"] else f"about ${row['expected_usd']:.3f}, at most ${row['max_usd']:.3f}"
        print(f"  {row['name']}: ~{row['input_tokens']:,} tokens in ({', '.join(parts) or 'brand data'}); {cost}", file=out)
    if estimate["free"]:
        print("  Runs on your own computer: no cost.", file=out)
    else:
        print(f"  Total: about ${estimate['expected_usd']:.3f}, at most ${estimate['max_usd']:.3f}.", file=out)
        if not estimate["rates_known"]:
            print("  This model's price isn't known, so the highest price for the provider is used.", file=out)
    print("  No tools or web searches: the model only sees what's listed. Print it with --show-input.", file=out)


# ---------------------------------------------------------------- history


def _results(_args) -> int:
    from indexa.skills.runner import list_jobs

    jobs = list_jobs()
    if not jobs:
        print("No skill runs yet. Start one with `indexa fix <site>` or `indexa skills run`.")
        return EXIT_OK
    for job in jobs:
        accepted = sum(s["status"] == "accepted" for s in job["skills"])
        target = job["site"] or (f"run {job['run']}" if job["run"] else "")
        print(f"{job['id']}  {job['status']:<9} {accepted}/{len(job['skills'])} accepted  ${job['spent_usd']:.4f}  {target}")
        print(f"{'':<24}{', '.join(s['name'] for s in job['skills'])}")
    return EXIT_OK


def _result(args) -> int:
    from indexa.skills.render import markdown
    from indexa.skills.runner import load_job

    try:
        job = load_job(args.job)
    except LookupError:
        _err(f"no skill run {args.job!r} (see `indexa skills results`)")
        return EXIT_USAGE
    _write(json.dumps(job, indent=2, ensure_ascii=False) if args.format == "json" else markdown(job), args.output)
    return EXIT_OK
