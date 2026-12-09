from importer import parse, parse_line


def test_escaped_quote():
    assert parse_line('a,"say ""hi""",b') == ["a", 'say "hi"', "b"]


def test_plain_and_blank_lines():
    assert parse("a,b\n\nc,d\n") == [["a", "b"], ["c", "d"]]


def test_empty_field():
    assert parse_line("a,,b") == ["a", "", "b"]
