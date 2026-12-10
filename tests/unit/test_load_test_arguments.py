import pytest

from tools.load_test import parse_arguments


def test_direct_benchmark_keeps_its_existing_defaults():
    arguments = parse_arguments([])

    assert (arguments.duration, arguments.events_per_second, arguments.reads_per_second) == (
        60,
        120,
        10,
    )
    assert arguments.arrival_wave_size == 1
    assert arguments.output is None


def test_overrides_keep_other_values_from_the_selected_profile():
    arguments = parse_arguments(
        ["--profile", "hot-member", "--duration", "10", "--events-per-second", "250"]
    )

    assert arguments.duration == 10
    assert arguments.events_per_second == 250
    assert arguments.reads_per_second == 100
    assert arguments.write_profile == "hot-member"


def test_zero_duration_is_rejected():
    with pytest.raises(SystemExit) as error:
        parse_arguments(["--profile", "burst", "--duration", "0"])

    assert error.value.code == 2
