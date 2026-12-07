import re
from bs4 import BeautifulSoup
from scraper.cinemas.base import BaseCinemaScraper
from scraper.models import ScrapeResult, MovieRecord, TheaterRecord, MovieTheaterRecord, ShowtimeRecord, FormatRecord
from scraper.utils import clean_text, parse_time, absolute_url, language_from_marker, unique_by


class CityKinosScraper(BaseCinemaScraper):
    id = "city_kinos"
    name = "City Kinos"
    city = "München"
    url = "https://www.city-kinos.de/filme"

    def scrape(self) -> ScrapeResult:
        soup = self.http.soup(self.url)
        result = ScrapeResult()
        result.theaters.append(TheaterRecord(self.name, self.city))
        result.formats.append(FormatRecord("2D"))

        # City Kinos exposes film blocks with time/language labels such as
        # 15:20DF, 20:15OmU and 21:45OV. We use the nearest heading/card.
        for card in soup.select("article, li, section, [class*='film'], [class*='movie']"):
            title = self._title(card)
            if not title:
                continue

            result.movies.append(MovieRecord(
                title=title,
                duration=self._duration(card),
                genres=self._genre(card),
                age_group=self._fsk(card),
                synopsis=self._synopsis(card),
                poster_url=self._poster(card),
            ))
            result.movie_theaters.append(MovieTheaterRecord(title, self.name))

            for el in card.select("a, button, time, [class*='time'], [class*='session']"):
                txt = clean_text(el.get_text(" ", strip=True))
                t = parse_time(txt)
                if not t:
                    continue
                lang, original = language_from_marker(txt)
                result.showtimes.append(ShowtimeRecord(
                    movie=title,
                    booking_link=absolute_url(self.url, el.get("href")),
                    theater=self.name,
                    date=self.target_date,
                    start_time=t,
                    original_version=original,
                    formats=["2D"],
                    language=lang,
                ))

        result.movies = unique_by(result.movies, lambda x: x.title.casefold())
        result.movie_theaters = unique_by(result.movie_theaters, lambda x: (x.movie, x.theater))
        result.showtimes = unique_by(result.showtimes, lambda x: (x.movie, x.date, x.start_time, x.language))

        if not result.showtimes:
            result.warnings.append("City Kinos: no showtimes extracted; inspect debug HTML and adjust card selectors.")
        return result

    @staticmethod
    def _title(node):
        for selector in ("h1", "h2", "h3", "[class*='title']", "[class*='film-title']"):
            el = node.select_one(selector)
            if el:
                text = clean_text(el.get_text(" ", strip=True))
                if 2 <= len(text) <= 180 and not parse_time(text):
                    return text
        return ""

    @staticmethod
    def _duration(node):
        m = re.search(r"\|\s*(\d{2,3})\s*min\b", clean_text(node.get_text(" ", strip=True)), re.I)
        return int(m.group(1)) if m else None

    @staticmethod
    def _genre(node):
        text = clean_text(node.get_text(" ", strip=True))
        # Card format commonly puts genre between title and duration.
        parts = [clean_text(x) for x in text.split("|")]
        return parts[0] if parts else ""

    @staticmethod
    def _fsk(node):
        m = re.search(r"FSK\s*(\d+)", clean_text(node.get_text(" ", strip=True)), re.I)
        return m.group(1) if m else ""

    @staticmethod
    def _synopsis(node):
        for p in node.select("p"):
            text = clean_text(p.get_text(" ", strip=True))
            if len(text) > 30 and not parse_time(text):
                return text[:2000]
        return ""

    @staticmethod
    def _poster(node):
        img = node.select_one("img")
        return (img.get("src") or img.get("data-src") or "") if img else ""
