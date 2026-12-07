"""Compare read-only Sky Actor calls with independent copies in an owned test."""
import math
import re
import struct

from game_process_resources import check_identity
from known_field import PROFILES, capture_from
from live_actor_query_report import fields, require
from passive_game_report import equal


METHODS = (
    'type_name|actor|0|string|1|false',
    'type_id|actor|0|integer|1|false',
    'type_flags|actor|0|integer|1|false',
    'set_native_state_byte|character|1|nil|1|true',
    'get_transform|actor|0|number|16|false',
    'set_placement|character|4|nil|1|true',
)
TYPE_ORIGINALS = {
    'sky1': (0x1b78b0, 0x1b78c0, 0x1b78d0, 0x7eb938),
    'sky2': (0x206150, 0x206160, 0x206170, 0xafd078),
}
SCALARS = ('Chara', '3065323066', '64')
QUERY = '''
local rows = {}
for _, method in ipairs(fdk.actor_method_schema()) do
    rows[#rows+1] = table.concat({method.name, method.receiver, method.argument_count,
        method.result_type, method.result_count, tostring(method.mutates)}, "|")
end
local player = fdk.engine.player
local values = table.pack(player:call('get_transform'))
assert(values.n == 16, 'transform result count differs')
local bytes = string.pack('<ffffffffffffffff', table.unpack(values, 1, values.n))
local hex = bytes:gsub('.', function(byte) return string.format('%02x', byte:byte()) end)
return table.concat(rows, ";"), player:call('type_name'), player:call('type_id'), player:call('type_flags'),
    hex, pcall(fdk.actor_method_schema, 1) and true or false,
    pcall(function() return player:call('get_transform', 1) end) and true or false
'''


def read_type_scalars(process, game, player):
    base = process.base
    table = base + PROFILES[game]['actor_table']
    name, identity, flags, text = TYPE_ORIGINALS[game]
    require(process.pointer(player) == table, 'Actor method receiver table changed')
    name_body = b'\x48\x8d\x05' + struct.pack('<i', text - name - 7) + b'\xc3'
    require(process.read(base + name, 8) == name_body, 'Original Actor name getter differs')
    text_bytes = process.read(base + text, len(SCALARS[0]) + 1)
    require(text_bytes == SCALARS[0].encode('ascii') + b'\0', 'Original Actor type name differs')
    for rva, scalar in zip((identity, flags), SCALARS[1:]):
        body = b'\xb8' + struct.pack('<I', int(scalar)) + b'\xc3'
        require(process.read(base + rva, 6) == body, 'Original Actor type integer getter differs')
    return list(SCALARS)


def sample(process, profile, contract, expected_address):
    from run_isolated_game_test import field_matches

    field = capture_from(process, profile)
    require(field_matches(field, contract) and field['player_address'] == expected_address,
            'Actor method receiver no longer matches the independently copied player')
    player = int(expected_address,16)
    return dict(map_id=field['map_id'], player_address=expected_address,
                scalars=read_type_scalars(process, profile['id'], player),
                transform_hex=process.read(player + 0x58, 64).hex())


def matches(value, map_id, player):
    fields(value, 'before after methods scalars transform_hex refusals attempts')
    before, after = value['before'], value['after']
    fields(before, 'map_id player_address scalars transform_hex')
    require(equal(before,after) and before['map_id'] == map_id and before['player_address'] == player,
            'Independent Actor method evidence changed around the Lua call')
    require(equal(value['methods'], list(METHODS)) and equal(value['scalars'], list(SCALARS)) and
            equal(before['scalars'], value['scalars']) and equal(value['refusals'], ['false','false']),
            'Actor method declarations, type getters or refusals differ')
    matrix = value['transform_hex']
    require(type(matrix) is str and re.fullmatch('[0-9a-f]{128}', matrix) is not None and
            matrix == before['transform_hex'] and all(math.isfinite(v) for v in struct.unpack('<16f',bytes.fromhex(matrix))),
            'Actor transform differs from the independently sampled bytes')
    require(type(value['attempts']) is int and 1 <= value['attempts'] <= 3, 'Actor comparison attempt limit differs')
    return dict(declarations=len(value['methods']), matched_getters=4, transform_bytes=64)


def probe(pid, profile, baseline, module, contract, player, query, guard):
    from game_live_backend import ProfileProcess
    from runtime_status import opened_process_identity, process_identity

    with ProfileProcess(pid, profile) as process:
        selected = opened_process_identity(process, profile)
        check_identity(selected, profile, pid, baseline['creation_filetime'])
        require(equal(selected, baseline | {'modules': [module]}), 'Actor method probe opened a different process or stage')
        for attempt in range(1,4):
            guard()
            before = sample(process,profile,contract,player)
            result = query(QUERY).split('\t')
            after = sample(process,profile,contract,player)
            require(len(result) == 7, 'Actor method Lua result layout differs')
            value = dict(before=before, after=after, methods=result[0].split(';'), scalars=result[1:4],
                         transform_hex=result[4], refusals=result[5:], attempts=attempt)
            if before == after:
                break
        matches(value, contract['map_id'], player)
        require(equal(process_identity(pid,profile), selected), 'Actor method process or stage changed')
        return value
