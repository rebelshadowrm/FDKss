"""Verify captured postconditions for an existing compatible Quartz plan."""
from quartz_loadout import compare_step_inventory, install_check, observed_inventory, project_replacement, validate, verify_step


def route_process_match(captures):
    """Compare known identities after validating the captures."""
    identities = [capture.get('process') for capture in captures]
    known = {(identity['pid'], identity['creation_filetime']) for identity in identities if identity is not None}
    if len(known) > 1:
        raise ValueError('Route crosses different game processes')
    return True if all(identity is not None for identity in identities) else None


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

    state = next((value for value in ('mismatched','incomplete') if any(c['state']==value for c in checks)), 'matched')
    return dict(format='fdkss.quartz-route-check', version=1, **scope, map_id=first['map_id'],
                same_process=route_process_match(captures),
                state=state, steps=checks, atomic=False)


def verify_party_step(game, step, before, after, tables, members):
    """Compare one declared party replacement and its shared stack changes."""
    character, index = step["char_id"], step["index"]
    member = str(character)
    outgoing, incoming = step["outgoing"], step["incoming"]
    initial_members, final_members = before["members"], after["members"]
    missing_members = sorted(members - (initial_members.keys() & final_members.keys()), key=int)
    slot_mismatches = []
    for key in sorted(initial_members.keys() & final_members.keys(), key=int):
        for position, (old, observed) in enumerate(zip(initial_members[key], final_members[key], strict=True)):
            desired = incoming if (key, position) == (member, index) else old["item_id"]
            if (observed["item_id"], observed["level"]) != (desired, old["level"]):
                slot_mismatches.append(dict(char_id=int(key), index=position, expected_item=desired,
                                            observed_item=observed["item_id"], expected_level=old["level"],
                                            observed_level=observed["level"]))
    observed_outgoing = initial_members[member][index]["item_id"] if member in initial_members else None
    install = None
    if incoming and member in initial_members:
        slots = initial_members[member]
        install = install_check(game, character, index, incoming, [slot["item_id"] for slot in slots],
                                slots[index]["level"], tables["definitions"].get(character, []),
                                tables["level_words"], tables["elements"], tables["duplicate_rules"],
                                tables["character_restrictions"])
    initial, final = map(observed_inventory, (before, after))
    stacks, unexpected = compare_step_inventory(initial, final, outgoing, incoming)
    planned = {step[direction]: step[direction + "_inventory_after"] for direction in ("outgoing", "incoming")
               if step[direction]}
    for stack in stacks:
        count = planned[stack["item_id"]]
        stack.update(planned_after=count, planned_matches=None if stack["after"] is None else stack["after"] == count)
    replacement = {"index": index, "before_item": outgoing, "after_item": incoming}
    fits, projection = project_replacement(replacement, initial.copy(), tables["stack_limits"], tables["elements"])
    checks = [fits, *[row[key] for row in stacks for key in ("matches", "planned_matches")]]
    if incoming:
        code = install["code"] if install is not None else None
        checks.append(None if code is None else code == 0)
    if observed_outgoing is not None:
        checks.append(observed_outgoing == outgoing)
    missing = bool(missing_members or member not in initial_members or member not in final_members)
    status = ("failed" if slot_mismatches or unexpected or False in checks else
              "unavailable" if missing or None in checks else "passed")
    return dict(status=status, char_id=character, index=index, outgoing=outgoing, incoming=incoming,
                observed_outgoing=observed_outgoing, slot_mismatches=slot_mismatches, missing_members=missing_members,
                inventory=stacks, unexpected_inventory_changes=unexpected, install=install,
                inventory_projection=projection)


def preview_party_rollback(game, observed_steps, captures, tables, members):
    """Check the reverse of each verified replacement against its captured endpoints."""
    steps, checks = [], []
    for index in range(len(observed_steps) - 1, -1, -1):
        forward = observed_steps[index]
        initial, changed = captures[index][0], captures[index + 1][0]
        step = dict(char_id=forward["char_id"], index=forward["index"],
                    outgoing=forward["incoming"], incoming=forward["outgoing"])
        stock = observed_inventory(initial)
        for direction in ("outgoing", "incoming"):
            item = step[direction]
            if item:
                step[f"{direction}_inventory_after"] = stock[item]
        checks.append(dict(verify_party_step(game, step, changed, initial, tables, members),
                           undoes_forward_step=index + 1))
        steps.append(step)
    return steps, checks
