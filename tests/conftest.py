"""Session-wide test guards."""
import pytest

import cache_guard


@pytest.fixture(autouse=True)
def real_cache_unchanged(request):
    """Fail any test that changes the real cache/loopback/ (index.json or its file list)."""
    before = cache_guard.fingerprint()
    yield
    cache_guard.check_unchanged(before, cache_guard.fingerprint(), request.node.nodeid)
