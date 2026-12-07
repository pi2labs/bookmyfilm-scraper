from dataclasses import asdict
from scraper.models import ScrapeResult


class ValidationError(Exception):
    pass


def validate_result(result: ScrapeResult, allow_empty=False):
    errors = []

    if not result.movies and not allow_empty:
        errors.append("No movies extracted.")
    if not result.showtimes and not allow_empty:
        errors.append("No showtimes extracted.")

    movie_titles = {m.title.casefold() for m in result.movies}
    for show in result.showtimes:
        if show.movie.casefold() not in movie_titles:
            errors.append(f"Showtime references unknown movie: {show.movie}")

    if errors:
        raise ValidationError(" | ".join(errors))

    return {
        "movies": len(result.movies),
        "theaters": len(result.theaters),
        "screens": len(result.screens),
        "formats": len(result.formats),
        "movie_theaters": len(result.movie_theaters),
        "showtimes": len(result.showtimes),
        "warnings": result.warnings,
    }
