from src.parser import parse


def test_parse_basic():
    assert parse(["a=1", "b=2"]) == {"a": "1", "b": "2"}
