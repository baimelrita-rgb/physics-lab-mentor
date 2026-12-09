"""UI plan wave 3: the glossary never gives an answer away."""
from lab import brains, content


def test_glossary_never_contains_a_leak_term():
    terms = brains.leak_terms()
    text = " ".join(f"{g['term']} {g['def']}" for g in content.glossary())
    assert not [w for w in terms if w in text]
