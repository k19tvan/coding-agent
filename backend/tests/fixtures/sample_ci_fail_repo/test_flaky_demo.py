def test_flaky_connection_timeout() -> None:
    raise TimeoutError("connection timed out (intermittent flaky test)")
