"""Find scenario functions in pinned copies of eight games' event tables."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct

import script_sdk
import table_inspect


# SHA-256 of each base-language event table after extraction. Even tables
# with the same section name and row width can place the pointers differently.
TABLES = {
    'daybreak1': 'ceb75643b2500fe31e48d6000ad8aa685f164416d0704a2d2048f9e2ad938a8f',
    'daybreak2': '95f35ddf96a6c5565377ef46c4068900aa7fecac7167e15a47394bf02b8b7441',
    'horizon': 'fa026092df14d5b6009825c0a2217201be7e77a957d1549e04e4c92170aaec71',
    'ysx': 'a734276377cee9b88fbd312e1643905a3faaebfa5635c30558f79818a3fb9481',
    'ysxpn': '1441e90e5b14ac65618f0311b32c9df1823daa9d837cb9c7f89c2bf5f4bc33e2',
    'sky1': '0849a1f3da8514287d0b62d00e29056981ceb41af74fa33e5cfbbe3c0d950d8e',
    'sky2': '5ccc875f558cbdb50b512907a2e8ad4cced503b374d8b53c66eab0ea7582a9a1',
    'kyoto': '4eb00c2b516f30b9a0c308d853c0c534a1affeb71d36b62389763a8e344f1f72',
}
MAX_TABLE = 2 * 1024 * 1024
MAX_SCRIPT = 16 * 1024 * 1024
MAX_TOTAL = 128 * 1024 * 1024
MAX_FILES = 4096
MAX_SYMBOLS = 250_000
MAX_DECLARATIONS = 8192
MAX_METADATA = 2 * 1024 * 1024
IDENTIFIER = re.compile(r'[A-Za-z0-9_]{1,127}')

# These partial layouts apply only to the matching input above. Skip unverified
# fields. Sky 1 and Nordics use the installed, game-specific KuroTools layouts.
TEXT = 'ptr_str_utf8'
KYOTO = dict(id='u16', skip='d14', program=TEXT, function=TEXT, scene=TEXT, trigger=TEXT,
             other='d16', values_a='arr_u16', gap='d4', values_b='arr_u16', tail='d20')
PROUD = dict(id='u32', skip='d20', toffset1=TEXT, toffset2=TEXT, other='d40',
             toffset4=TEXT, tail='d88')
FIELD = dict(id='u64', text1=TEXT, skip='d40', text5=TEXT)
PARTIAL = {
    'daybreak1': dict(FIELD, tail='d48'),
    'daybreak2': dict(FIELD, tail='d64'),
    'horizon': dict(FIELD, tail='d64'),
    'sky2': dict(FIELD, tail='d64'),
    'kyoto': KYOTO,
    'ysxpn': PROUD,
}


def _schema(game):
    name = 'EventTable' if game in ('ysx', 'ysxpn') else 'EventTableData'
    if game in PARTIAL:
        fields = PARTIAL[game]
        record = {'version': 1, 'schema': fields}
        identity = dict(source='FDKss event index', explicit_game=game, revision=1)
        return name, (record, identity)
    schemas, _ = table_inspect.load_game_schemas(game)
    source = 'Ys_X' if game == 'ysx' else 'Sora1'
    matching = [(layout, meta) for layout, meta in schemas.get(name, [])
                if meta.get('source') == 'KuroTools' and meta.get('explicit_game') == source]
    if len(matching) != 1:
        raise ValueError('Missing or ambiguous same-game event schema')
    return name, matching[0]


def _target(game, fields):
    if game == 'kyoto':
        return fields['program'], fields['function']
    if game in ('ysx', 'ysxpn'):
        if fields['toffset1'] and fields['toffset2']:
            raise ValueError('Conflicting scenario names')
        return fields['toffset1'] or fields['toffset2'], fields['toffset4']
    return fields['text5'], fields['text1']


def _rows(data, game):
    if game not in TABLES or hashlib.sha256(data).hexdigest() != TABLES[game]:
        raise ValueError('Expected the pinned base event table for the selected game')
    section, schema = _schema(game)
    table = table_inspect.decode(data, {section: schema}, game)
    headers = [h for h in table['headers'] if h['name'] == section]
    if not headers or any(h['status'] != 'decoded' for h in headers):
        raise ValueError('Missing or unsupported event section')

    rows = []
    for header in headers:
        for index, record in enumerate(header['records']):
            fields = record['fields']
            script, function = _target(game, fields)
            if not (script == function == '') and not all(
                isinstance(s, str) and IDENTIFIER.fullmatch(s) for s in (script, function)
            ):
                raise ValueError('Incomplete or invalid scenario name')
            row = dict(directory_index=header['directory_index'], index=index, id=fields['id'],
                       script=script, function=function)
            if game == 'kyoto':
                for key in ('scene', 'trigger', 'values_a', 'values_b'):
                    row[key] = fields[key]
            rows.append(row)
    sections = [{k: h[k] for k in ('directory_index', 'name_occurrence', 'record_size', 'count')}
                for h in headers]
    return rows, headers[0]['schema'], sections


def _reparse(info):
    return bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _read(path, limit):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or _reparse(info):
        raise ValueError(f'Expected a regular file: {path.name}')
    if info.st_size > limit:
        raise ValueError(f'File exceeds byte budget: {path.name}')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    if not os.path.samestat(info, after) or info.st_size != len(data) or info.st_mtime_ns != after.st_mtime_ns:
        raise ValueError(f'Input changed while reading: {path.name}')
    return data


def _metadata_cost(content, remaining):
    """Bound the work of the #scp reader even if many spans overlap."""
    if len(content) < 24:
        raise ValueError('Incomplete scenario header')
    magic, offset, count, _, inputs, outputs = struct.unpack_from('<4s5I', content)
    if magic != b'#scp' or offset < 24:
        raise ValueError('Invalid scenario header')
    if count > min(remaining, MAX_DECLARATIONS) or inputs + outputs > MAX_DECLARATIONS:
        raise ValueError('Scenario metadata exceeds index budget')
    end = offset + count * 32
    if end > len(content):
        raise ValueError('Incomplete function table')
    # Charge every access to an argument, default or structure array.
    size = count * 32 + (inputs + outputs) * 8
    descriptors = memoryview(content)[offset:end]
    for argc, defaults, structs in struct.iter_unpack('<4xB2xB8xI12x', descriptors):
        size += (argc + defaults) * 4 + structs * 12
    if size > MAX_METADATA:
        raise ValueError('Scenario metadata exceeds per-file byte budget')
    return count, size


