"""Command line: seed the demo database, export it to CSV, write the weekly Excel workbook, run the daily job, print the follow-up queue and pipeline metrics, map the BPI 2017 log onto stages, start the API."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .db import connect
from .export import export_folder
from .followups import load_config, queue
from .importer import import_folder
from . import bpi_stages, censoring
from .bpi import load_events
from .metrics import conversion, report, response, time_in_stage

DEMO_FOLDER = Path(__file__).resolve().parents[2] / "data" / "demo"
BPI_SAMPLE = Path(__file__).resolve().parents[2] / "data" / "extract" / "bpi2017_sample.csv"


def cmd_seed(args) -> int:
    db = Path(args.db)
    if db.exists():
        if not args.replace:
            print(f"{db} already exists; use --replace to rebuild it", file=sys.stderr)
            return 1
        db.unlink()
    conn = connect(db)
    reports = import_folder(conn, args.folder)
    for r in reports:
        print(f"{r.source}: {r.rows} rows, {r.inserted} inserted, {r.updated} updated, "
              f"{r.unchanged} unchanged, {len(r.rejected)} rejected")
        for row, why in r.rejected:
            print(f"  row {row}: {why}")
        for row, name, domain, other_name, other_domain in r.possible_duplicates:
            print(f"  row {row}: possible duplicate, kept separate: {name} ({domain})"
                  f" looks like {other_name} ({other_domain})")
    return 0


def cmd_export(args) -> int:
    db = Path(args.db)
    if not db.exists():
        print(f"{db} does not exist; run seed first", file=sys.stderr)
        return 1
    counts = export_folder(connect(db), args.folder)
    for name, n in counts.items():
        print(f"{Path(args.folder) / name}: {n} rows")
    return 0


def cmd_weekly(args) -> int:
    from . import workbook

    db = Path(args.db)
    if not db.exists():
        print(f"{db} does not exist; run seed first", file=sys.stderr)
        return 1
    if args.window < 1:
        print("--window must be at least 1 day", file=sys.stderr)
        return 1
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    out = Path(args.out) if args.out else Path(f"weekly-{as_of.isoformat()}.xlsx")
    conn = connect(db)
    wb = workbook.build(conn, as_of, args.window, config=load_config(args.followups_config))
    workbook.write(wb, out)
    due = wb[workbook.FOLLOWUP_SHEET].max_row - workbook.HEADER_ROW
    print(f"{out}: sheets {', '.join(wb.sheetnames)}; {due} follow-ups due on {as_of}")
    if workbook.is_invented(conn):
        print("invented demo data: the figures are illustrative only")
    return 0


def cmd_daily(args) -> int:
    from . import daily_job

    if args.window < 1:
        print("--window must be at least 1 day", file=sys.stderr)
        return 1
    try:
        as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    except ValueError:
        print(f"--as-of must be a date written YYYY-MM-DD, not {args.as_of!r}", file=sys.stderr)
        return 1
    result = daily_job.run(args.source, args.out, as_of, args.window,
                           config=load_config(args.followups_config))
    if args.summary:
        daily_job.append_summary(result, args.summary)
    for c in result.checks:
        print(f"{c.source}: {c.source_rows} source rows = {c.loaded} loaded + {c.merged} merged + "
              f"{c.rejected} rejected; {c.in_database} in {c.table}: "
              f"{'fail' if c.failures() else 'ok'}")
    if not result.ok:
        for f in result.failures():
            print(f"check failed: {f}", file=sys.stderr)
        print(f"nothing published; see {result.failed_report}", file=sys.stderr)
        return 1
    print(f"published {result.published}: {', '.join(daily_job.ARTIFACTS)}; "
          f"{result.followups} follow-ups due on {as_of}")
    return 0


def cmd_followups(args) -> int:
    conn = connect(args.db)
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    items = queue(conn, as_of, config=load_config(args.followups_config))
    if args.json:
        print(json.dumps([i.as_dict() for i in items], indent=2))
        return 0
    print(f"Follow-ups due on {as_of}: {len(items)}")
    for i in items:
        print(f"- {i.name} [{i.stage}, fit {i.fit_score}] due {i.due_on}, "
              f"{i.business_days_overdue} business days overdue: {i.reason}")
    return 0


def cmd_metrics(args) -> int:
    conn = connect(args.db)
    as_of = date.fromisoformat(args.as_of) if args.as_of else censoring.latest_date(conn)
    if args.window < 1:
        print("--window must be at least 1 day", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({
            "conversion": conversion(conn), "time_in_stage": time_in_stage(conn),
            "response_rate": response(conn),
            "censoring_aware": {
                "as_of": None if as_of is None else as_of.isoformat(),
                "window_days": args.window,
                "matured_conversion": censoring.matured_conversion(conn, as_of, args.window),
                "km_time_in_stage": censoring.km_time_in_stage(conn, as_of),
            },
        }, indent=2))
        return 0
    print(report(conn))
    print()
    print(censoring.report(conn, as_of, args.window))
    return 0


def cmd_bpi_stages(args) -> int:
    if args.window < 1:
        print("--window must be at least 1 day", file=sys.stderr)
        return 1
    cases = bpi_stages.map_cases(load_events(args.events))
    conn = bpi_stages.load_database(cases)
    as_of = date.fromisoformat(args.as_of) if args.as_of else censoring.latest_date(conn)
    line, timed = bpi_stages.BPI_LINE, bpi_stages.BPI_TIMED
    if args.json:
        print(json.dumps({
            "outcomes": bpi_stages.outcome_counts(cases),
            "reached": bpi_stages.reached_counts(cases),
            "ignored_after_outcome": sum(c.ignored_after_outcome for c in cases),
            "offer_cancellations": bpi_stages.offer_cancellations(cases),
            "conversion": conversion(conn), "time_in_stage": time_in_stage(conn),
            "censoring_aware": {
                "as_of": None if as_of is None else as_of.isoformat(),
                "window_days": args.window,
                "matured_conversion": censoring.matured_conversion(conn, as_of, args.window, line),
                "km_time_in_stage": censoring.km_time_in_stage(conn, as_of, timed),
            },
        }, indent=2))
        return 0
    print(f"BPI 2017 loan applications from {Path(args.events).name} (not partnership data)")
    print(bpi_stages.summary(cases))
    print()
    print(report(conn, unit="applications", with_response=False))
    print()
    print(censoring.report(conn, as_of, args.window, line, timed, unit="applications"))
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    from .api import create_app

    uvicorn.run(create_app(args.db, args.followups_config), host=args.host, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="partner-followup", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    seed = sub.add_parser("seed", help="build a database from a folder of CSVs (default: the invented demo data)")
    seed.add_argument("--db", default="demo.db")
    seed.add_argument("--folder", default=str(DEMO_FOLDER))
    seed.add_argument("--replace", action="store_true", help="delete the database first if it exists")
    seed.set_defaults(func=cmd_seed)

    export = sub.add_parser("export", help="write partners.csv, stages.csv and contacts.csv in the "
                                           "import format, with formula-like cells quoted")
    export.add_argument("--db", default="demo.db")
    export.add_argument("--folder", required=True, help="folder to write the three CSV files into")
    export.set_defaults(func=cmd_export)

    wk = sub.add_parser("weekly", help="write the weekly Excel workbook: follow-up queue and "
                                       "pipeline metrics, naive and censoring-aware side by side")
    wk.add_argument("--db", default="demo.db")
    wk.add_argument("--as-of", help="YYYY-MM-DD report date, default today")
    wk.add_argument("--window", type=int, default=censoring.DEFAULT_WINDOW_DAYS,
                    help="days a cohort needs to count as matured (default %(default)s)")
    wk.add_argument("--out", help="file to write (default weekly-<as-of>.xlsx)")
    wk.add_argument("--followups-config", metavar="PATH",
                    help="TOML file with waits and holidays (default: the shipped followups.toml)")
    wk.set_defaults(func=cmd_weekly)

    dj = sub.add_parser("daily", help="daily job: extract the CSVs, load a fresh database, build the "
                                      "queue and metrics, reconcile row counts, publish the digest")
    dj.add_argument("--source", default=str(DEMO_FOLDER),
                    help="folder with partners.csv, stages.csv and contacts.csv (default: the demo data)")
    dj.add_argument("--out", default="runs", help="folder to publish <date>/ into (default %(default)s)")
    dj.add_argument("--as-of", help="YYYY-MM-DD report date, default today")
    dj.add_argument("--window", type=int, default=censoring.DEFAULT_WINDOW_DAYS,
                    help="days a cohort needs to count as matured (default %(default)s)")
    dj.add_argument("--followups-config", metavar="PATH",
                    help="TOML file with waits and holidays (default: the shipped followups.toml)")
    dj.add_argument("--summary", metavar="PATH",
                    help="also append the digest (or, if a check failed, the failure report) to "
                         "this markdown file, for example \"$GITHUB_STEP_SUMMARY\" in GitHub Actions")
    dj.set_defaults(func=cmd_daily)

    fu = sub.add_parser("followups", help="print the follow-up queue")
    fu.add_argument("--db", default="demo.db")
    fu.add_argument("--as-of", help="YYYY-MM-DD, default today")
    fu.add_argument("--json", action="store_true")
    fu.add_argument("--followups-config", metavar="PATH",
                    help="TOML file with waits and holidays (default: the shipped followups.toml)")
    fu.set_defaults(func=cmd_followups)

    met = sub.add_parser("metrics", help="print naive and censoring-aware stage conversion and time "
                                         "in stage, and the response rate")
    met.add_argument("--db", default="demo.db")
    met.add_argument("--as-of", help="YYYY-MM-DD for the censoring-aware figures "
                                     "(default: the last date in the stage history)")
    met.add_argument("--window", type=int, default=censoring.DEFAULT_WINDOW_DAYS,
                     help="days a cohort needs to count as matured (default %(default)s)")
    met.add_argument("--json", action="store_true")
    met.set_defaults(func=cmd_metrics)

    bpi = sub.add_parser("bpi-stages", help="map BPI 2017 application statuses onto pipeline stages "
                                            "and run the same metrics on them")
    bpi.add_argument("--events", default=str(BPI_SAMPLE),
                     help="application-event CSV from scripts/fetch_bpi2017.py (default: the committed sample)")
    bpi.add_argument("--as-of", help="YYYY-MM-DD for the censoring-aware figures "
                                     "(default: the last date in the log)")
    bpi.add_argument("--window", type=int, default=censoring.DEFAULT_WINDOW_DAYS,
                     help="days a cohort needs to count as matured (default %(default)s)")
    bpi.add_argument("--json", action="store_true")
    bpi.set_defaults(func=cmd_bpi_stages)

    serve = sub.add_parser("serve", help="start the API; open /docs in a browser")
    serve.add_argument("--db", default="demo.db")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--followups-config", metavar="PATH",
                       help="TOML file with waits and holidays (default: the shipped followups.toml)")
    serve.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
