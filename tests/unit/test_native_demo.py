import os
from contextlib import contextmanager

import pytest

from tools import native_demo


@pytest.mark.skipif(os.name != "posix", reason="Native demo requires POSIX process controls.")
def test_demo_stops_postgres_and_skips_api_if_the_seed_fails(monkeypatch, tmp_path):
    actions = []

    @contextmanager
    def running_postgres(*_):
        actions.append("started postgres")
        try:
            yield
        finally:
            actions.append("stopped postgres")

    def fail_seed(*_):
        actions.append("attempted seed")
        raise RuntimeError("seed failed")

    monkeypatch.setattr(native_demo, "require_free_port", lambda *_: None)
    monkeypatch.setattr(native_demo, "running_postgres", running_postgres)
    monkeypatch.setattr(native_demo, "prepare_database", lambda *_: None)
    monkeypatch.setattr(native_demo, "prepare_demo_seed", fail_seed)
    monkeypatch.setattr(native_demo, "running_api", lambda *_: actions.append("started API"))

    with pytest.raises(RuntimeError, match="seed failed"):
        native_demo.run_demo(tmp_path, 55433, 8000)

    assert actions == ["started postgres", "attempted seed", "stopped postgres"]


def test_ports_must_be_distinct(monkeypatch):
    monkeypatch.setattr("sys.argv", ["demo-native.sh", "--no-monitoring"])
    monkeypatch.setenv("DATABASE_PORT", "8000")
    monkeypatch.setenv("API_PORT", "8000")

    with pytest.raises(SystemExit, match="different ports"):
        native_demo.main()
