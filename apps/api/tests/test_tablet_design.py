"""Tablet design (Dec 2026): the station check values from the starting point, and the data behind the "i" buttons."""
from lab import brains, content
from lab.setup import station_check


def test_check_items_come_from_the_starting_point():
    items = {i["key"]: i for i in station_check("EX-01")}
    assert items["f_drive_hz"]["expect"] == "50 Hz"          # operating point B
    assert items["speed_rpm"]["expect"] == "≈ 1,468 rpm"
    assert items["torque_nm"]["expect"] == "0.65 N·m"       # a setting on that channel
    assert items["motor_temp_c"]["expect"] == "≈ 37 °C"     # a fixed value in the station brain
    assert all(i["info"] and i["display"] for i in items.values())
    assert {i["key"]: i["expect"] for i in station_check("EX-03")}["f_drive_hz"] == "25 Hz"   # operating point A


def test_explanations_never_reveal_an_answer():
    leaks = [t for k in content.answer_key().values() for t in k.get("leak_terms", [])]
    texts = [h.get("explain", "") for h in brains.knowledge()["hypotheses"].values()]
    texts += [c.get("info", "") for c in content.channel_index().values()]
    texts += [b.get("why", "") for b in brains.station("ST-MOT-VFD")["safety"]["briefing"]]
    texts += [i.get("info", "") for i in brains.station("ST-MOT-VFD")["station_check"]]
    assert all(texts)
    for text in texts:
        assert not any(t in text for t in leaks), text
