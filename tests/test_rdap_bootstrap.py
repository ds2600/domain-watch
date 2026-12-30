import json
import os
import time
from unittest import mock

import pytest

from domain_expiry_watch import rdap
from conftest import SAMPLE_BOOTSTRAP


def test_fresh_fetch_writes_cache(tmp_path, make_response):
    cache_path = str(tmp_path / "bootstrap.json")
    body = json.dumps(SAMPLE_BOOTSTRAP).encode("utf-8")

    with mock.patch("urllib.request.urlopen", return_value=make_response(200, raw_body=body)):
        result = rdap.load_bootstrap(cache_path, cache_hours=24, timeout=5)

    assert result["com"] == ["https://rdap.verisign.com/com/v1/"]
    assert result["org"] == ["https://rdap.publicinterestregistry.org/rdap/"]
    assert os.path.isfile(cache_path)


def test_stale_cache_used_on_fetch_failure(tmp_path, caplog):
    cache_path = str(tmp_path / "bootstrap.json")
    with open(cache_path, "w") as f:
        json.dump(SAMPLE_BOOTSTRAP, f)
    old_time = time.time() - 48 * 3600
    os.utime(cache_path, (old_time, old_time))

    with mock.patch("urllib.request.urlopen", side_effect=OSError("network down")):
        with caplog.at_level("WARNING", logger="domain_expiry_watch"):
            result = rdap.load_bootstrap(cache_path, cache_hours=24, timeout=5)

    assert result["com"] == ["https://rdap.verisign.com/com/v1/"]
    assert any("stale cache" in r.message for r in caplog.records)


def test_no_cache_and_fetch_failure_raises(tmp_path):
    cache_path = str(tmp_path / "bootstrap.json")

    with mock.patch("urllib.request.urlopen", side_effect=OSError("network down")):
        with pytest.raises(rdap.BootstrapUnavailableError):
            rdap.load_bootstrap(cache_path, cache_hours=24, timeout=5)


def test_fresh_cache_skips_fetch(tmp_path):
    cache_path = str(tmp_path / "bootstrap.json")
    with open(cache_path, "w") as f:
        json.dump(SAMPLE_BOOTSTRAP, f)

    with mock.patch("urllib.request.urlopen") as mocked:
        result = rdap.load_bootstrap(cache_path, cache_hours=24, timeout=5)
        mocked.assert_not_called()

    assert result["com"] == ["https://rdap.verisign.com/com/v1/"]
