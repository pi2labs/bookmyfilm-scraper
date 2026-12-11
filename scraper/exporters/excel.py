from pathlib import Path
import re

from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from scraper.models import ScrapeResult


def _movie_slug(title: str) -> str:
    return re.sub(r"[\W_]+", "-", title.lower(), flags=re.UNICODE).strip("-")


def _write(path: Path, headers: list[str], rows: list[list]):
    wb = Workbook()
    ws = wb.active
    ws.title = path.stem
    ws.append(headers)
    for row in rows:
        ws.append(row)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    for col in range(1, len(headers) + 1):
        max_len = len(str(headers[col - 1]))
        for cell in ws[get_column_letter(col)]:
            if cell.value is not None:
                max_len = max(max_len, min(len(str(cell.value)), 60))
        ws.column_dimensions[get_column_letter(col)].width = min(max(max_len + 2, 10), 60)

    wb.save(path)


def export_result(result: ScrapeResult, output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)

    _write(
        output_dir / "Theater.xlsx",
        ["id", "name", "city", "display_name"],
        [[None, x.name, x.city, f"{x.name} ({x.city})"] for x in result.theaters],
    )

    _write(
        output_dir / "Screen.xlsx",
        ["id", "name", "theater"],
        [[None, x.name, x.theater] for x in result.screens],
    )

    _write(
        output_dir / "Format.xlsx",
        ["id", "name"],
        [[None, x.name] for x in result.formats],
    )

    _write(
        output_dir / "Movie.xlsx",
        [
            "id", "title", "slug", "rating", "synopsis", "duration",
            "genres", "age_group", "cast", "cities", "directors",
            "writers", "release_date", "poster_url", "trailer_url"
        ],
        [[
            None, x.title, _movie_slug(x.title), x.rating, x.synopsis or None,
            x.duration, x.genres or None, x.age_group or None, None, None,
            None, None, x.release_date, x.poster_url or None, x.trailer_url or None
        ] for x in result.movies],
    )

    # Theater membership is kept in MovieTheater, not embedded into Movie.
    # This is important for a large German cinema network: one movie can be
    # present in hundreds of theaters.
    _write(
        output_dir / "MovieTheater.xlsx",
        ["movie", "theater", "id"],
        [[x.movie, x.theater, None] for x in result.movie_theaters],
    )

    _write(
        output_dir / "Showtime.xlsx",
        [
            "movie", "booking_link", "theater", "date", "start_time",
            "end_time", "screen", "original_version", "formats",
            "price", "language", "wheelchair_accessible"
        ],
        [[
            x.movie,
            x.booking_link,
            x.theater,
            x.date,
            x.start_time,
            x.end_time,
            x.screen,
            x.original_version,
            ", ".join(x.formats),
            x.price,
            x.language,
            x.wheelchair_accessible,
        ] for x in result.showtimes],
    )
