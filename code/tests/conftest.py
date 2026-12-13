import pytest

import config
from data.brief_loader import get_brief
from data.database import Database
from data.repository import open_case
from data.request_loader import load_requests


@pytest.fixture(scope="session")
def db():
    d = Database()
    yield d
    d.close()


@pytest.fixture(scope="session")
def scored():
    return load_requests(config.REQUESTS_CSV)


@pytest.fixture(scope="session")
def samples():
    return load_requests(config.SAMPLE_REQUESTS_CSV)


@pytest.fixture(scope="session")
def all_requests(scored, samples):
    return scored + samples


@pytest.fixture(scope="session")
def bundles(db, all_requests):
    return {r.case_id: open_case(db, r).build_raw_bundle() for r in all_requests}


@pytest.fixture(scope="session")
def request_by_id(all_requests):
    return {r.case_id: r for r in all_requests}


def test_brief_cache_is_shared():
    assert get_brief("campaign_02") is get_brief("campaign_02")
