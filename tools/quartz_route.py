"""Verify captured postconditions for an existing compatible Quartz plan."""
from quartz_loadout import validate, verify_step


def verify_route(plan, captures, elements):
    route = plan.get('compatible_rearrangement') if isinstance(plan, dict) else None
    if (not isinstance(route, dict) or plan.get('format') != 'fdkss.quartz-preview' or
            type(plan.get('version')) is not int or plan['version'] != 1 or route.get('fits') is not True or
            not isinstance(route.get('steps'), list) or not route['steps']):
        raise ValueError('Expected a compatible Quartz preview with one or more steps')
    steps = route['steps']
    if len(captures) != len(steps) + 1:
        raise ValueError('Supply one capture before the route and one after each planned step')
    first = captures[0]
    validate(first)
    scope = {key:first[key] for key in ('game', 'build_sha256', 'char_id')}
    if any(type(plan.get(key)) is not type(value) or plan[key] != value for key, value in scope.items()):
        raise ValueError('Preview uses a different game, build or character')
    checks = []
    for number, (step, before, after) in enumerate(zip(steps, captures, captures[1:]), 1):
        if (not isinstance(step, dict) or
                any(type(step.get(name)) is not int for name in ('index','outgoing','incoming'))):
            raise ValueError(f'Invalid planned Quartz step {number}')
        current = verify_step(before, after, step['index'], step['incoming'], elements)
        if current['outgoing'] != step['outgoing']:
            raise ValueError(f'Planned outgoing item differs at step {number}')
        planned_stocks = {}
        for direction in ('outgoing','incoming'):
            item = step[direction]
            if item:
                stock = step.get(direction+'_inventory_after')
                if type(stock) is not int or not 0 <= stock <= 65535:
                    raise ValueError(f'Invalid planned stack after step {number}')
                planned_stocks[item] = stock
        for stack in current['inventory']:
            planned = planned_stocks[stack['item_id']]
            after_count = stack['after']
            stack.update(planned_after=planned, planned_matches=None if after_count is None else after_count==planned)
        if any(stack['planned_matches'] is False for stack in current['inventory']):
            current['state'] = 'mismatched'
        current['step'] = number
        checks.append(current)

    identities = [capture.get('process') for capture in captures]
    known = {(identity['pid'], identity['creation_filetime']) for identity in identities if identity is not None}
    if len(known) > 1:
        raise ValueError('Route crosses different game processes')
    state = next((value for value in ('mismatched','incomplete') if any(c['state']==value for c in checks)), 'matched')
    return dict(format='fdkss.quartz-route-check', version=1, **scope, map_id=first['map_id'],
                same_process=True if all(identity is not None for identity in identities) else None,
                state=state, steps=checks, atomic=False)
