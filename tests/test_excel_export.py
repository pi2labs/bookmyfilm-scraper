from datetime import date
from decimal import Decimal

from openpyxl import load_workbook

from scraper.exporters.excel import export_result
from scraper.models import (
    MovieRecord,
    MovieTheaterRecord,
    ScrapeResult,
    ScreenRecord,
    ShowtimeRecord,
)
from scraper.runner import _qualify_theater_references


def test_movie_export_populates_title_slug_and_tmdb_fields(tmp_path):
    movie = MovieRecord(
        title="  L'Été des rêves: Part 2!  ",
        rating=Decimal("7.8"),
        synopsis="Movie description",
        duration=110,
        genres="Drama, Komödie",
        age_group="12",
        release_date=date(2026, 7, 10),
        poster_url="https://image.tmdb.org/t/p/w500/poster.jpg",
        trailer_url="https://www.youtube.com/watch?v=trailer-key",
    )

    export_result(ScrapeResult(movies=[movie]), tmp_path)
    workbook = load_workbook(tmp_path / "Movie.xlsx", read_only=True)
    rows = list(workbook.active.iter_rows(values_only=True))

    assert rows[1][1:8] == (
        "  L'Été des rêves: Part 2!  ",
        "l-été-des-rêves-part-2",
        7.8,
        "Movie description",
        110,
        "Drama, Komödie",
        "12",
    )
    assert all(value is None for value in rows[1][8:12])
    assert rows[1][12].date() == date(2026, 7, 10)
    assert rows[1][13:] == (
        "https://image.tmdb.org/t/p/w500/poster.jpg",
        "https://www.youtube.com/watch?v=trailer-key",
    )


def test_theater_references_include_city_for_import(tmp_path):
    result = ScrapeResult(
        screens=[ScreenRecord("Kino 07", "Cinemaxx")],
        movie_theaters=[MovieTheaterRecord("Film One", "Cinemaxx")],
        showtimes=[ShowtimeRecord("Film One", theater="Cinemaxx")],
    )

    _qualify_theater_references(result, "Cinemaxx", "München")
    export_result(result, tmp_path)

    for filename in ("Screen.xlsx", "MovieTheater.xlsx", "Showtime.xlsx"):
        worksheet = load_workbook(
            tmp_path / filename,
            read_only=True,
        ).active
        headers = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True))
        theater_column = headers.index("theater")
        row = next(worksheet.iter_rows(min_row=2, max_row=2, values_only=True))
        assert row[theater_column] == "Cinemaxx (München)"
