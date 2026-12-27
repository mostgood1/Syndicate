from syndicate.features.scenario import hedge as H


def test_the_tonight_numbers():
    f = H.hedge_numbers(125, -125, +130)                       # $125 on the under at -125, over at +130
    assert round(f["hedge_stake"]) == 98 and round(f["if_bet_wins"]) == 2 and round(f["if_hedge_wins"]) == 2
    half = H.hedge_numbers(125, -125, +130, 0.5)
    assert round(half["hedge_stake"]) == 49 and round(half["if_bet_wins"]) == 51 and round(half["if_hedge_wins"]) == -61


def test_q4_hedge_is_recommended_and_stays_recommended():
    a = H.advise(125, -125, 0.5, +140, None, key=((17, 10), 140))
    assert a["action"] == "hedge" and "$94" in a["text"] and "+$6" in a["text"]
    b = H.advise(125, -125, 0.4, +140, a, key=((17, 10), 140))                 # a drive later, same score and price: not reversed
    assert b is a
    c = H.advise(125, -125, 0.4, +100, a, key=((17, 10), 100))                 # the price moved: advice is recomputed
    assert c is not a


def test_even_out_price_and_the_books_chance_caps_ours():
    assert H.even_out_price(-125) == 125
    assert H.usable_chance(0.60, 0.52) == 0.52 and H.usable_chance(0.40, 0.52) == 0.40
    m = H.middle_numbers(125, -125, +130)
    assert round(m["both_win"]) == round(100 + 97.8 * 1.3)
