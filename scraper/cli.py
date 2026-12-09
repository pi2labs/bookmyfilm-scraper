import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from scraper.tmdb import enrich_result_from_environment
from scraper.runner import (
    SCRAPERS, load_registry, run_scraper, run_registry, merge_results
)
from scraper.exporters.excel import export_result
from scraper.validation import validate_result


def _dates(start: date, days: int):
    return [start + timedelta(days=i) for i in range(days)]


def _dates_for_entry(entry, dates):
    if entry["id"].startswith(("cinemaxx", "cineplex")):
        return dates[:1]
    return dates


def main():
    parser = argparse.ArgumentParser(description="BookMyFilm cinema scraper")
    parser.add_argument("cinema", nargs="?", default="all")
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument(
        "--days", type=int, default=10,
        help=(
            "Number of dates to request for date-based cinemas. "
            "CinemaxX always fetches all published dates."
        )
    )
    parser.add_argument("--registry", default="config/theaters.yaml")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--allow-empty", action="store_true")
    args = parser.parse_args()

    start = date.fromisoformat(args.date)
    dates = _dates(start, args.days)

    registry = load_registry(args.registry)
    if args.cinema != "all":
        registry = [
            x for x in registry
            if x["id"] == args.cinema or x["id"].startswith(args.cinema + "_")
        ]

    if not registry:
        raise SystemExit(f"No enabled registry entry found for '{args.cinema}'")

    # Important: collect ALL theaters first. Do not write each theater into the
    # same workbook one at a time, otherwise the last theater would overwrite
    # the previous theater's data.
    results = []
    failures = []

    for entry in registry:
        print(f"\n### {entry['id']} - {entry['name']} ({entry['city']})")
        for d in _dates_for_entry(entry, dates):
            try:
                _, result, summary = run_registry(
                    entry,
                    d,
                    headed=args.headed,
                    debug=args.debug,
                    dry_run=True,
                    allow_empty=True,
                )
                results.append(result)
                print(f"  {d}: {summary}")
            except Exception as exc:
                failures.append({
                    "theater": entry["id"],
                    "date": d.isoformat(),
                    "error": f"{type(exc).__name__}: {exc}",
                })
                print(f"  {d}: FAILED {type(exc).__name__}: {exc}")

    merged = merge_results(results)

    if not merged.showtimes and not args.allow_empty:
        raise SystemExit(
            "No showtimes were extracted. No Excel files were written. "
            "Use --allow-empty only for diagnostics."
        )

    output_dir = Path("output") / start.isoformat()
    if not args.dry_run:
        enrich_result_from_environment(merged)
        export_result(merged, output_dir)

        report = {
            "requested_start": start.isoformat(),
            "requested_days": args.days,
            "theaters_processed": len(registry),
            "summary": validate_result(merged, allow_empty=args.allow_empty),
            "failures": failures,
        }
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "scrape_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    print("\n=== FINAL DATASET ===")
    print(json.dumps({
        "movies": len(merged.movies),
        "theaters": len(merged.theaters),
        "screens": len(merged.screens),
        "formats": len(merged.formats),
        "movie_theaters": len(merged.movie_theaters),
        "showtimes": len(merged.showtimes),
        "failures": len(failures),
    }, indent=2))

    if failures:
        Path("output").mkdir(exist_ok=True)
        Path("output/last_failures.json").write_text(
            json.dumps(failures, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
        print("\nSome theater/date runs failed. See output/last_failures.json")


if __name__ == "__main__":
    main()
