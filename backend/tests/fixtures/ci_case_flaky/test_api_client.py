from api_client import fetch_user_profile


def test_fetch_user_profile() -> None:
    assert fetch_user_profile(1)["id"] == 1
