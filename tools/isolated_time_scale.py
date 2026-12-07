"""Verify a conditional Sky Framework time-scale edit in an owned game."""
import struct

from game_process_resources import check_identity
from known_field import PROFILES
from live_actor_query_report import fields, require, uint
from passive_game_report import equal


FRAMEWORK = {
    'sky1': (0x8ff030,0x802d80,0x68,0x3c),
    'sky2': (0xc60ec0,0xb1ad08,0xa0,0x40),
}
ORIGINAL = struct.pack('<f',1.).hex()
CHANGED = struct.pack('<f',.75).hex()
DECLARATION = '.?AVFramework@fdk@@'
MISMATCH = "local r=fdk.set_time_scale_if_current(.5,.75);return r.applied,r.previous,r.value,r.atomic"
MATCH = "local r=fdk.set_time_scale_if_current(1,.75);return r.applied,r.previous,r.value,r.atomic"


def read_scale(pid, profile, baseline, module, *, restored=False):
    from game_live_backend import ProfileProcess
    from runtime_status import opened_process_identity

    game = profile['id']
    require(profile['sha256']==PROFILES[game]['sha256'], 'Framework scale requires the exact Sky build')
    with ProfileProcess(pid,profile) as process:
        identity = opened_process_identity(process,profile)
        check_identity(identity,profile,baseline['pid'],baseline['creation_filetime'])
        permitted = ([],[module]) if restored else ([module],)
        require(identity['modules'] in permitted and equal(dict(identity,modules=baseline['modules']),baseline),
                'Framework scale process or stage identity changed')
        global_rva,table_rva,owner_offset,scale_offset = FRAMEWORK[game]
        root_slot = process.base+global_rva
        root = process.pointer(root_slot)
        require(0x10000<=root<=0x7fffffffffff-0xa4 and root%8==0, 'Invalid Framework scale root')
        table = process.base+table_rva
        require(process.pointer(root)==table and process.class_name(root)==DECLARATION,
                'Framework scale receiver class differs')
        owner_bytes = process.read(root+owner_offset,4)
        owner = struct.unpack('<I',owner_bytes)[0]
        scale = process.read(root+scale_offset,4)
        require(owner and process.pointer(root_slot)==root and process.pointer(root)==table and
                process.read(root+owner_offset,4)==owner_bytes and process.read(root+scale_offset,4)==scale and
                equal(opened_process_identity(process,profile),identity), 'Framework scale source changed')
    return dict(root=root,table=table,owner=owner,scale_hex=scale.hex())


def check(value, profile, identity):
    fields(value,'before mismatch unchanged applied changed restored')
    previous = None
    for key, expected in (('before',ORIGINAL),('unchanged',ORIGINAL),('changed',CHANGED),('restored',ORIGINAL)):
        row = value[key]
        fields(row,'root table owner scale_hex')
        require(uint(row['root'],0x7fffffffffff-0xa4) and row['root']>=0x10000 and row['root']%8==0 and
                type(row['table']) is int and row['table']==identity['image_base']+FRAMEWORK[profile['id']][1] and
                uint(row['owner']) and row['scale_hex']==expected, 'Framework scale read differs from the accepted change')
        target = dict(row,scale_hex=ORIGINAL)
        require(previous is None or equal(target,previous), 'Framework scale receiver changed between reads')
        previous = target
    require(value['mismatch']==['false','1.0','1.0','false'] and value['applied']==['true','1.0','0.75','false'],
            'Lua Framework scale results differ from the independent observations')
    return dict(mismatch_left_original=True,original=1.,applied=.75,restored=1.)


def probe(pid, profile, identity, module, query, guard, receipt):
    def independent(expected):
        guard()
        row = read_scale(pid,profile,identity,module)
        require(row['scale_hex']==expected, 'Unexpected Framework scale before or during the owned edit')
        return row

    before = receipt['before'] = independent(ORIGINAL)
    mismatch = receipt['mismatch'] = query(MISMATCH).split('\t')
    unchanged = receipt['unchanged'] = independent(ORIGINAL)
    require(equal(unchanged,before) and mismatch==['false','1.0','1.0','false'], 'Conditional mismatch changed the scale')
    applied = receipt['applied'] = query(MATCH).split('\t')
    changed = receipt['changed'] = independent(CHANGED)
    require(equal(dict(changed,scale_hex=ORIGINAL),before) and applied==['true','1.0','0.75','false'],
            'Conditional Framework scale edit differs')
