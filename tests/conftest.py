import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest


SAMPLE_BOOTSTRAP = {
    "version": "1.0",
    "publication": "2026-01-01T00:00:00Z",
    "services": [
        [["com", "net"], ["https://rdap.verisign.com/com/v1/"]],
        [["org"], ["https://rdap.publicinterestregistry.org/rdap/"]],
    ],
}


def sample_rdap_response(expiration_dates, status=None, last_changed=None):
    events = [{"eventAction": "registration", "eventDate": "2020-01-01T00:00:00Z"}]
    for d in expiration_dates:
        events.append({"eventAction": "expiration", "eventDate": d})
    if last_changed:
        events.append({"eventAction": "last changed", "eventDate": last_changed})
    return {
        "objectClassName": "domain",
        "ldhName": "example.com",
        "status": status if status is not None else ["active"],
        "events": events,
    }


class FakeResponse:
    def __init__(self, status, body: bytes):
        self.status = status
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def make_response():
    def _make(status=200, json_body=None, raw_body: bytes = None):
        body = raw_body if raw_body is not None else json.dumps(json_body or {}).encode("utf-8")
        return FakeResponse(status, body)
    return _make
