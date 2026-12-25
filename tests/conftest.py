import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import config
import store


@pytest.fixture(autouse=True)
def private_folder(tmp_path, monkeypatch):
    """Each test gets its own empty database, logs and settings. No test touches real mail or keys."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    for key in config.KEYS:
        monkeypatch.delenv(key, raising=False)
    store.setup()
    return tmp_path


@pytest.fixture
def finshots():
    """One newsletter with one article."""
    from datetime import datetime, timezone
    from clean import clean_html
    source = store.upsert_source("mail", "morning@finshots.in", "Finshots", verdict="reading", selected=1)
    store.add_article(source, "m1", "Why an ice cream maker wants a rival", datetime.now(timezone.utc).isoformat(), "",
                      clean_html("<p>The company will buy 64% of the brand for 430 crore. " + "It grew fast. " * 60 + "</p>"))
    return store.article(1)
