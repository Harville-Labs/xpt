import pytest

from foreman.duration import BadDuration, parse_duration, show_duration


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("45m", 45),
        ("2h", 120),
        ("1h30m", 90),
        ("1d", 480),
        ("0.5d", 240),
        ("2.3h", 138),
        ("0.375h", 23),
    ],
)
def test_durations_are_whole_minutes(text, minutes):
    assert parse_duration(text) == minutes


@pytest.mark.parametrize("text", ["", "h", "90", "1h 30m", "-2h"])
def test_other_text_is_not_a_duration(text):
    with pytest.raises(BadDuration):
        parse_duration(text)


def test_durations_are_shown_in_hours():
    assert [show_duration(minutes) for minutes in (0, 45, 60, 605)] == ["0m", "45m", "1h", "10h05m"]
