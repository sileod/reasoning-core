import random

from reasoning_core.tasks.tracking import ReferenceTracking


def test_swap_moves_exchange_single_occupants():
    placement = {"b1": "x1", "b2": "x2", "b3": "x3"}

    moves, resolved, affected = ReferenceTracking()._do_moves(
        placement, list(placement), ["x1", "x2", "x3"],
        n_steps=1, bulk_p=0.0, pronoun_p=0.0, swap_p=1.0, followed="b1",
        swap_carry_p=1.0, bulk_carry_p=1.0, bulk_to_empty_p=0.0,
    )

    assert moves == resolved
    assert moves[0].startswith("Swap the balls in ")
    assert sorted(placement.values()) == ["x1", "x2", "x3"]
    assert placement != {"b1": "x1", "b2": "x2", "b3": "x3"}
    assert len(affected) == 2
    assert affected < set(placement)


def test_tracking_targets_prefer_affected_balls_but_keep_controls():
    state = random.getstate()
    try:
        random.seed(0)
        task = ReferenceTracking()
        balls = ["b1", "b2", "b3", "b4"]
        affected = {"b1", "b2"}
        targets = [task._tracking_target(balls, affected, 0.8, followed="b1") for _ in range(1000)]
        affected_rate = sum(target in affected for target in targets) / len(targets)

        assert 0.75 < affected_rate < 0.85
        assert set(targets) == {"b1", "b3", "b4"}
    finally:
        random.setstate(state)


def test_long_stories_need_more_than_one_move():
    random.seed(0)
    task, mention, bulk = ReferenceTracking(), [], []
    while len(mention) < 300:
        m = task.generate_example(level=6, max_tokens=0).metadata
        if m.family == "track":
            box = m.initial_placement[m.target]
            for move in m.resolved_moves:
                if move.startswith(f"Move {m.target} "):
                    box = move.rstrip(".").split()[-1]
            mention.append(box == m.final_placement[m.target])
            last = [move for move in m.resolved_moves if "all contents" in move][-1:]
            bulk += [move.rstrip(".").split()[-1] == m.final_placement[m.target] for move in last]
    assert sum(mention) / len(mention) < 0.5
    assert sum(bulk) / len(bulk) < 0.5


def test_size_facts_do_not_start_with_the_larger_ball():
    random.seed(0)
    task, first = ReferenceTracking(), []
    while len(first) < 60:
        m = task.generate_example(level=2, max_tokens=0).metadata
        if m.family == "logical_winograd":
            pair = (m.dock.larger, m.dock.smaller)
            first.append(next(b for x, _, y in m.size_facts for b in (x, y) if b in pair) == m.dock.larger)
    assert 0.3 < sum(first) / len(first) < 0.7
