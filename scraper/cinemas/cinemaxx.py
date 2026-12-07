import re
from datetime import date
from datetime import timedelta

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
    parse_price,
    absolute_url,
    language_from_marker,
    unique_by,
)


API_BASE_URL = "https://www.cinemaxx.de/api/microservice"
CINEMA_ID = "1801"


class CinemaxxScraper(BaseCinemaScraper):
    id = "cinemaxx_muenchen"
    name = "Cinemaxx"
    city = "München"
    url = "https://www.cinemaxx.de/kinoprogramm/munchen/jetzt-im-kino"


    def scrape(self) -> ScrapeResult:
        result = ScrapeResult()
        result.theaters.append(TheaterRecord(self.name, self.city))
        self.http.session.post(
            f"{API_BASE_URL}/auth/token",
            timeout=self.http.timeout,
        ).raise_for_status()
        response = self.http.session.get(
            f"{API_BASE_URL}/showings/cinemas/{CINEMA_ID}/films",
            params={
                "minEmbargoLevel": 3,
                "includesSession": "true",
                "includeSessionAttributes": "true",
            },
            timeout=self.http.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        films = payload.get("result") if isinstance(payload, dict) else None
        if not isinstance(films, list):
            raise ValueError("Unexpected response from CinemaxX showtime API.")

        for film in films:
            if not isinstance(film, dict):
                raise ValueError("Unexpected film entry from CinemaxX showtime API.")

            title = clean_text(film.get("filmTitle"))
            if not title or self._bad_title(title):
                continue

            result.movies.append(MovieRecord(title=title))
            result.movie_theaters.append(
                MovieTheaterRecord(title, self.name)
            )

            groups = film.get("showingGroups") or []
            if not isinstance(groups, list):
                raise ValueError(
                    "Unexpected showing groups from CinemaxX showtime API."
                )
            for group in groups:
                if not isinstance(group, dict):
                    raise ValueError(
                        "Unexpected showing group from CinemaxX showtime API."
                    )
                try:
                    session_date = date.fromisoformat(
                        str(group.get("date", ""))[:10]
                    )
                except ValueError:
                    continue

                sessions = group.get("sessions") or []
                if not isinstance(sessions, list):
                    raise ValueError(
                        "Unexpected sessions from CinemaxX showtime API."
                    )
                for session in sessions:
                    if not isinstance(session, dict):
                        raise ValueError(
                            "Unexpected session entry from CinemaxX showtime API."
                        )

                    start_time = parse_time(session.get("startTime"))
                    if start_time is None:
                        continue

                    attributes = session.get("attributes") or []
                    if not isinstance(attributes, list):
                        raise ValueError(
                            "Unexpected session attributes from CinemaxX showtime API."
                        )
                    attribute_text = " ".join(
                        clean_text(
                            " ".join(
                                str(attribute.get(key) or "")
                                for key in ("name", "shortName", "value")
                            )
                        )
                        for attribute in attributes
                        if isinstance(attribute, dict)
                    )
                    language_attribute = next(
                        (
                            attribute
                            for attribute in attributes
                            if isinstance(attribute, dict)
                            and attribute.get("attributeType") == "Language"
                        ),
                        {},
                    )
                    language_marker = clean_text(
                        language_attribute.get("name")
                        or language_attribute.get("shortName")
                        or language_attribute.get("value")
                    )
                    language, original = language_from_marker(
                        language_marker or attribute_text
                    )
                    if (
                        language_marker
                        and language == "Deutsch"
                        and not re.search(
                            r"\b(?:deutsch|german|df)\b",
                            language_marker,
                            re.I,
                        )
                    ):
                        language = language_marker

                    screen = self._screen(session.get("screenName") or "")
                    formats = self._formats(attribute_text)
                    showtime = ShowtimeRecord(
                        movie=title,
                        booking_link=absolute_url(
                            self.url,
                            session.get("bookingUrl"),
                        ),
                        theater=self.name,
                        date=session_date,
                        start_time=start_time,
                        end_time=parse_time(session.get("endTime")),
                        screen=screen,
                        original_version=original,
                        formats=formats,
                        price=parse_price(session.get("formattedPrice")),
                        language=language,
                        wheelchair_accessible=bool(
                            session.get("wheelchairSeatAvailability")
                        ),
                    )
                    result.showtimes.append(showtime)
                    if screen:
                        result.screens.append(
                            ScreenRecord(screen, self.name)
                        )
                    result.formats.extend(
                        FormatRecord(fmt) for fmt in formats
                    )

        result.movies = unique_by(
            result.movies,
            lambda x: x.title.casefold()
        )

        result.movie_theaters = unique_by(
            result.movie_theaters,
            lambda x: (x.movie, x.theater)
        )

        result.screens = unique_by(
            result.screens,
            lambda x: (x.name, x.theater)
        )

        result.formats = unique_by(
            result.formats,
            lambda x: x.name
        )

        result.showtimes = unique_by(
            result.showtimes,
            lambda x: (
                x.movie,
                x.date,
                x.start_time,
                x.screen,
                x.language,
                tuple(x.formats),
            )
        )

        if not result.showtimes:
            result.warnings.append(
                "CinemaxX: no showtimes found in the published schedule."
            )

        return result

    # =============================================================
    # SESSION DATE
    # =============================================================

    def _session_date(self, element):
        """
        Find the nearest CinemaxX sessions__group-date belonging
        to this showtime.

        Example DOM concept:

            <div class="sessions__group">
                <div class="sessions__group-date">
                    Heute
                </div>

                ...
                <a>19:30</a>
            </div>

        or:

            <div class="sessions__group">
                <div class="sessions__group-date">
                    05.10.
                </div>

                ...
                <a>19:30</a>
            </div>
        """

        # ---------------------------------------------------------
        # First: find the nearest parent containing
        # .sessions__group-date
        # ---------------------------------------------------------

        parent = element

        for _ in range(10):

            parent = parent.parent

            if not parent:
                break

            date_node = parent.select_one(
                ".sessions__group-date"
            )

            if date_node:

                text = clean_text(
                    date_node.get_text(
                        " ",
                        strip=True,
                    )
                )

                parsed = self._parse_session_date(
                    text
                )

                if parsed:
                    return parsed

        # ---------------------------------------------------------
        # Fallback:
        #
        # Search previous date heading in document order.
        # ---------------------------------------------------------

        for previous in element.find_all_previous():

            if not previous.name:
                continue

            classes = previous.get(
                "class",
                [],
            )

            if (
                "sessions__group-date"
                not in classes
            ):
                continue

            text = clean_text(
                previous.get_text(
                    " ",
                    strip=True,
                )
            )

            parsed = self._parse_session_date(
                text
            )

            if parsed:
                return parsed

        return None

    # =============================================================
    # PARSE SESSION DATE
    # =============================================================

    def _parse_session_date(self, text):
        """
        Parse CinemaxX German date labels.

        Examples:

            Heute
            Morgen
            Morgen Mo 5 Okt
            Di 6 Okt
            Mi 7 Okt
            Do 8 Okt
            Fr 9 Okt
            Sa 10 Okt
            So 11 Okt

        The numeric day + German month is authoritative.
        The weekday is ignored for calculating the actual date.
        """

        text = clean_text(text)

        # ---------------------------------------------------------
        # HEUTE
        # ---------------------------------------------------------

        if re.search(
            r"\bheute\b",
            text,
            re.I,
        ):
            return self.target_date

        # ---------------------------------------------------------
        # MORGEN
        #
        # "Morgen" by itself means target_date + 1.
        #
        # If the text is:
        #
        #   Morgen Mo 5 Okt
        #
        # we still prefer the explicit "5 Okt" below.
        # ---------------------------------------------------------

        tomorrow = None

        if re.search(
            r"\bmorgen\b",
            text,
            re.I,
        ):
            from datetime import timedelta

            tomorrow = (
                self.target_date
                + timedelta(days=1)
            )

        # ---------------------------------------------------------
        # German month names
        #
        # Examples:
        #
        #   5 Okt
        #   6 Okt
        #   7 Oktober
        #   12 Dez
        # ---------------------------------------------------------

        month_names = (
            r"Jan(?:uar)?|"
            r"Feb(?:ruar)?|"
            r"Mär(?:z)?|"
            r"Maerz|"
            r"Apr(?:il)?|"
            r"Mai|"
            r"Jun(?:i)?|"
            r"Jul(?:i)?|"
            r"Aug(?:ust)?|"
            r"Sep(?:t|tember)?|"
            r"Okt(?:ober)?|"
            r"Nov(?:ember)?|"
            r"Dez(?:ember)?"
        )

        match = re.search(
            rf"\b(\d{{1,2}})\.?\s+"
            rf"({month_names})\b",
            text,
            re.I,
        )

        if match:

            day = int(
                match.group(1)
            )

            month_name = match.group(2)

            month = self._german_month(
                month_name
            )

            if month is None:
                return tomorrow

            # -----------------------------------------------------
            # Determine year.
            #
            # Usually target_date.year.
            #
            # Handle year rollover:
            #
            # target = 29 Dez 2026
            # page    = 2 Jan
            #
            # => 2 Jan 2027
            # -----------------------------------------------------

            year = self.target_date.year

            if (
                month < self.target_date.month
                and self.target_date.month - month > 6
            ):
                year += 1

            try:

                return date(
                    year,
                    month,
                    day,
                )

            except ValueError:

                return tomorrow

        # ---------------------------------------------------------
        # Numeric fallback
        #
        # Handles:
        #
        #   05.10.
        #   6.10.
        #   Di 6.10.
        # ---------------------------------------------------------

        match = re.search(
            r"\b(\d{1,2})\.(\d{1,2})\.?",
            text,
        )

        if match:

            day = int(
                match.group(1)
            )

            month = int(
                match.group(2)
            )

            year = self.target_date.year

            if (
                month < self.target_date.month
                and self.target_date.month - month > 6
            ):
                year += 1

            try:
                return date(
                    year,
                    month,
                    day,
                )

            except ValueError:

                return tomorrow

        # ---------------------------------------------------------
        # Morgen with no explicit date
        # ---------------------------------------------------------
        return tomorrow

    # =============================================================
    # SHOWTIME CONTEXT
    # =============================================================

    @staticmethod
    def _showtime_context(element):

        """
        Get a local context for screen/language/format/price.

        Do not use the entire movie container because it can
        contain several dates and showtimes.
        """

        current = element

        best = clean_text(
            element.get_text(
                " ",
                strip=True,
            )
        )

        for _ in range(4):

            current = current.parent

            if not current:
                break

            text = clean_text(
                current.get_text(
                    " ",
                    strip=True,
                )
            )

            if not text:
                continue

            if len(text) > 500:
                continue

            if (
                re.search(
                    r"\b(?:Kino|Saal)\s*[A-Za-z0-9-]+",
                    text,
                    re.I,
                )
                or re.search(
                    r"\b(?:2D|3D|IMAX|D-BOX|ATMOS)\b",
                    text,
                    re.I,
                )
            ):
                best = text
                break

            best = text

        return best

    # =============================================================
    # TITLE
    # =============================================================

    @staticmethod
    def _title(node):

        for selector in (
            "h1",
            "h2",
            "h3",
            "[class*='title']",
            "[class*='film']",
        ):

            el = node.select_one(
                selector
            )

            if el:

                text = clean_text(
                    el.get_text(
                        " ",
                        strip=True,
                    )
                )

                if (
                    text
                    and not re.search(
                        r"(kinoprogramm|filtern|ticket)",
                        text,
                        re.I,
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
            r"\b(?:Kino|Saal)\s*"
            r"([A-Za-z0-9-]+)",
            text,
            re.I,
        )

        return (
            f"Kino {match.group(1)}"
            if match
            else ""
        )

    # =============================================================
    # FORMATS
    # =============================================================

    @staticmethod
    def _formats(text):

        up = text.upper()

        found = []

        for marker in (
            "3D",
            "2D",
            "IMAX",
            "D-BOX",
            "ATMOS",
        ):

            if marker in up:
                found.append(marker)

        return found or ["2D"]

    # =============================================================
    # DURATION
    # =============================================================

    @staticmethod
    def _duration(node):

        text = clean_text(
            node.get_text(
                " ",
                strip=True,
            )
        )

        match = re.search(
            r"(\d{2,3})\s*"
            r"(?:min|minuten)\b",
            text,
            re.I,
        )

        return (
            int(match.group(1))
            if match
            else None
        )

    # =============================================================
    # FSK
    # =============================================================

    @staticmethod
    def _fsk(node):

        text = clean_text(
            node.get_text(
                " ",
                strip=True,
            )
        )

        match = re.search(
            r"FSK\s*"
            r"(?:ab\s*)?"
            r"(\d+)",
            text,
            re.I,
        )

        return (
            match.group(1)
            if match
            else ""
        )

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
                r"ticket)$",
                title,
                re.I,
            )
        )


        # =============================================================
    
    # =============================================================
    # GERMAN MONTH
    # =============================================================
    @staticmethod
    def _german_month(month_name):
        """
        Convert German month names/abbreviations to month numbers.

        Supports:
            Jan
            Januar
            Feb
            Februar
            Mär
            März
            Apr
            April
            Mai
            Jun
            Juni
            Jul
            Juli
            Aug
            August
            Sep
            Sept
            September
            Okt
            Oktober
            Nov
            November
            Dez
            Dezember
        """

        months = {
            "jan": 1,
            "januar": 1,

            "feb": 2,
            "februar": 2,

            "mär": 3,
            "märz": 3,
            "maerz": 3,

            "apr": 4,
            "april": 4,

            "mai": 5,

            "jun": 6,
            "juni": 6,

            "jul": 7,
            "juli": 7,

            "aug": 8,
            "august": 8,

            "sep": 9,
            "sept": 9,
            "september": 9,

            "okt": 10,
            "oktober": 10,

            "nov": 11,
            "november": 11,

            "dez": 12,
            "dezember": 12,
        }

        return months.get(
            month_name.lower().rstrip(".")
        )