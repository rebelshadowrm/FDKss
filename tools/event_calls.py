"""Find event declarations with candidate calls to a specified local function."""
import argparse
import hashlib

import event_index
import script_calls


# Limit retained results across programs as well as the work in each program.
MAX_SITES = 65_536
MAX_WORDS = 262_144


def inventory(data, *, game, scripts, callee, integer=None, event_id=None, function=None, value=None,
              typed_arguments=False, float_argument=None):
    """Group each site once by program and caller, preserving all table row coordinates."""
    if scripts is None or callee is None:
        raise ValueError('Expected a scenario directory and an exact local target')
    script_calls._validate_filters(None, callee, integer)
    typed = script_calls._typed_filters(typed_arguments, float_argument)
    report = event_index.inventory(data, game=game, scripts=scripts, event_id=event_id,
                                   function=function, value=value)
    rows = report.pop('rows')
    wanted = {row['script'] for row in rows if row['script']}

    # Re-enumerate exact children, including previously missing targets. Use
    # the same bytes for the declaration and the call even if a copy changed.
    paths = event_index._program_paths(scripts, wanted)
    if paths.keys() != report['script_sha256'].keys():
        raise ValueError('Scenario file selection changed during inspection')

    total = selected = words = 0
    remaining = event_index.MAX_TOTAL
    groups = {}
    for name, expected in report['script_sha256'].items():
        content = event_index._read(paths[name], min(event_index.MAX_SCRIPT, remaining))
        remaining -= len(content)
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError(f'Scenario changed during inspection: {name}.dat')
        calls = script_calls.inventory(content, callee=callee, integer=integer,
                                       typed_arguments=typed_arguments, float_argument=float_argument)
        total += calls['total_sites']
        selected += calls['selected_sites']
        words += sum(len(site['argument_words']) for site in calls['sites'])
        if selected > MAX_SITES or words > MAX_WORDS:
            raise ValueError('Call results exceed the search budget. Narrow the event or argument filters.')
        for site in calls['sites']:
            key = (name, site['caller_index'])
            if key not in groups:
                groups[key] = dict(script=name, caller=site['caller'], caller_index=site['caller_index'],
                                   rows=[], sites=[])
            groups[key]['sites'].append(site)

    without = []
    for row in rows:
        symbol = row['symbol']
        group = groups.get((row['script'], symbol['index'])) if symbol else None
        if group is None:
            without.append(row)
        else:
            group['rows'].append(row)

    matches = [g for g in groups.values() if g['rows']]
    others = [g for g in groups.values() if not g['rows']]
    report['filters'].update(callee=callee, integer=integer, **typed)
    report.update(format='fdkss.event-calls', version=2 if typed else 1,
                  total_sites=total, selected_sites=selected,
                  linked_sites=sum(len(g['sites']) for g in matches), linked_rows=len(rows) - len(without),
                  matches=matches, other_callers=others, rows_without_calls=without,
                  limits='Local immediate call candidates in the selected programs only. '
                         'Only exact event declarations are linked. Other callers have no selected row. '
                         'No proof of reachability, execution, argument meaning or order.')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    event_index._arguments(parser, scripts_required=True)
    parser.add_argument('--callee', required=True, help='Exact local target name')
    script_calls._argument_options(parser)
    args = parser.parse_args()
    report = event_index._export(parser, args, inventory, callee=args.callee, integer=args.integer,
                                 typed_arguments=args.typed_arguments, float_argument=args.float_argument)
    print(f"Linked {report['linked_sites']} of {report['selected_sites']} candidate calls "
          f"to {report['linked_rows']} of {report['selected_rows']} event rows in {args.output}")


if __name__ == '__main__':
    main()
