"""``indexa experiment``: set up, record and analyse an experiment. Nothing here spends money."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

EXIT_OK, EXIT_USAGE = 0, 2


def add_parser(sub: argparse._SubParsersAction) -> None:
    exp = sub.add_parser(
        "experiment",
        help="test whether changing some pages makes AI answers cite them more, against control pages",
        description="Name the pages you'll change (treatment) and similar ones you won't (control), measure them "
        "before and after the change, and compare. Measurements come from saved AI visibility runs or are entered by hand.",
    )
    actions = exp.add_subparsers(dest="experiment_command", metavar="<action>")

    create = actions.add_parser("create", help="start an experiment")
    create.add_argument("id", help="a short ID, e.g. pricing-faq")
    create.add_argument("--name", required=True, help="what it tests, in a few words")
    create.add_argument("--site", required=True)
    create.add_argument("--treatment", nargs="+", required=True, metavar="URL", help="pages you will change")
    create.add_argument("--control", nargs="+", required=True, metavar="URL", help="similar pages you won't change")
    create.add_argument("--hypothesis", default="", help="what you expect, e.g. 'An FAQ section gets the page cited more'")
    create.add_argument("--metric", choices=("cited", "in_sources"), default="cited", help="count answers that cite the page (default) or also list it as a source")

    actions.add_parser("list", help="list experiments")

    for name, help_text in (("show", "show an experiment's analysis"), ("analyze", "compare baseline with after, treatment with control")):
        cmd = actions.add_parser(name, help=help_text)
        cmd.add_argument("id")
        cmd.add_argument("--format", choices=("markdown", "json"), default="markdown")
        cmd.add_argument("-o", "--output", help="write to a file")

    change = actions.add_parser("change", help="record a change you made to the treatment pages")
    change.add_argument("id")
    change.add_argument("--description", required=True)
    change.add_argument("--date", help="YYYY-MM-DD (default today)")
    change.add_argument("--page", action="append", help="a treatment page that changed (default: all of them)")

    observe = actions.add_parser("observe", help="record measurements: from a saved AI visibility run, or by hand")
    observe.add_argument("id")
    source = observe.add_mutually_exclusive_group(required=True)
    source.add_argument("--from-run", metavar="RUN", help="count, for every page, the answers in this run that cite it")
    source.add_argument("--page", help="one page, measured by hand (with --cited and --of)")
    observe.add_argument("--cited", type=int, help="answers that cited the page")
    observe.add_argument("--of", type=int, help="answers looked at")
    observe.add_argument("--date", help="YYYY-MM-DD (default: the run's date, or today)")
    observe.add_argument("--note", default="")

    forget = actions.add_parser("forget", help="remove one observation")
    forget.add_argument("id")
    forget.add_argument("observation", help="an observation ID such as o3 (see `indexa experiment show <id> --format json`)")

    remove = actions.add_parser("remove", help="delete an experiment")
    remove.add_argument("id")
    remove.add_argument("-y", "--yes", action="store_true", help="don't ask first")


def _err(message: str) -> None:
    print(f"indexa: {message}", file=sys.stderr)


def main(args: argparse.Namespace) -> int:
    from indexa.experiments import analysis, model

    action = getattr(args, "experiment_command", None)
    if action is None:
        print("usage: indexa experiment {create,list,show,analyze,change,observe,forget,remove} ...", file=sys.stderr)
        return EXIT_USAGE
    try:
        if action == "create":
            experiment = model.new(
                args.id, name=args.name, site=args.site, treatment=args.treatment, control=args.control, hypothesis=args.hypothesis, metric=args.metric
            )
            model.save(experiment, created=True)
            print(f"Created {args.id}. Record a baseline next: `indexa experiment observe {args.id} --from-run <run>` (see `indexa visibility runs`).")
            return EXIT_OK
        if action == "list":
            rows = model.list_all()
            if not rows:
                print("No experiments yet. Start one with `indexa experiment create`.")
            for row in rows:
                print(f"{row['id']:<24} {row['name']}  ({row['treatment']} treatment, {row['control']} control, {row['observations']} observations)")
            return EXIT_OK
        experiment = model.load(args.id)
        if action in ("show", "analyze"):
            result = analysis.analyse(experiment)
            text = json.dumps({"experiment": experiment, "analysis": result}, indent=2, ensure_ascii=False) if args.format == "json" else analysis.to_markdown(result)
            if args.output:
                Path(args.output).write_text(text, encoding="utf-8")
                print(f"Wrote {args.output}", file=sys.stderr)
            else:
                sys.stdout.write(text if text.endswith("\n") else text + "\n")
            return EXIT_OK
        if action == "change":
            change = model.add_change(experiment, description=args.description, when=args.date, pages=args.page)
            model.save(experiment)
            print(f"Recorded change {change['id']} on {change['date']}. Keep measuring every page as before.")
            return EXIT_OK
        if action == "observe":
            if args.from_run:
                added = model.observe_run(experiment, args.from_run, when=args.date)
                model.save(experiment)
                for obs in added:
                    print(f"{obs['id']}  {obs['date']}  {obs['k']}/{obs['n']}  {obs['page']}")
                return EXIT_OK
            if args.cited is None or args.of is None:
                _err("by hand, give --cited and --of, e.g. --cited 2 --of 10")
                return EXIT_USAGE
            obs = model.add_observation(experiment, page=args.page, k=args.cited, n=args.of, when=args.date, note=args.note)
            model.save(experiment)
            print(f"Recorded {obs['id']}: {obs['k']}/{obs['n']} on {obs['date']}.")
            return EXIT_OK
        if action == "forget":
            model.remove_observation(experiment, args.observation)
            model.save(experiment)
            print(f"Removed {args.observation}.")
            return EXIT_OK
        if action == "remove":
            if not args.yes:
                if not sys.stdin.isatty():
                    _err("add --yes to delete it when not running in a terminal")
                    return EXIT_USAGE
                if input(f"Delete {args.id} and its {len(experiment['observations'])} observations? This can't be undone. [y/N] ").strip().lower() not in ("y", "yes"):
                    print("Kept it.")
                    return EXIT_OK
            model.delete(args.id)
            print(f"Deleted {args.id}.")
            return EXIT_OK
    except model.ExperimentError as exc:
        _err(str(exc))
        return EXIT_USAGE
    except LookupError:
        _err(f"no experiment {args.id!r} (see `indexa experiment list`)")
        return EXIT_USAGE
    return EXIT_USAGE
