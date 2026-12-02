"""docs/23, stage 2: the closed expression language of content files."""
import pytest

from lab.expr import ExprError, evaluate, names


def test_arithmetic_names_and_functions():
    env = {"frequency": 35, "poles": 4, "slip_rpm": 32}
    assert evaluate("120.0 * frequency / poles - slip_rpm", env) == 1018
    assert evaluate("max(1, 2) if frequency > 30 else 0", env) == 2
    assert evaluate(7, env) == 7 and evaluate("L1", env) == "L1"        # a level is a value, not a variable
    assert names("sync_speed - slip_rpm + sqrt(x)") == {"sync_speed", "slip_rpm", "x"}


@pytest.mark.parametrize("src", ["__import__('os')", "a.b", "open('x')", "[1, 2]", "lambda: 1", "x + y"])
def test_anything_else_is_refused(src):
    with pytest.raises(ExprError):
        evaluate(src, {"x": 1, "a": object()})