def _program_paths(directory, wanted):
    directory = Path(directory)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or _reparse(info):
        raise ValueError('Expected a copied scenario directory')
    # Only open direct children supplied by directory enumeration. Never
    # construct a path from a table value, including on case-insensitive hosts.
    selected = {}
    with os.scandir(directory) as listing:
        for number, item in enumerate(listing, 1):
            if number > MAX_FILES:
                raise ValueError('Too many scenario directory entries')
            if item.name.endswith('.dat') and item.name[:-4] in wanted:
                selected[item.name[:-4]] = Path(item.path)

    return selected


def _programs(directory, wanted):
    if directory is None:
        return {}, {}
    selected = _program_paths(directory, wanted)
    programs, hashes = {}, {}
    remaining, metadata, symbols = MAX_TOTAL, MAX_TOTAL, MAX_SYMBOLS
    for name, source in sorted(selected.items()):
        content = _read(source, min(MAX_SCRIPT, remaining))
        remaining -= len(content)
        count, size = _metadata_cost(content, symbols)
        if size > metadata:
            raise ValueError('Scenario metadata exceeds total byte budget')
        metadata -= size
        symbols -= count
        report = script_sdk.inspect(content)
        hashes[name] = report['sha256']
        programs[name] = {
            fn['name']: {k: fn[k] for k in ('index', 'input_count', 'code_offset')}
            for fn in report['functions'] if fn['name'] in wanted[name]
        }
    return programs, hashes


def inventory(data, *, game, scripts=None, event_id=None, function=None, value=None):
    """Join copied names, retaining every matching section and record index."""
    for number in (event_id, value):
        if number is not None and (type(number) is not int or not 0 <= number <= 65535):
            raise ValueError('Expected an unsigned 16-bit search value')
    if value is not None and game != 'kyoto':
        raise ValueError('The raw array filter is available only for Kyoto')
    if function is not None and not (isinstance(function, str) and IDENTIFIER.fullmatch(function)):
        raise ValueError('Expected an exact scenario function name')
    rows, schema, sections = _rows(data, game)
    selected, wanted = [], {}
    for row in rows:
        if event_id is not None and row['id'] != event_id:
            continue
        if function is not None and row['function'] != function:
            continue
        if value is not None and value not in row['values_a'] and value not in row['values_b']:
            continue
        selected.append(row)
        if row['script']:
            wanted.setdefault(row['script'], set()).add(row['function'])

    programs, hashes = _programs(scripts, wanted)
    for row in selected:
        name = row['script']
        row['symbol'] = None
        if not name:
            row['status'] = 'empty'
        elif scripts is None:
            row['status'] = 'unchecked'
        elif name not in programs:
            row['status'] = 'missing_script'
        else:
            symbol = programs[name].get(row['function'])
            row['symbol'] = symbol.copy() if symbol else None
            row['status'] = 'matched' if symbol else 'missing_symbol'
    return dict(format='fdkss.event-index', version=1, game=game, table_sha256=TABLES[game],
                schema=schema, sections=sections, total_rows=len(rows), selected_rows=len(selected),
                filters=dict(event_id=event_id, function=function, value=value),
                script_sha256=hashes, outcomes=dict(Counter(r['status'] for r in selected)),
                rows=selected,
                limits='Copied names and compiled declarations only. Indices are zero based. '
                       'Matches do not prove script selection, execution, order or flag semantics.')


def _arguments(parser, *, scripts_required=False):
    parser.add_argument('table', type=Path, help='Copied t_event.tbl or t_evtable.tbl')
    parser.add_argument('--game', choices=sorted(TABLES), required=True)
    parser.add_argument('--scripts', type=Path, required=scripts_required,
                        help='Copied scena directory containing .dat files')
    parser.add_argument('--event-id', type=int, help='Select every row with this numeric ID')
    parser.add_argument('--function', help='Select an exact function name')
    parser.add_argument('--value', type=int, help='Kyoto only. Match either raw 16-bit array')
    parser.add_argument('--output', required=True, type=Path, help='New JSON output file')


def _export(parser, args, inspect, **filters):
    try:
        if os.path.lexists(args.output):
            raise ValueError('Expected a new output file')
        data = _read(args.table, MAX_TABLE)
        report = inspect(data, game=args.game, scripts=args.scripts, event_id=args.event_id,
                         function=args.function, value=args.value, **filters)
        if _read(args.table, MAX_TABLE) != data:
            raise ValueError('Event table changed during inspection')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8', newline='\n') as stream:
            json.dump(report, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write('\n')
    except (ValueError, OSError) as error:
        parser.exit(1, str(error) + '\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    _arguments(parser)
    args = parser.parse_args()
    report = _export(parser, args, inventory)
    print(f"Selected {report['selected_rows']} of {report['total_rows']} event rows in {args.output}")


if __name__ == '__main__':
    main()
