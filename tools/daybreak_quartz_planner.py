"""Find additions that cover stored elemental requirements within supplied stock."""
from collections import Counter, deque


def plan_additions(shortfall, candidates, limit, *, budget=100_000):
    # Each state stores the best selection for its capped element totals.
    # An item is processed once, so later choices are identical for equal states.
    empty = (0,) * len(shortfall)
    states = {empty: ()}
    if shortfall == empty:
        return "passed", ()
    for item_id, stock, amounts in sorted(candidates):
        if stock == 0 or not any(amount and needed for amount, needed in zip(amounts, shortfall)):
            continue
        updated = states.copy()
        for covered, chosen in states.items():
            for copies in range(1, min(stock, limit - len(chosen)) + 1):
                if budget == 0:
                    return "unavailable", None
                budget -= 1
                after = tuple(min(needed, current + copies * amount)
                              for needed, current, amount in zip(shortfall, covered, amounts))
                if after == covered:
                    break
                selection = chosen + (item_id,) * copies
                other = updated.get(after)
                if other is None or (len(selection), selection) < (len(other), other):
                    updated[after] = selection
                if after == shortfall:
                    break
        states = updated
    if shortfall not in states:
        return "failed", None
    return "passed", states[shortfall]


def plan_shared_additions(requests, remaining_stock, *, equip_groups=None, equip_headroom=None, budget=100_000):
    """Allocate one inventory to ordered line requests, minimizing total additions."""
    active = [(line, shortfall, sorted(candidates), limit)
              for line, (shortfall, candidates, limit) in enumerate(requests) if any(shortfall)]
    result = [[] for _ in requests]
    if not active:
        return "passed", tuple(map(tuple, result))

    # Visit choices by total count. Fill lines in order and append item IDs in
    # ascending order so each allocation appears once and ties are stable.
    queue = deque([(0, active[0][1], ())])
    while queue:
        position, need, chosen = queue.popleft()
        line, _, candidates, limit = active[position]
        on_line = [item for destination, item in chosen if destination == line]
        if len(on_line) >= limit:
            continue
        used = Counter(item for _, item in chosen)
        equipped = Counter(group for destination, item in chosen for group in equip_groups[destination].get(item, ())) if equip_groups else {}
        for item, amounts in candidates:
            if budget == 0:
                return "unavailable", None
            budget -= 1
            if (on_line and item < on_line[-1]) or used[item] >= remaining_stock[item]:
                continue
            if equip_groups and any(equipped[group] >= equip_headroom[group] for group in equip_groups[line].get(item, ())):
                continue
            after = tuple(max(0, wanted - amount) for wanted, amount in zip(need, amounts))
            if after == need:
                continue
            selection = chosen + ((line, item),)
            if any(after):
                queue.append((position, after, selection))
            elif position + 1 < len(active):
                queue.append((position + 1, active[position + 1][1], selection))
            else:
                for destination, addition in selection:
                    result[destination].append(addition)
                return "passed", tuple(map(tuple, result))
    return "failed", None


def plan_indexed_additions(requests, remaining_stock, *, equip_groups=None, equip_headroom=None, budget=100_000):
    """Choose the fewest additions across ordered requests for indexed slots."""
    active = [(line, need, sorted(choices), limit)
              for line, (need, choices, limit) in enumerate(requests) if any(need)]
    result = [[] for _ in requests]
    if not active:
        return "passed", tuple(map(tuple, result))

    # Each edge adds one item. Ascending slot order visits each assignment
    # once and breaks equal-count ties by line, slot index, then item ID.
    pending = deque([(0, active[0][1], -1, 0, ())])
    while pending:
        position, need, previous_slot, count, chosen = pending.popleft()
        line, _, choices, limit = active[position]
        if count >= limit:
            continue
        used = Counter(item for _, _, item in chosen)
        equipped = Counter(group for destination, _, item in chosen for group in equip_groups[destination].get(item, ())) if equip_groups else {}
        for slot, item, contribution in choices:
            if budget == 0:
                return "unavailable", None
            budget -= 1
            if slot <= previous_slot or used[item] >= remaining_stock[item]:
                continue
            if equip_groups and any(equipped[group] >= equip_headroom[group] for group in equip_groups[line].get(item, ())):
                continue
            after = tuple(max(0, wanted - amount) for wanted, amount in zip(need, contribution, strict=True))
            if after == need:
                continue
            selection = (*chosen, (line, slot, item))
            if any(after):
                pending.append((position, after, slot, count + 1, selection))
            elif position + 1 < len(active):
                pending.append((position + 1, active[position + 1][1], -1, 0, selection))
            else:
                for destination, index, added in selection:
                    result[destination].append((index, added))
                return "passed", tuple(map(tuple, result))
    return "failed", None
