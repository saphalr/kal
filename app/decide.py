"""Prism proposes, plain rules decide. Shopkeeper speech is untrusted: nothing said on a call can change these."""
from datetime import timedelta

from . import sarvam
from .hindi import numbers

MOVES = {
    "accept": "Good price for this budget and the time works",
    "haggle": "The time works but the price can likely come down",
    "next_shop": "Wrong time, refuses to move, or evasive",
    "ask_user": "The shop raised something only the customer can decide",
}
SURE = 0.6
CONFIRMED = 0.8
NEAR = timedelta(hours=2)


def near_miss(slot, start, end):
    """Not the time the customer asked for, but close enough that they may want it."""
    return bool(slot and start and end) and not start <= slot <= end and start - NEAR <= slot <= end + NEAR


def next_move(price, slot_ok, budget, probs, haggles_used, near=False):
    """Prism proposes, these rules decide. Returns (move, reason)."""
    if price is None or slot_ok is None:
        return "clarify", "price or time not known yet"
    top = max(probs, key=probs.get)
    can_haggle = haggles_used < 2
    can_accept = budget is not None and price <= budget and slot_ok
    if near and budget is not None:  # Prism walks away from any other time, even half an hour off and cheaper
        if price <= budget:
            return "ask_user", "within budget, but not the time asked for"
        return ("haggle" if can_haggle else "next_shop"), "over budget, and not quite the time asked for"
    if probs[top] < SURE:
        return "ask_user", "Prism is unsure"
    if top == "accept" and not can_accept:
        if budget is None:
            return "ask_user", "no budget was given"
        if slot_ok and can_haggle:
            return "haggle", "over budget"
        return "next_shop", "over budget or wrong time"
    if top == "haggle" and not can_haggle:
        return ("accept" if can_accept else "next_shop"), "haggle limit reached"
    return top, "Prism"


def haggle_target(price, budget, haggles_used):
    offer = price * (0.8 if haggles_used == 0 else 0.9)
    if budget is not None:
        offer = min(offer, budget)
    return int(offer // 10 * 10)


async def ask_prism_move(state):
    answers = await sarvam.prism(state, {"move": {
        "type": "choice", "instructions": "You are booking a home service by phone for a customer. "
        "What should the caller do next with this shop's latest quote? The total already includes any visit charge. "
        "A good caller haggles on a first quote, accepts once the shop has come down or is cheap and the total fits the budget, "
        "and leaves when the shop will not move and is still over budget.", "criteria": MOVES}})
    return answers["move"]


async def choose_shop(task, quotes):
    """quotes: {shop_id: {"shop", "total", "slot"}}. Returns (shop ids, best first; probabilities or None)."""
    by_price = sorted(quotes, key=lambda s: quotes[s]["total"])
    if len(quotes) < 2:
        return by_price, None
    probs = (await sarvam.prism({"task": task, "quotes": quotes}, {"shop": {
        "type": "choice", "instructions": "Every quote here fits the customer's time and budget. Which one should be booked? "
        "A clearly lower total price wins, unless the difference is small.",
        "criteria": {s: f"{q['shop']}: {q['total']} rupees in total, {q['slot']}" for s, q in quotes.items()}}}))["shop"]
    top = max(probs, key=probs.get)
    if probs[top] >= SURE:
        by_price.sort(key=lambda s: s != top)  # stable: the rest stay cheapest first
    return by_price, probs


async def shop_confirmed(kal_line, shop_line, total, parts=()):
    """Returns (booked, probability). `parts` are other true amounts, such as the visit charge inside the total."""
    p = (await sarvam.prism({"caller": kal_line, "shopkeeper": shop_line}, {"confirmed": {
        "type": "noul", "instructions": "Did the shopkeeper clearly confirm this price and this time?",
        "criteria": {"true": "A clear yes to both, with no new condition",
                     "false": "Vague, a question, a refusal, or a different price or time"}}}))["confirmed"]
    new_amount = any(n >= 50 and n not in (total, *parts) for n in numbers(shop_line))
    return p >= CONFIRMED and not new_amount, p
