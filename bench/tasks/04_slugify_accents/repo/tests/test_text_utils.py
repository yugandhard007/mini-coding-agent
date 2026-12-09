from text_utils import slugify


def test_accents():
    assert slugify("Crème Brûlée") == "creme-brulee"


def test_plain():
    assert slugify("Hello World") == "hello-world"
