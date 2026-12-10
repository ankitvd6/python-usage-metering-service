from datetime import date, timedelta
from unittest.mock import Mock

from tools import demo_seed


def seed_days(first_day, number_of_days):
    return {first_day + timedelta(days=offset) for offset in range(number_of_days)}


def test_existing_complete_seed_skips_seeder(monkeypatch):
    first_day = date(2026, 11, 10)
    existing_days = seed_days(first_day, 30) | {date(2026, 12, 15)}
    monkeypatch.setattr(demo_seed, "read_completed_seed_days", lambda _: existing_days)
    seeder = Mock()
    monkeypatch.setattr(demo_seed, "seed_database", seeder)

    assert demo_seed.prepare_demo_seed("local-db", date(2026, 12, 20)) == date(2026, 12, 10)
    seeder.assert_not_called()


def test_fresh_database_seeds_30_days_before_today(monkeypatch):
    today = date(2026, 12, 10)
    completed_days = seed_days(date(2026, 11, 10), 30)
    reader = Mock(side_effect=[set(), completed_days])
    seeder = Mock()
    monkeypatch.setattr(demo_seed, "read_completed_seed_days", reader)
    monkeypatch.setattr(demo_seed, "seed_database", seeder)

    assert demo_seed.prepare_demo_seed("local-db", today) == today
    seeder.assert_called_once_with("local-db", today, 30)


def test_partial_seed_resumes_its_original_window_after_midnight(monkeypatch):
    first_day = date(2026, 11, 10)
    reader = Mock(side_effect=[seed_days(first_day, 4), seed_days(first_day, 30)])
    seeder = Mock()
    monkeypatch.setattr(demo_seed, "read_completed_seed_days", reader)
    monkeypatch.setattr(demo_seed, "seed_database", seeder)

    assert demo_seed.prepare_demo_seed("local-db", date(2026, 12, 11)) == date(2026, 12, 10)
    seeder.assert_called_once_with("local-db", date(2026, 12, 10), 30)
