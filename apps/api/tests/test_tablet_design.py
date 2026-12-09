"""Tablet design (Dec 2026): the data behind the "i" buttons never reveals an answer."""
from lab import brains, content


def test_explanations_never_reveal_an_answer():
    leaks = brains.leak_terms()
    texts = [h.get("explain", "") for h in brains.knowledge()["hypotheses"].values()]
    texts += [c.get("info", "") for c in content.channel_index().values()]
    texts += [b.get("why", "") for b in brains.station("ST-MOT-VFD")["safety"]["briefing"]]
    texts += [i.get("info", "") for i in brains.station("ST-MOT-VFD")["station_check"]]
    assert all(texts)
    for text in texts:
        assert not any(t in text for t in leaks), text
