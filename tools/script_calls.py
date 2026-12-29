"""Find candidate local calls with immediate arguments in a copied #scp program."""
import argparse
from decimal import Decimal, InvalidOperation
import json
import math
import os
from pathlib import Path
import struct

import compile_script
import event_index
import script_sdk


MAX_SITES = 65_536
MAX_WORDS = 262_144
MAX_PREFIXES = 1_048_576
PUSH = b'\x00\x04'
CALL = 12


def _ranges(data, program):
    """Bound the search by adjacent entries, excluding known metadata and names."""
    functions = program['functions']
    if not functions:
        return
    ordered = sorted(functions, key=lambda f: f['code_offset'])
    first = ordered[0]['code_offset']
    end = len(data)
    table, count, variables, inputs, outputs = struct.unpack_from('<5I', data, 4)

    def before_code(offset, size):
        if size and offset + size > first:
            raise ValueError('Function code overlaps or precedes program metadata')

    def name_boundary(tag, name):
        start = tag & 0x3fffffff
        if start < first:
            before_code(start, len(name.encode('utf-8')) + 1)
            return len(data)
        return start

    before_code(table, count * 32)
    before_code(variables, (inputs + outputs) * 8)
    for variable in program['variable_records']:
        end = min(end, name_boundary(variable['raw_name'], variable['name']))
    for fn in functions:
        at = table + fn['index'] * 32
        defaults, arguments, structures, fields, _, tag = struct.unpack_from('<6I', data, at + 8)
        before_code(defaults, fn['default_count'] * 4)
        before_code(arguments, fn['input_count'] * 4)
        before_code(fields, structures * 12)
        end = min(end, name_boundary(tag, fn['name']))
    for index, fn in enumerate(ordered):
        limit = ordered[index + 1]['code_offset'] if index + 1 < count else end
        if not fn['code_offset'] < limit <= end:
            raise ValueError('Shared function entry or code interleaved with symbol names')
        yield fn, limit


def _integer(word):
    if word >> 30 != 1:
        return None
    value = word & 0x3fffffff
    return value - 0x40000000 if value >= 0x20000000 else value


def _argument(word):
    """Describe a validated immediate without following a string offset."""
    tag = word >> 30
    if tag == 0:
        return dict(kind='nil')
    if tag == 1:
        return dict(kind='integer', value=_integer(word))
    if tag == 3:
        return dict(kind='string', offset=word & 0x3fffffff)
    # The two low bits are lost at assembly. Preserve the original word
    # alongside this view, including the payload of any nonfinite float.
    value, = struct.unpack('<f', struct.pack('<I', (word << 2) & 0xffffffff))
    if math.isfinite(value):
        return dict(kind='float', value=value)
    label = 'nan' if math.isnan(value) else '-infinity' if value < 0 else 'infinity'
    return dict(kind='float', value=None, nonfinite=label)


def _packets(data, program):
    # compile_script emits two raw pushes, then arguments last to first,
    # then CALL with a 16-bit index. The second push points just past CALL.
    functions = program['functions']
    prefixes = sites = words = 0
    last_end = 0
    for caller, limit in _ranges(data, program):
        prefix = PUSH + struct.pack('<I', caller['index']) + PUSH
        cursor = caller['code_offset']
        while True:
            start = data.find(prefix, cursor, limit)
            if start < 0:
                break
            cursor = start + 1
            prefixes += 1
            if prefixes > MAX_PREFIXES:
                raise ValueError('Local call prefix budget exceeded')
            if start + 15 >= limit:
                break
            resume, = struct.unpack_from('<I', data, start + 8)
            call = resume - 3
            if call < start + 12 or resume >= limit or data[call] != CALL:
                continue
            target, = struct.unpack_from('<H', data, call + 1)
            if target >= len(functions):
                continue
            callee = functions[target]
            argc = callee['input_count']
            if call != start + 12 + 6 * argc:
                continue
            # Count work even for a candidate with an invalid final push.
            words += argc
            if words > MAX_WORDS:
                raise ValueError('Local call argument budget exceeded')
            arguments = []
            for pos in range(start + 12, call, 6):
                if data[pos:pos + 2] != PUSH:
                    break
                word, = struct.unpack_from('<I', data, pos + 2)
                # Nil is the only immediate with tag 0. Keep float and
                # string words raw. A string offset must point into this copy.
                tag = word >> 30
                if (tag == 0 and word != 0) or (tag == 3 and (word & 0x3fffffff) >= len(data)):
                    break
                arguments.append(word)
            if len(arguments) != argc:
                continue
            if start < last_end:
                raise ValueError('Overlapping local call candidates')
            last_end = resume
            sites += 1
            if sites > MAX_SITES:
                raise ValueError('Local call site budget exceeded')
            arguments.reverse()
            yield dict(caller=caller['name'], caller_index=caller['index'],
                       callee=callee['name'], callee_index=target, packet_offset=start,
                       call_offset=call, return_offset=resume, argument_words=arguments,
                       integer_arguments=[_integer(word) for word in arguments])


