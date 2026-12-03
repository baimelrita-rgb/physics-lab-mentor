"""The flow skeleton: one uniform flow for every inquiry exercise (docs/21, section 6)."""
from .loader import archetype, archetypes, exercise, exercises, is_inquiry  # noqa: F401
from .session import PHASES, FlowError, FlowSession  # noqa: F401


def _register():
    from .. import registry
    for step in ("choose_signals", "predict", "capture", "await_change", "hypothesize", "plan_test", "run_test",
                 "verify", "conclude", "transfer", "recheck"):
        registry.implement("step", step, FlowSession)
    for action in ("set_control", "wait", "reveal_source"):
        registry.implement("action", action, FlowSession)
    registry.implement("verify", "window", FlowSession)
    registry.implement("verify", "pair", FlowSession)
    for trig in ("transition_point", "two_variables", "test_without_prediction", "result_arrived",
                 "guess_without_evidence", "single_signal_reason", "missing_info", "after_trip_only", "mismatch_pair",
                 "claims_name", "overclaim"):
        registry.implement("trigger", trig, FlowSession)


_register()
