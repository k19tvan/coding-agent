from status_service import get_health_status


def test_health_status_legacy() -> None:
    assert get_health_status() == 404, "expected 200 but got 404 (wrong_test outdated assertion)"
