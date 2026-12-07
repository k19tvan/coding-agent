from cache_worker import connect_cache


def test_connect_cache() -> None:
    assert connect_cache() is True
