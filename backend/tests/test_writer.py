import pytest

from api.models import Concept
from api.services.writer import first_sentence, make_glossary


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A map is a rule. It has a domain.", "A map is a rule."),
        ("Is it a set?\n\nYes.", "Is it a set?"),
        ("It is 3.5 for $x = 0.1$. Then it falls.", "It is 3.5 for $x = 0.1$."),
        ("It has e.g. A, i.e. one. It is round.", "It has e.g. A, i.e. one."),
        ("See Fig. 3 of Dr. Ek. It is round.", "See Fig. 3 of Dr. Ek."),
        ("A CA is a grid. It has cells.", "A CA is a grid."),
        ('It is a "rule." It has a domain.', 'It is a "rule."'),
        ("映射是一个规则。它有定义域。", "映射是一个规则。"),
        ("No end", "No end"),
    ],
)
def test_first_sentence(text: str, expected: str) -> None:
    assert first_sentence(text) == expected


def test_glossary_has_short_descriptions_in_the_given_order() -> None:
    texts = {"Sum": "It adds\nnumbers. It is free.", "Set": "word " * 100}
    concepts = {
        f"c{number}": Concept(theme_id=1, title=title, description=text)
        for number, (title, text) in enumerate(texts.items())
    }
    first, second = make_glossary(concepts).splitlines()[1:]
    assert first == "[c0] Sum: It adds numbers."
    assert second.startswith("[c1] Set: word word")
    assert len(second) <= 210
    assert second.endswith("word [...]")
