from scraper.utils import parse_time, language_from_marker, parse_price


def test_parse_time():
    assert str(parse_time("19:30")) == "19:30:00"


def test_language():
    assert language_from_marker("20:15OmU") == ("OmU", True)
    assert language_from_marker("19:30DF") == ("Deutsch", False)


def test_price():
    assert str(parse_price("ab 9,49 €")) == "9.49"
