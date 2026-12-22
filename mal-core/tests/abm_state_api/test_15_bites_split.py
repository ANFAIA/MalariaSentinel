"""The bites of the day split by host (the transmission block of read_summary, added for the bites chart of the page).

The split is additive: `bites` stays the total of the day, `bites_human` and `bites_animal` add up to it, and they
agree with the bite list of the same day (read_bites: a bite on a person names the person, one on an animal says
"animal").
"""
from abm_state_dsl import *  # noqa: F401,F403


def test_bites_split_by_host_adds_up_and_agrees_with_the_bite_list(w):
    given_transmission_active(w)
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    bites = when_read(w, "picaduras")["items"]
    assert bites, "precondition: the last day has bites"
    tx = w.sut._engines[w.main].read_summary()["transmission"]
    assert tx["bites"] == len(bites)
    assert tx["bites_human"] == sum(1 for b in bites if b["person"] != "animal")
    assert tx["bites_animal"] == sum(1 for b in bites if b["person"] == "animal")
    assert tx["bites_human"] + tx["bites_animal"] == tx["bites"]
