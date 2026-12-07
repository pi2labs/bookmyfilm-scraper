from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from typing import Optional


@dataclass
class MovieRecord:
    title: str
    rating: Optional[Decimal] = None
    synopsis: str = ""
    duration: Optional[int] = None
    genres: str = ""
    age_group: str = ""
    release_date: Optional[date] = None
    poster_url: str = ""
    trailer_url: str = ""


@dataclass
class TheaterRecord:
    name: str
    city: str


@dataclass
class ScreenRecord:
    name: str
    theater: str


@dataclass
class FormatRecord:
    name: str


@dataclass
class MovieTheaterRecord:
    movie: str
    theater: str


@dataclass
class ShowtimeRecord:
    movie: str
    booking_link: str = ""
    theater: str = ""
    date: Optional[date] = None
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    screen: str = ""
    original_version: bool = False
    formats: list[str] = field(default_factory=list)
    price: Optional[Decimal] = None
    language: str = "Deutsch"
    wheelchair_accessible: bool = False


@dataclass
class ScrapeResult:
    movies: list[MovieRecord] = field(default_factory=list)
    theaters: list[TheaterRecord] = field(default_factory=list)
    screens: list[ScreenRecord] = field(default_factory=list)
    formats: list[FormatRecord] = field(default_factory=list)
    movie_theaters: list[MovieTheaterRecord] = field(default_factory=list)
    showtimes: list[ShowtimeRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
