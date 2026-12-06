def fetch_user_profile(user_id: int) -> dict[str, int]:
    raise TimeoutError(f"connection timed out while fetching user {user_id} (intermittent flaky test)")
