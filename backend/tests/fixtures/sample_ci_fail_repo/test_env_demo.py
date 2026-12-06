def test_missing_dependency() -> None:
    import nonexistent_demo_dependency_pkg  # noqa: F401
