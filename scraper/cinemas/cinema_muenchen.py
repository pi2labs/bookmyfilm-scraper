import re
from bs4 import BeautifulSoup
from scraper.cinemas.base import BaseCinemaScraper
from scraper.models import ScrapeResult, MovieRecord, TheaterRecord, MovieTheaterRecord, ShowtimeRecord, ScreenRecord, FormatRecord
from scraper.utils import clean_text, parse_time, parse_price, absolute_url, language_from_marker, unique_by


class CinemaMuenchenScraper(BaseCinemaScraper):
    id = "cinema_muenchen"
    name = "Cinema"
    city = "München"
    url = "https://cinema-muenchen.com/de/programmuebersicht/"

    def scrape(self) -> ScrapeResult:
        soup = self.http.soup(self.url)
        result = ScrapeResult()
        result.theaters.append(TheaterRecord(self.name, self.city))

        # Cinema München uses a date-oriented program. We collect repeated
        # program blocks and associate times with the nearest movie heading.
        current_movie = None
        for element in soup.select("h1, h2, h3, article, section, li, a, button"):
            text = clean_text(element.get_text(" ", strip=True))
            if not text:
                continue

            if self._looks_like_movie_heading(element, text):
                current_movie = text
                result.movies.append(MovieRecord(title=current_movie))
                result.movie_theaters.append(MovieTheaterRecord(current_movie, self.name))
                continue

            t = parse_time(text)
            if t and current_movie:
                lang, original = language_from_marker(text)
                result.showtimes.append(ShowtimeRecord(
                    movie=current_movie,
                    booking_link=absolute_url(self.url, element.get("href")),
                    theater=self.name,
                    date=self.target_date,
                    start_time=t,
                    original_version=original,
                    formats=["2D"],
                    price=parse_price(text),
                    language=lang,
                ))

        result.movies = unique_by(result.movies, lambda x: x.title.casefold())
        result.movie_theaters = unique_by(result.movie_theaters, lambda x: (x.movie, x.theater))
        result.showtimes = unique_by(result.showtimes, lambda x: (x.movie, x.date, x.start_time, x.language))
        result.formats = [FormatRecord("2D")]

        if not result.showtimes:
            result.warnings.append("Cinema München: no showtimes extracted; inspect debug HTML and adjust the program block parser.")
        return result

    @staticmethod
    def _looks_like_movie_heading(element, text):
        if element.name not in {"h1", "h2", "h3"}:
            return False
        if parse_time(text):
            return False
        if len(text) < 3 or len(text) > 180:
            return False
        return not bool(re.search(r"^(kino|programm|übersicht|heute|morgen|menu|navigation)$", text, re.I))
