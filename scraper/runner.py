import json
from datetime import date
from pathlib import Path

import yaml

from scraper.clients.http import HttpClient
from scraper.clients.browser import BrowserClient
from scraper.cinemas.mathaeser import MathaeserScraper
from scraper.cinemas.cinemaxx import CinemaxxScraper
from scraper.cinemas.cineplex import CineplexScraper
from scraper.cinemas.cinema_muenchen import CinemaMuenchenScraper
from scraper.cinemas.city_kinos import CityKinosScraper
from scraper.cinemas.kinopolis import KinopolisScraper
from scraper.exporters.excel import export_result
from scraper.tmdb import enrich_result_from_environment
from scraper.validation import validate_result
from scraper.models import ScrapeResult, TheaterRecord, MovieTheaterRecord


SCRAPERS = {
    "mathaeser": MathaeserScraper,
    "cinemaxx": CinemaxxScraper,
    "cinemaxx_muenchen": CinemaxxScraper,
    "cineplex": CineplexScraper,
    "cineplex_muenchen": CineplexScraper,
    "cinema_muenchen": CinemaMuenchenScraper,
    "city_kinos": CityKinosScraper,
    "kinopolis": KinopolisScraper,
}


def load_registry(path="config/theaters.yaml"):
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return [x for x in data.get("theaters", []) if x.get("enabled", True)]


def scraper_for_registry(entry):
    family = entry["id"].split("_")[0]
    if entry["id"].startswith("cinemaxx"):
        cls = CinemaxxScraper
    elif entry["id"].startswith("cineplex"):
        cls = CineplexScraper
    elif entry["id"].startswith("kinopolis"):
        cls = KinopolisScraper
    else:
        cls = SCRAPERS.get(entry["id"])
    if not cls:
        raise KeyError(f"No scraper registered for {entry['id']}")
    return cls


def run_scraper(name: str, target_date: date, output_root="output",
                headed=False, debug=False, dry_run=False, allow_empty=False):
    scraper_cls = SCRAPERS[name]
    http = HttpClient()
    browser = BrowserClient(headless=not headed)

    scraper = scraper_cls(
        target_date=target_date,
        http_client=http,
        browser_client=browser,
        debug=debug,
    )

    result = scraper.scrape()
    _qualify_theater_references(result, scraper.name, scraper.city)

    output_dir = Path(output_root) / target_date.isoformat()
    if not dry_run:
        enrich_result_from_environment(result)

    summary = validate_result(result, allow_empty=allow_empty)
    if not dry_run:
        export_result(result, output_dir)

    report = {
        "scraper": name,
        "date": target_date.isoformat(),
        "summary": summary,
        "dry_run": dry_run,
    }
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "scrape_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return report


def run_registry(entry, target_date, output_root="output", headed=False,
                 debug=False, dry_run=False, allow_empty=False):
    cls = scraper_for_registry(entry)
    # Registry values override class defaults.
    cls.id = entry["id"]
    cls.name = entry["name"]
    cls.city = entry["city"]
    cls.url = entry["url"]

    scraper = cls(
        target_date=target_date,
        http_client=HttpClient(),
        browser_client=BrowserClient(headless=not headed),
        debug=debug,
    )
    result = scraper.scrape()
    _qualify_theater_references(result, entry["name"], entry["city"])
    summary = validate_result(result, allow_empty=allow_empty)
    return entry, result, summary


def _qualify_theater_references(result, name, city):
    display_name = f"{name} ({city})"
    for collection in (result.screens, result.movie_theaters, result.showtimes):
        for record in collection:
            if record.theater.casefold() == name.casefold():
                record.theater = display_name


def merge_results(results):
    merged = ScrapeResult()
    for result in results:
        merged.movies.extend(result.movies)
        merged.theaters.extend(result.theaters)
        merged.screens.extend(result.screens)
        merged.formats.extend(result.formats)
        merged.movie_theaters.extend(result.movie_theaters)
        merged.showtimes.extend(result.showtimes)
        merged.warnings.extend(result.warnings)

    # de-duplicate globally.
    merged.movies = _unique(merged.movies, lambda x: x.title.casefold())
    merged.theaters = _unique(merged.theaters, lambda x: (x.name.casefold(), x.city.casefold()))
    merged.screens = _unique(merged.screens, lambda x: (x.name.casefold(), x.theater.casefold()))
    merged.formats = _unique(merged.formats, lambda x: x.name.casefold())
    merged.movie_theaters = _unique(merged.movie_theaters, lambda x: (x.movie.casefold(), x.theater.casefold()))
    merged.showtimes = _unique(
        merged.showtimes,
        lambda x: (
            x.movie.casefold(), x.theater.casefold(), x.date,
            x.start_time, x.screen.casefold(), x.language.casefold(),
            tuple(sorted(x.formats))
        )
    )
    return merged


def _unique(items, key):
    seen = set()
    out = []
    for item in items:
        k = key(item)
        if k in seen:
            continue
        seen.add(k)
        out.append(item)
    return out
