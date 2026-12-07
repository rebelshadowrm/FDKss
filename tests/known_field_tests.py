"""Synthetic copied-field and isolated fixture refusals for both Sky layouts."""
import copy
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from application_state import ObservationTransition
from known_field import (capture,capture_from,compare,validate_contract,
                         validate_contract_inventory,read_contract)

PROFILES={
    'sky1':dict(id='sky1',executable='sora_1st.exe',sha256='4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf'),
    'sky2':dict(id='sky2',executable='sora_2nd.exe',sha256='d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf')}


class Memory:
    base=0x10000000
    manager=0x20000000;scene=0x30000000;controller=0x40000000;actor=0x50000000;battle=0x60000000

    def __init__(self,game):
        self.calls={};self.change=None
        if game=='sky1':
            root,mt,st,co,ct,ao,at,br,bt=(0x8fef78,0x7f1398,0x7f39d8,0x640,0x7f3478,0x40,0x7eb7d0,0x8fba18,0x7dde58)
        else:
            root,mt,st,co,ct,ao,at,br,bt=(0xc60e08,0xb03a98,0xb06730,0x660,0xb05cb8,0x60,0xafdec8,0xc5d768,0xaeb7c0)
        self.pointers={self.base+root:self.manager,self.manager:self.base+mt,
            self.manager+0x108:self.scene,self.manager+co:self.controller,self.scene:self.base+st,
            self.controller:self.base+ct,self.controller+ao:self.actor,self.actor:self.base+at,
            self.base+br:self.battle,self.battle:self.base+bt,self.battle+8:self.battle,
            self.battle+0x2448:self.battle+0x2218}
        self.classes={self.manager:'.?AVManager@fieldmap@sora@@',self.scene:'.?AVScene@fieldmap@sora@@',
            self.controller:'.?AVPlayer@fieldmap@sora@@',self.actor:'.?AVActor@chara@sora@@',
            self.battle:'.?AVManager@battle@sora@@'}
        self.raw={self.scene+0x30:b'mp0001\0'+bytes(25),self.actor+0xd8:struct.pack('<3f',1,2,3),
                  self.battle+0x2450:struct.pack('<i',0)}

    def access(self,kind,address,value):
        key=kind,address;self.calls[key]=self.calls.get(key,0)+1
        if self.change and self.change[:2]==key and self.calls[key]>1:return self.change[2]
        return value

    def pointer(self,address):return self.access('pointer',address,self.pointers[address])
    def class_name(self,address):return self.access('class',address,self.classes[address])
    def read(self,address,size):
        value=self.access('raw',address,self.raw[address])
        if len(value)!=size:raise AssertionError('Unexpected independent read size')
        return value


class KnownFieldTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.directory=Path(temporary.name);self.fixture=self.directory/'fixture';self.fixture.mkdir()
        (self.fixture/'save007').mkdir();(self.fixture/'save007/user.dat').write_bytes(b'copied-save')
        (self.fixture/'sdmem000').mkdir();(self.fixture/'sdmem000/user.dat').write_bytes(b'system')
        self.contract=self.make_contract('sky1')

    def inventory(self):
        return {p.relative_to(self.fixture).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.fixture.rglob('*') if p.is_file()}

    def make_contract(self,game):
        files=self.inventory();name='user.dat' if game=='sky1' else 'savedata'
        return dict(format='fdkss.known-field',version=1,game=game,build_sha256=PROFILES[game]['sha256'],
                    fixture_tree_sha256=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
                    save_file='save007/'+name,save_sha256=files['save007/'+name],
                    map_id='mp0001',position=[1,2,3],empty_battle=True)

    def values(self,game='sky1'):
        native=capture_from(Memory(game),PROFILES[game])
        api=dict(build_sha256=PROFILES[game]['sha256'],
            scene=dict(available=True,map_id='mp0001',object=dict(address=native['scene_address'])),
            player=dict(available=True,actor=dict(address=native['player_address']),position=dict(x=1,y=2,z=3)),
            updates=dict(source='fdk.application.update',thread=42,count=7))
        battle=dict(build_sha256=PROFILES[game]['sha256'],available=True,atomic=False,count=0,records=[])
        contract=copy.deepcopy(self.contract);contract.update(game=game,build_sha256=PROFILES[game]['sha256'])
        if game=='sky2':contract['save_file']='save007/savedata'
        return native,api,battle,contract

    def test_two_distinct_layouts_and_unknown_build_refusal(self):
        for game,profile in PROFILES.items():
            self.assertEqual(capture_from(Memory(game),profile),dict(map_id='mp0001',position=[1,2,3],
                player_address='0x50000000',scene_address='0x30000000',battle_count=0,atomic=False))
        for change in (dict(id='kyoto'),dict(executable='sora_2nd.exe'),dict(sha256='0'*64)):
            profile=dict(PROFILES['sky1'],**change);p=Memory('sky1')
            with self.assertRaises(ValueError):capture_from(p,profile)
            self.assertFalse(p.calls)
            with self.assertRaises(ValueError):capture(0,profile)

    def test_missing_roots_never_become_empty_battle(self):
        for address in (Memory.base+0x8fef78,Memory.manager+0x108,Memory.manager+0x640,
                        Memory.controller+0x40,Memory.base+0x8fba18):
            p=Memory('sky1');p.pointers[address]=0
            self.assertIsNone(capture_from(p,PROFILES['sky1']))
            p=Memory('sky1');original=p.pointers[address];p.pointers[address]=0
            p.change=('pointer',address,original)
            with self.assertRaises(ObservationTransition):capture_from(p,PROFILES['sky1'])
        p=Memory('sky1');p.raw[p.scene+0x30]=bytes(32)
        self.assertIsNone(capture_from(p,PROFILES['sky1']))

    def test_every_sampled_source_reread_detects_changes(self):
        for game,profile in PROFILES.items():
            sample=Memory(game)
            candidates=[('pointer',at,v+8) for at,v in sample.pointers.items()]
            candidates += [('class',at,'changed') for at in sample.classes]
            candidates += [('raw',at,b'X'+raw[1:]) for at,raw in sample.raw.items()]
            for changed in candidates:
                with self.subTest(game=game,changed=changed[:2]):
                    p=Memory(game);p.change=changed
                    with self.assertRaises(ObservationTransition):capture_from(p,profile)

    def test_stable_malformed_identity_map_position_and_roster_refuse(self):
        changes=[lambda p:p.pointers.update({p.manager:p.base+0xb03a98}),
                 lambda p:p.classes.update({p.actor:'.?AVActor@foreign@@'}),
                 lambda p:p.pointers.update({p.battle+8:p.battle+8}),
                 lambda p:p.pointers.update({p.battle+0x2448:p.battle+0x2220}),
                 lambda p:p.raw.update({p.scene+0x30:b'x'*32}),
                 lambda p:p.raw.update({p.scene+0x30:b'map\xff\0'+bytes(27)}),
                 lambda p:p.raw.update({p.scene+0x30:b'map\n\0'+bytes(27)}),
                 lambda p:p.raw.update({p.actor+0xd8:struct.pack('<3f',float('nan'),0,0)}),
                 lambda p:p.raw.update({p.actor+0xd8:struct.pack('<3f',float('inf'),0,0)})]
        for count in (-1,71):changes.append(lambda p,n=count:p.raw.update({p.battle+0x2450:struct.pack('<i',n)}))
        for change in changes:
            p=Memory('sky1');change(p)
            with self.assertRaises(ValueError):capture_from(p,PROFILES['sky1'])
        p=Memory('sky1');p.raw[p.battle+0x2450]=struct.pack('<i',70)
        self.assertEqual(capture_from(p,PROFILES['sky1'])['battle_count'],70)
        # Malformed first bytes that change during the read are a transition,
        # rather than a stable schema failure or an accepted zero/default value.
        p=Memory('sky1');p.raw[p.scene+0x30]=b'x'*32;p.change=('raw',p.scene+0x30,b'mp0001\0'+bytes(25))
        with self.assertRaises(ObservationTransition):capture_from(p,PROFILES['sky1'])

    def test_current_fixture_and_historical_inventory_match_for_both_games(self):
        for game in ('sky1','sky2'):
            if game=='sky2':
                for folder in ('save007','sdmem000'):(self.fixture/folder/'user.dat').rename(self.fixture/folder/'savedata')
            contract=self.make_contract(game)
            self.assertEqual(validate_contract(contract,PROFILES[game],self.fixture),contract)
            self.assertEqual(validate_contract_inventory(contract,PROFILES[game],self.inventory()),contract)
        (self.fixture/'save007/savedata').write_bytes(b'changed')
        with self.assertRaises(ValueError):validate_contract(contract,PROFILES['sky2'],self.fixture)

    def test_contract_schema_slot_paths_hashes_and_scalar_refusals(self):
        changes=[dict(version=True),dict(game='sky2'),dict(build_sha256='0'*64),dict(extra=1),
                 dict(empty_battle=1),dict(empty_battle=False),dict(map_id=''),dict(map_id='x'*32),
                 dict(map_id='map\n'),dict(position=[True,2,3]),dict(position=[math.inf,2,3]),
                 dict(position=[1,2]),dict(position=[10**1000,0,0]),
                 dict(fixture_tree_sha256='0'*64),dict(save_sha256='g'*64)]
        for name in ('../save007/user.dat','save007/../user.dat','save180/user.dat','save007/savedata',
                     '/save007/user.dat','save7/user.dat','save007\\user.dat','C:/save007/user.dat'):
            changes.append(dict(save_file=name))
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):
                validate_contract(dict(self.contract,**change),PROFILES['sky1'],self.fixture)
        for name in ('save008/user.dat','save180/user.dat','scene/a','save007/../escape','/save007/a',
                     'save007\\escape','save007/a:stream','save007/a./data','save007//a','save007/\0'):
            files=self.inventory();files[name]='a'*64
            forged=dict(self.contract,fixture_tree_sha256=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest())
            with self.subTest(name=name),self.assertRaises(ValueError):validate_contract_inventory(forged,PROFILES['sky1'],files)

    def test_fixture_links_extra_directories_and_size_limits_refuse(self):
        (self.fixture/'save008').mkdir()
        with self.assertRaises(ValueError):validate_contract(self.contract,PROFILES['sky1'],self.fixture)
        (self.fixture/'save008').rmdir()
        with patch('known_field.MAX_FILE_BYTES',1),self.assertRaises(ValueError):
            validate_contract(self.contract,PROFILES['sky1'],self.fixture)
        with patch('known_field.MAX_TOTAL_BYTES',1),self.assertRaises(ValueError):
            validate_contract(self.contract,PROFILES['sky1'],self.fixture)
        with patch('known_field.MAX_FILES',1),self.assertRaises(ValueError):
            validate_contract(self.contract,PROFILES['sky1'],self.fixture)
        with patch('known_field._linked',side_effect=lambda p:p.name=='user.dat'),self.assertRaises(ValueError):
            validate_contract(self.contract,PROFILES['sky1'],self.fixture)

    def test_contract_reader_bounds_duplicate_fields_and_nonfinite_json(self):
        path=self.directory/'contract.json';path.write_text(json.dumps(self.contract),encoding='utf8')
        self.assertEqual(read_contract(path,PROFILES['sky1'],self.fixture),self.contract)
        for text in ('x'*65537,'{"version":1,"version":2}','{"position":[NaN,0,0]}','['*3000+']'*3000):
            path.write_text(text,encoding='utf8')
            with self.assertRaises(ValueError):read_contract(path,PROFILES['sky1'],self.fixture)

    def test_compare_both_games_accepts_only_stable_matching_field(self):
        for game in PROFILES:
            native,api,battle,contract=self.values(game)
            receipt=compare(native,api,battle,copy.deepcopy(native),contract)
            self.assertEqual((receipt['game'],receipt['owner_thread'],receipt['update_count']),(game,42,7))
            self.assertEqual(receipt['position'],[1,2,3]);self.assertFalse(receipt['atomic'])
            changed=copy.deepcopy(native);changed['position'][0]+=.001
            with self.assertRaises(ObservationTransition):compare(native,api,battle,changed,contract)
            with self.assertRaises(ObservationTransition):compare(None,api,battle,native,contract)
            with self.assertRaises(AssertionError):compare(None,api,battle,None,contract)
            api['scene']['available']=False;battle['available']=False
            self.assertIsNone(compare(None,api,battle,None,contract))
            with self.assertRaises(AssertionError):compare(native,api,battle,native,contract)

    def test_compare_refuses_stable_root_map_coordinates_build_progress_and_roster_drift(self):
        mutations=[lambda n,a,b,c:a.update(build_sha256='0'*64),
            lambda n,a,b,c:b.update(build_sha256='0'*64),
            lambda n,a,b,c:a['scene'].update(map_id='other'),
            lambda n,a,b,c:n.update(map_id='other'),
            lambda n,a,b,c:a['player']['actor'].update(address='0x50000008'),
            lambda n,a,b,c:a['scene']['object'].update(address='0x30000008'),
            lambda n,a,b,c:a['player']['position'].update(x=1.003),
            lambda n,a,b,c:c.update(position=[1.051,2,3]),
            lambda n,a,b,c:a['player']['position'].update(z=float('nan')),
            lambda n,a,b,c:n.update(battle_count=1),
            lambda n,a,b,c:n.update(battle_count=False),
            lambda n,a,b,c:b.update(available=False),
            lambda n,a,b,c:b.update(count=1),
            lambda n,a,b,c:a['updates'].update(thread=True),
            lambda n,a,b,c:a['updates'].update(count=0),
            lambda n,a,b,c:a['updates'].update(source='foreign')]
        for change in mutations:
            n,a,b,c=self.values();change(n,a,b,c)
            with self.assertRaises(AssertionError):compare(n,a,b,copy.deepcopy(n),c)

    def test_compare_validates_each_copy_before_transition_or_python_equality(self):
        changes=(lambda n:n.update(atomic=0),lambda n:n.update(battle_count=False),
                 lambda n:n.update(position=[True,2,3]),lambda n:n.update(battle_count=-1),
                 lambda n:n.update(battle_count=71),lambda n:n.update(map_id=''),
                 lambda n:n.update(position=[float('nan'),2,3]),
                 lambda n:n.update(position=(1,2,3)),lambda n:n.update(player_address='0x101'),
                 lambda n:n.update(scene_address='0x'+'f'*17),lambda n:n.update(extra=True))
        for change in changes:
            native,api,battle,contract=self.values();malformed=copy.deepcopy(native);change(malformed)
            for before,after in ((native,malformed),(malformed,native),(malformed,copy.deepcopy(malformed)),
                                 (None,malformed),(malformed,None)):
                with self.subTest(before=before,after=after),self.assertRaises(AssertionError):
                    compare(before,api,battle,after,contract)
        native,api,battle,contract=self.values();changed=copy.deepcopy(native);changed['battle_count']=1
        with self.assertRaises(ObservationTransition):compare(native,api,battle,changed,contract)


if __name__=='__main__':unittest.main()
