import asyncio
from itertools import product

import pytest

from app import decide, sarvam
from app.decide import MOVES, haggle_target, next_move

PRICES = [None, 0, 100, 799, 800, 801, 5000]
SLOTS = [None, True, False]
BUDGETS = [None, 100, 800]
SPLITS = [dict(zip(MOVES, p)) for p in product([0.0, 0.1, 0.25, 0.3, 0.59, 0.6, 0.7, 1.0], repeat=4)
          if abs(sum(p) - 1) < 0.02]


def test_every_combination():
    seen = set()
    for price, slot_ok, budget, probs, used in product(PRICES, SLOTS, BUDGETS, SPLITS, range(4)):
        move, reason = next_move(price, slot_ok, budget, probs, used)
        seen.add(move)
        assert reason
        if move == "accept":
            assert price is not None and budget is not None and price <= budget and slot_ok is True
        if move == "haggle":
            assert used < 2
        if price is None or slot_ok is None:
            assert move == "clarify"
        elif max(probs.values()) < 0.6:
            assert move == "ask_user"
    assert len(SPLITS) > 20 and seen == {*MOVES, "clarify"}


def test_haggle_target():
    assert haggle_target(1000, None, 0) == 800
    assert haggle_target(1000, 700, 0) == 700
    assert haggle_target(655, 800, 1) == 580
    for price, budget, used in product(range(100, 3000, 37), [None, 500, 800], [0, 1]):
        target = haggle_target(price, budget, used)
        assert target < price and target % 10 == 0 and (budget is None or target <= budget)


def fake_prism(monkeypatch, answer):
    async def prism(state, questions):
        return answer
    monkeypatch.setattr(sarvam, "prism", prism)


QUOTES = {"a": {"shop": "A", "total": 700, "slot": "x"}, "b": {"shop": "B", "total": 500, "slot": "x"},
          "c": {"shop": "C", "total": 600, "slot": "x"}}


@pytest.mark.parametrize("probs,order", [
    ({"a": 0.7, "b": 0.2, "c": 0.1}, ["a", "b", "c"]), ({"a": 0.5, "b": 0.2, "c": 0.3}, ["b", "c", "a"])])
def test_choose_shop(monkeypatch, probs, order):
    fake_prism(monkeypatch, {"shop": probs})
    assert asyncio.run(decide.choose_shop({}, QUOTES))[0] == order


@pytest.mark.parametrize("p,line,booked", [
    (0.8, "जी पक्का", True), (0.79, "जी पक्का", False), (0.99, "हाँ पर 900 लगेंगे", False),
    (0.95, "हाँ 650, कल 11 बजे पक्का", True), (0.95, "हाँ 500 और 150 विज़िट, पक्का", True)])
def test_booking_needs_a_clear_yes(monkeypatch, p, line, booked):
    fake_prism(monkeypatch, {"confirmed": p})
    assert asyncio.run(decide.shop_confirmed("...", line, 650, (500, 150)))[0] is booked
