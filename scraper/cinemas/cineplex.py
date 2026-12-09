import json
import re
from datetime import date

from bs4 import BeautifulSoup

from scraper.cinemas.base import BaseCinemaScraper
from scraper.models import (
    ScrapeResult,
    MovieRecord,
    TheaterRecord,
    ScreenRecord,
    FormatRecord,
    MovieTheaterRecord,
    ShowtimeRecord,
)
from scraper.utils import (
    clean_text,
    parse_time,
    absolute_url,
    language_from_marker,
    unique_by,
)


class CineplexScraper(BaseCinemaScraper):
    id = "cineplex_germering"
    name = "Cineplex"
    city = "Germering"
    url = "https://www.cineplex.de/germering/programm"

    def scrape(self) -> ScrapeResult:

        html = self.browser.get_html(
            self.url,
            self.id,
        )

        performance_dates = self._performance_dates(html)
        soup = BeautifulSoup(
            html,
            "lxml",
        )

        result = ScrapeResult()

        result.theaters.append(
            TheaterRecord(
                self.name,
                self.city,
            )
        )

        if self.debug:
            print("\n========== CINEPLEX DEBUG ==========")
            print(f"Target date: {self.target_date}")
            print(f"HTML length: {len(html)}")

            ticket_links = soup.select(
                "a[href*='tickets.cineplex.de']"
            )

            print(
                f"Ticket links: {len(ticket_links)}"
            )

            print("====================================\n")

        # ---------------------------------------------------------
        # Find movie containers
        # ---------------------------------------------------------

        containers = self._movie_containers(
            soup
        )

        if self.debug:
            print(
                f"Cineplex movie containers: "
                f"{len(containers)}"
            )

        for container in containers:

            title = self._title(container)

            if (
                not title
                or len(title) < 2
                or self._bad_title(title)
            ):
                continue

            text = clean_text(
                container.get_text(
                    " ",
                    strip=True,
                )
            )

            # -----------------------------------------------------
            # Movie
            # -----------------------------------------------------

            movie = MovieRecord(
                title=title,
                duration=self._duration(text),
                genres=self._genres(text),
                age_group=self._fsk(text),
                poster_url=self._poster(container),
            )

            result.movies.append(movie)

            result.movie_theaters.append(
                MovieTheaterRecord(
                    title,
                    self.name,
                )
            )

            # -----------------------------------------------------
            # Parse showtimes
            # -----------------------------------------------------

            self._parse_showtimes(
                container,
                title,
                result,
                performance_dates,
            )

        self._parse_embedded_showtimes(
            html,
            result,
        )

        # ---------------------------------------------------------
        # Deduplicate
        # ---------------------------------------------------------

        result.movies = unique_by(
            result.movies,
            lambda x: x.title.casefold(),
        )

        result.movie_theaters = unique_by(
            result.movie_theaters,
            lambda x: (
                x.movie.casefold(),
                x.theater.casefold(),
            ),
        )

        result.screens = unique_by(
            result.screens,
            lambda x: (
                x.name.casefold(),
                x.theater.casefold(),
            ),
        )

        result.formats = unique_by(
            result.formats,
            lambda x: x.name.casefold(),
        )

        result.showtimes = unique_by(
            result.showtimes,
            lambda x: (
                x.movie.casefold(),
                x.theater.casefold(),
                x.date,
                x.start_time,
                x.screen.casefold(),
                x.language.casefold(),
                tuple(
                    sorted(x.formats)
                    if isinstance(x.formats, list)
                    else [x.formats]
                ),
            ),
        )

        if not result.showtimes:

            result.warnings.append(
                "Cineplex returned no showtimes in the published program. "
                "Check the rendered DOM or Cineplex structure."
            )

        return result

    # =============================================================
    # SHOWTIMES
    # =============================================================

    def _parse_showtimes(
        self,
        container,
        title,
        result,
        performance_dates=None,
    ):
        """
        Parse Cineplex's rendered movie block.

        Cineplex exposes several dates in the same page:

            SO 20.09.
            ...
            DO 24.09.
            ...
            FR 25.09.
            ...
            SA 26.09.

        We walk the DOM in document order and keep track of the
        current date.

        Ticket links for every date published in the rendered program are stored.
        """

        current_date = None
        current_year = self.target_date.year
        previous_month = None
        current_screen = ""
        current_context = ""
        performance_dates = performance_dates or {}

        # ---------------------------------------------------------
        # Walk all elements in document order.
        # ---------------------------------------------------------

        for element in container.find_all(
            [
                "a",
                "div",
                "span",
                "strong",
                "b",
                "p",
                "time",
                "h1",
                "h2",
                "h3",
                "h4",
            ]
        ):

            text = clean_text(
                element.get_text(
                    " ",
                    strip=True,
                )
            )

            if not text:
                continue

            # -----------------------------------------------------
            # DATE
            # -----------------------------------------------------

            parsed_date = self._parse_date(text, current_year)

            if parsed_date:
                if (
                    previous_month is None
                    and parsed_date.month < self.target_date.month
                ) or (
                    previous_month is not None
                    and previous_month - parsed_date.month > 6
                ):
                    current_year += 1
                    parsed_date = self._parse_date(text, current_year)

                current_date = parsed_date
                previous_month = current_date.month
                current_screen = ""
                current_context = ""

                if self.debug:
                    print(
                        f"[CINEPLEX DATE] "
                        f"{current_date}"
                    )

                continue

            # -----------------------------------------------------
            # SCREEN / SHOWTIME BLOCK
            # -----------------------------------------------------

            if (
                "Kino " in text
                or "Saal " in text
            ):

                screen = self._screen(text)

                if screen:
                    current_screen = screen
                    current_context = text

            # -----------------------------------------------------
            # ONLY actual ticket links
            # -----------------------------------------------------

            if element.name != "a":
                continue

            href = element.get("href")

            if not href:
                continue

            if not re.search(
                r"tickets\.cineplex\.de",
                href,
                re.I,
            ):
                continue

            # -----------------------------------------------------
            # Time
            # -----------------------------------------------------

            start_time = parse_time(
                text
            )

            if not start_time:
                continue

            # -----------------------------------------------------
            # We MUST know which date this belongs to.
            # -----------------------------------------------------

            performance_id = self._performance_id(href)
            show_date = performance_dates.get(performance_id)
            if show_date is None:
                show_date = current_date
            if show_date is None:
                continue

            # -----------------------------------------------------
            # Local showtime context
            # -----------------------------------------------------

            context = self._showtime_context(
                element,
                current_context,
            )

            # -----------------------------------------------------
            # Screen
            # -----------------------------------------------------

            screen = (
                self._screen(context)
                or current_screen
            )

            if screen:

                result.screens.append(
                    ScreenRecord(
                        screen,
                        self.name,
                    )
                )

            # -----------------------------------------------------
            # Language
            # -----------------------------------------------------

            language, original = (
                language_from_marker(
                    context
                )
            )

            # -----------------------------------------------------
            # Formats
            # -----------------------------------------------------

            formats = self._formats(
                context
            )

            for fmt in formats:

                result.formats.append(
                    FormatRecord(fmt)
                )

            # -----------------------------------------------------
            # Booking URL
            # -----------------------------------------------------

            booking_link = absolute_url(
                self.url,
                href,
            )

            # -----------------------------------------------------
            # Accessibility
            # -----------------------------------------------------

            wheelchair_accessible = bool(
                re.search(
                    r"barrierefrei",
                    context,
                    re.I,
                )
            )

            # -----------------------------------------------------
            # Showtime
            # -----------------------------------------------------

            result.showtimes.append(
                ShowtimeRecord(
                    movie=title,
                    booking_link=booking_link,
                    theater=self.name,
                    date=show_date,
                    start_time=start_time,
                    screen=screen,
                    original_version=original,
                    formats=formats,
                    price=None,
                    language=language,
                    wheelchair_accessible=(
                        wheelchair_accessible
                    ),
                )
            )

            if self.debug:

                print(
                    f"[SHOWTIME] "
                    f"{title} | "
                    f"{show_date} | "
                    f"{start_time} | "
                    f"{screen} | "
                    f"{booking_link}"
                )

    # =============================================================
    # DATE
    # =============================================================

    def _parse_date(
        self,
        text,
        year=None,
    ):
        """
        Parse:

            SO 20.09.
            DO 24.09.
            FR 25.09.
            SA 26.09.

        Only an exact date-heading match is accepted.
        """

        match = re.fullmatch(
            r"(?:MO|DI|MI|DO|FR|SA|SO)"
            r"\s+"
            r"(\d{1,2})\."
            r"(\d{1,2})"
            r"\.?",
            text.strip(),
            re.I,
        )

        if not match:
            return None

        day = int(
            match.group(1)
        )

        month = int(
            match.group(2)
        )

        year = year or self.target_date.year

        try:

            return date(
                year,
                month,
                day,
            )

        except ValueError:

            return None

    @staticmethod
    def _performance_dates(html):
        performance_dates = {}
        pattern = re.compile(
            r'performanceId\\":\\"([^"\\]+)\\",'
            r'\\"performanceDateAndTime\\":\\"'
            r'(\d{4}-\d{2}-\d{2})T'
        )
        for performance_id, date_text in pattern.findall(html):
            try:
                performance_dates[performance_id] = date.fromisoformat(date_text)
            except ValueError:
                continue
        return performance_dates

    def _parse_embedded_showtimes(self, html, result):
        events = re.compile(
            r'movieTitle\\":\\"(?P<title>.*?)(?=\\",)'
            r'|performanceId\\":\\"(?P<id>[^"\\]+)\\",'
            r'\\"performanceDateAndTime\\":\\"'
            r'(?P<datetime>\d{4}-\d{2}-\d{2}T[^"\\]+)',
            re.S,
        )
        existing_ids = {
            self._performance_id(showtime.booking_link)
            for showtime in result.showtimes
        }
        seen_ids = set()
        movies_by_title = {
            movie.title.casefold(): movie
            for movie in result.movies
        }
        current_title = ""

        for event in events.finditer(html):
            raw_title = event.group("title")
            if raw_title is not None:
                try:
                    current_title = json.loads(f'"{raw_title}"')
                except json.JSONDecodeError:
                    current_title = raw_title
                continue

            performance_id = event.group("id")
            if performance_id in seen_ids:
                continue
            seen_ids.add(performance_id)
            if performance_id in existing_ids or not current_title:
                continue

            center_index = html.rfind(
                "centerWinticketId",
                0,
                event.start(),
            )
            record_start = html.rfind("{", 0, center_index)
            record = html[
                record_start:event.end() + 300
            ]

            center_name = self._serialized_string(
                record,
                "centerName",
            )
            if (
                center_name
                and self.city
                and self.city.casefold() not in center_name.casefold()
            ):
                continue

            show_date_text = event.group("datetime")[:10]
            try:
                show_date = date.fromisoformat(show_date_text)
            except ValueError:
                continue

            start_time = parse_time(event.group("datetime"))
            if not start_time:
                continue

            title = clean_text(current_title)
            if not title:
                continue
            if title.casefold() not in movies_by_title:
                result.movies.append(MovieRecord(title=title))
                result.movie_theaters.append(
                    MovieTheaterRecord(title, self.name)
                )
                movies_by_title[title.casefold()] = result.movies[-1]

            auditorium = self._serialized_string(
                record,
                "auditoriumName",
            )
            screen = self._screen(auditorium) or clean_text(auditorium)
            if screen:
                result.screens.append(ScreenRecord(screen, self.name))

            release_capabilities = self._serialized_reference(
                html,
                record,
                "releaseCapabilities",
            )
            technical_capabilities = self._serialized_reference(
                html,
                release_capabilities,
                "technicalCapabilities",
            )
            formats = self._formats(
                " ".join(
                    (
                        release_capabilities,
                        technical_capabilities,
                        auditorium,
                    )
                )
            )
            if self._serialized_boolean(record, "isAtmos"):
                formats.append("ATMOS")
            if self._serialized_boolean(record, "fourdDbox"):
                formats.append("D-BOX")
            formats = list(dict.fromkeys(formats))
            result.formats.extend(
                FormatRecord(fmt)
                for fmt in formats
            )

            auditorium_capabilities = self._serialized_reference(
                html,
                record,
                "auditoriumCapabilities",
            )
            wheelchair_accessible = self._serialized_boolean(
                auditorium_capabilities,
                "auditoriumHasBarrierefrei",
            )
            language, original = language_from_marker(
                " ".join((record, release_capabilities))
            )
            center_order = self._serialized_string(
                record,
                "centerCineOrderNumber",
            )
            sellable = self._serialized_boolean(
                record,
                "performanceIsSellable",
            )
            booking_link = ""
            if sellable and center_order:
                booking_link = absolute_url(
                    "https://tickets.cineplex.de",
                    f"/checkout/{center_order}/{performance_id}",
                )

            result.showtimes.append(
                ShowtimeRecord(
                    movie=title,
                    booking_link=booking_link,
                    theater=self.name,
                    date=show_date,
                    start_time=start_time,
                    screen=screen,
                    original_version=original,
                    formats=formats,
                    price=None,
                    language=language,
                    wheelchair_accessible=wheelchair_accessible,
                )
            )

            if self.debug:
                print(
                    f"[CINEPLEX EMBEDDED SHOWTIME] "
                    f"{title} | {show_date} | {start_time} | "
                    f"{screen} | {booking_link}"
                )

    @staticmethod
    def _serialized_string(text, key):
        match = re.search(
            re.escape(key) + r'\\":\\"([^"\\]*)',
            text,
        )
        return match.group(1) if match else ""

    @classmethod
    def _serialized_reference(cls, html, text, key):
        reference = cls._serialized_string(text, key)
        if not reference.startswith("$"):
            return ""
        match = re.search(
            rf'(?:^|\\n|\n)\s*{re.escape(reference[1:])}:\s*',
            html,
        )
        if not match:
            return ""
        value = html[match.end():].lstrip()
        if value.startswith("{"):
            end = value.find("}")
        elif value.startswith("["):
            end = value.find("]")
        else:
            return ""
        return value[1:end] if end > 0 else ""

    @staticmethod
    def _serialized_boolean(text, key):
        match = re.search(
            re.escape(key) + r'\\":(true|false)',
            text,
        )
        return bool(match and match.group(1) == "true")

    @staticmethod
    def _performance_id(href):
        match = re.search(
            r"/checkout/[^/]+/([^/?#]+)",
            href or "",
            re.I,
        )
        return match.group(1) if match else ""

    # =============================================================
    # SHOWTIME CONTEXT
    # =============================================================

    @staticmethod
    def _showtime_context(
        element,
        current_context,
    ):
        """
        Get local context around the ticket link.

        We don't pass the entire movie container because that
        would contain every date and every showtime.
        """

        # Start with the current screen block.
        context = current_context

        # Walk a few parents looking for a useful local block.
        current = element

        for _ in range(4):

            if not current:
                break

            parent = current.parent

            if not parent:
                break

            text = clean_text(
                parent.get_text(
                    " ",
                    strip=True,
                )
            )

            if not text:
                current = parent
                continue

            # Don't let the context swallow the whole movie.
            if len(text) <= 500:

                if (
                    re.search(
                        r"\bKino\s+[A-Za-z0-9._-]+",
                        text,
                        re.I,
                    )
                    or re.search(
                        r"\bSaal\s+[A-Za-z0-9._-]+",
                        text,
                        re.I,
                    )
                ):
                    context = text
                    break

            current = parent

        return clean_text(
            f"{context} {element.get_text(' ', strip=True)}"
        )

    # =============================================================
    # MOVIE CONTAINERS
    # =============================================================

    @staticmethod
    def _movie_containers(
        soup
    ):

        cineplex_sections = []
        for node in soup.find_all(True):
            classes = node.get("class") or []
            if any(
                "screening-section" in class_name.casefold()
                and "__movie-" not in class_name
                for class_name in classes
            ) and node.select_one("h2") and node.select_one(
                "a[href*='tickets.cineplex.de']"
            ):
                cineplex_sections.append(node)

        if cineplex_sections:
            return cineplex_sections

        # Preserve the selected elements while removing duplicates.
        objects = []

        seen = set()

        for selector in (
            "article",
            "[class*='movie']",
            "[class*='Movie']",
            "[class*='film']",
            "[class*='Film']",
            "[class*='program']",
            "[class*='Program']",
            "main section",
        ):

            for node in soup.select(
                selector
            ):

                marker = id(node)

                if marker in seen:
                    continue

                seen.add(marker)

                objects.append(node)

        # Prefer the smallest useful containers.
        #
        # If a node contains another candidate that already
        # represents the movie, don't parse the larger parent.
        final = []

        for node in objects:

            contains_smaller = False

            for other in objects:

                if (
                    node is other
                    or other is node
                ):
                    continue

                if (
                    other in node.descendants
                    and CineplexScraper._looks_like_movie_container(other)
                ):
                    contains_smaller = True
                    break

            if not contains_smaller:
                final.append(node)

        return final

    @staticmethod
    def _looks_like_movie_container(
        node
    ):

        text = clean_text(
            node.get_text(
                " ",
                strip=True,
            )
        )

        return bool(
            re.search(
                r"\bFSK\s*\d+",
                text,
                re.I,
            )
            or re.search(
                r"\d{2,3}\s*['’]",
                text,
            )
        )

    # =============================================================
    # TITLE
    # =============================================================

    @staticmethod
    def _title(node):

        for selector in (
            "h1",
            "h2",
            "h3",
            "h4",
            "[class*='title']",
            "[class*='Title']",
            "[class*='film']",
            "[class*='Film']",
            "[class*='movie']",
            "[class*='Movie']",
        ):

            for element in node.select(
                selector
            ):

                text = clean_text(
                    element.get_text(
                        " ",
                        strip=True,
                    )
                )

                if (
                    text
                    and len(text) >= 2
                    and not CineplexScraper._bad_title(
                        text
                    )
                    and not re.fullmatch(
                        r"\d{1,2}:\d{2}",
                        text,
                    )
                ):

                    return text

        return ""

    # =============================================================
    # SCREEN
    # =============================================================

    @staticmethod
    def _screen(text):

        match = re.search(
            r"\bKino\s*"
            r"([A-Za-z0-9._-]+)",
            text,
            re.I,
        )

        if match:

            return (
                f"Kino {match.group(1)}"
            )

        match = re.search(
            r"\bSaal\s*"
            r"([A-Za-z0-9._-]+)",
            text,
            re.I,
        )

        if match:

            return (
                f"Saal {match.group(1)}"
            )

        return ""

    # =============================================================
    # FORMATS
    # =============================================================

    @staticmethod
    def _formats(text):

        upper = text.upper()

        formats = []

        for marker in (
            "D-BOX",
            "DOLBY ATMOS",
            "ATMOS",
            "DOLBY CINEMA",
            "IMAX",
            "4DX",
            "3D",
            "2D",
        ):

            if marker in upper:

                normalized = (
                    "ATMOS"
                    if marker == "DOLBY ATMOS"
                    else marker
                )

                if normalized not in formats:

                    formats.append(
                        normalized
                    )

        return formats or ["2D"]

    # =============================================================
    # DURATION
    # =============================================================

    @staticmethod
    def _duration(text):

        match = re.search(
            r"(\d{2,3})\s*['’]",
            text,
        )

        if match:

            return int(
                match.group(1)
            )

        match = re.search(
            r"(\d{2,3})\s*"
            r"(?:min|minuten)\b",
            text,
            re.I,
        )

        if match:

            return int(
                match.group(1)
            )

        return None

    # =============================================================
    # FSK
    # =============================================================

    @staticmethod
    def _fsk(text):

        match = re.search(
            r"\bFSK\s*(?:ab\s*)?(\d+)",
            text,
            re.I,
        )

        return (
            match.group(1)
            if match
            else ""
        )

    # =============================================================
    # GENRES
    # =============================================================

    @staticmethod
    def _genres(text):

        # Example:
        #
        # 183' FSK 12 Action / Abenteuer

        match = re.search(
            r"\bFSK\s*\d+\s+"
            r"(.+?)"
            r"(?=\s+(?:DO|FR|SA|SO|MO|DI|MI)\s+\d{1,2}\.\d{1,2}\.?)",
            text,
            re.I,
        )

        if match:

            return clean_text(
                match.group(1)
            )

        return ""

    # =============================================================
    # POSTER
    # =============================================================

    @staticmethod
    def _poster(node):

        img = node.select_one(
            "img"
        )

        if not img:
            return ""

        return (
            img.get("src")
            or img.get("data-src")
            or img.get("data-lazy-src")
            or img.get("data-original")
            or ""
        )

    # =============================================================
    # BAD TITLE
    # =============================================================

    @staticmethod
    def _bad_title(title):

        return bool(
            re.search(
                r"^(kinoprogramm|"
                r"alle filme|"
                r"filtern|"
                r"filter|"
                r"ticket|"
                r"tickets|"
                r"programm|"
                r"mehr|"
                r"details|"
                r"zurück|"
                r"menu)$",
                title.strip(),
                re.I,
            )
        )
