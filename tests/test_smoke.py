from lookout import main


def test_smoke() -> None:
    assert callable(main)
