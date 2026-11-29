"""The weekly model's same-record head-to-head swap between neighbours in the predicted ranking."""
from __future__ import annotations

import numpy as np

from cfp.committee.model import h2h_adjacent_swaps


def _h2h(m: int, wins: list[tuple[int, int]]) -> np.ndarray:
    h = np.zeros((m, m))
    for w, l in wins:
        h[w, l], h[l, w] = 1, -1
    return h


def test_swaps_same_record_neighbours():
    # order 0,1,2,3; team 1 beat team 0 and both have 4 losses
    out = h2h_adjacent_swaps(np.array([0, 1, 2, 3]), _h2h(4, [(1, 0)]), np.array([4, 4, 2, 3]))
    assert out.tolist() == [1, 0, 2, 3]


def test_no_swap_when_records_differ_or_not_adjacent():
    losses = np.array([3, 4, 4, 4])
    assert h2h_adjacent_swaps(np.array([0, 1, 2, 3]), _h2h(4, [(1, 0)]), losses).tolist() == [0, 1, 2, 3]
    # team 3 beat team 1 with the same record, but they are two places apart
    assert h2h_adjacent_swaps(np.array([0, 1, 2, 3]), _h2h(4, [(3, 1)]), losses).tolist() == [0, 1, 2, 3]


def test_only_the_top_25_and_batched_draws():
    m = 30
    order = np.arange(m)
    h = _h2h(m, [(26, 25), (5, 4)])
    losses = np.zeros(m, int)
    out = h2h_adjacent_swaps(np.stack([order, order]), h, losses)
    assert out[0, 4] == 5 and out[0, 5] == 4          # inside the top 25: swapped
    assert out[0, 25] == 25 and out[0, 26] == 26      # 26th and 27th: left alone
    assert (out[0] == out[1]).all()


def test_a_chain_is_reversed():
    # sitting 0, 1, 2 with 1 beating 0 and 2 beating 1, all 8-4: becomes 2, 1, 0
    out = h2h_adjacent_swaps(np.array([0, 1, 2, 3]), _h2h(4, [(1, 0), (2, 1)]), np.array([4, 4, 4, 4]))
    assert out.tolist() == [2, 1, 0, 3]


def test_a_cycle_does_not_loop():
    # 0 beat 1, 1 beat 2, 2 beat 0, all with the same record
    out = h2h_adjacent_swaps(np.array([0, 1, 2]), _h2h(3, [(0, 1), (1, 2), (2, 0)]), np.array([2, 2, 2]))
    assert sorted(out.tolist()) == [0, 1, 2]