def _validate_filters(caller, callee, integer):
    for name in (caller, callee):
        if name is not None and (not isinstance(name, str) or '\0' in name
                                 or not 1 <= len(name.encode('utf-8')) <= 255):
            raise ValueError('Expected an exact function name of 1 to 255 UTF-8 bytes')
    if integer is not None and (type(integer) is not int or not -(1 << 29) <= integer < (1 << 29)):
        raise ValueError('Expected a signed 30-bit integer')


def _typed_filters(typed_arguments, float_argument):
    if type(typed_arguments) is not bool:
        raise ValueError('Expected a boolean typed_arguments option')
    if float_argument is None:
        return dict(float_argument=None, float_word=None) if typed_arguments else {}
    if type(float_argument) is not float:
        raise ValueError('Expected a finite float argument')
    return dict(float_argument=float_argument, float_word=compile_script.scalar(float_argument, None))


def inventory(data, *, caller=None, callee=None, integer=None, typed_arguments=False, float_argument=None):
    """Search one bounded program. Filters never relax input or work limits."""
    _validate_filters(caller, callee, integer)
    typed = _typed_filters(typed_arguments, float_argument)
    word = typed.get('float_word')
    if not isinstance(data, bytes) or len(data) > event_index.MAX_SCRIPT:
        raise ValueError('Expected at most 16 MiB of copied script bytes')
    # Use the event browser's work limits before expanding any descriptor arrays.
    event_index._metadata_cost(data, event_index.MAX_DECLARATIONS)
    program = script_sdk.inspect(data)
    total = 0
    selected = []
    for site in _packets(data, program):
        total += 1
        if caller is not None and site['caller'] != caller:
            continue
        if callee is not None and site['callee'] != callee:
            continue
        if integer is not None and integer not in site['integer_arguments']:
            continue
        if word is not None and word not in site['argument_words']:
            continue
        if typed:
            site['arguments'] = [_argument(raw) for raw in site['argument_words']]
        selected.append(site)
    return dict(format='fdkss.script-calls', version=2 if typed else 1, sha256=program['sha256'],
                size_bytes=len(data), function_count=program['function_count'],
                filters=dict(caller=caller, callee=callee, integer=integer, **typed),
                total_sites=total, selected_sites=len(selected), sites=selected,
                limits='Candidate local call bytes with immediate arguments only. '
                       'No proof of instruction boundaries, reachability or execution.')


def _float_filter(text):
    value = float(text)
    # Reject nonzero input already rounded to zero by Python before the
    # assembler can check its range. Preserve the sign of a literal zero.
    if value == 0:
        try:
            if not Decimal(text).is_zero():
                raise argparse.ArgumentTypeError('Float underflow')
        except InvalidOperation as error:
            raise argparse.ArgumentTypeError('Invalid float') from error
    return value


def _argument_options(parser):
    parser.add_argument('--integer', type=int, help='Match a signed integer at any argument position')
    parser.add_argument('--float', type=_float_filter, dest='float_argument',
                        help='Match a packed float at any argument position and include typed arguments')
    parser.add_argument('--typed-arguments', action='store_true',
                        help='Show nil, integers, stored floats and string offsets in source order')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='One copied compiled program')
    parser.add_argument('--caller', help='Exact enclosing function name')
    parser.add_argument('--callee', help='Exact local target name')
    _argument_options(parser)
    parser.add_argument('--output', required=True, type=Path, help='New JSON output file')
    args = parser.parse_args()
    try:
        if os.path.lexists(args.output):
            raise ValueError('Expected a new output file')
        data = event_index._read(args.source, event_index.MAX_SCRIPT)
        report = inventory(data, caller=args.caller, callee=args.callee, integer=args.integer,
                           typed_arguments=args.typed_arguments, float_argument=args.float_argument)
        if event_index._read(args.source, event_index.MAX_SCRIPT) != data:
            raise ValueError('Program changed during inspection')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8', newline='\n') as stream:
            json.dump(report, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write('\n')
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + '\n')
    print(f"Selected {report['selected_sites']} of {report['total_sites']} candidate calls in {args.output}")


if __name__ == '__main__':
    main()
