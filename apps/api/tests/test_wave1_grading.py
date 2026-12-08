"""Improvement plan wave 1 · a rubric teachers can trust (A4, L1, L2). M-01 ("the frequency dropped") landed on
the best group; the classifier's fixed layer must respect a negation."""
import pytest


@pytest.mark.parametrize("text,m01", [
    ("התדר ירד", True), ("המהירות ירדה כי התדר ירד", True),
    ("התדר לא ירד, המומנט עלה", False), ("המהירות ירדה, התדר נשאר 50 הרץ", False),
])
def test_m01_respects_negation(text, m01):
    from lab.ai_provider import says_frequency_dropped
    assert says_frequency_dropped(text) is m01
