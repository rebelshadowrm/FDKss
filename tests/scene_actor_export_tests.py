"""Synthetic owned-copy transport through the actual Lua runtime/C ABI.

No executable originals, game process or attachment. Native field extraction has
its separate synthetic/private/live checks; these tests exercise transfer and
cleanup semantics, including the ordinary console output bound.
"""
import argparse
import ctypes as C
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from export_scene_actors import capture,reconcile,CaptureError,PAGE_BYTES,MAX_BYTES
from scene_actors import PROFILES

parser=argparse.ArgumentParser(add_help=False);parser.add_argument('--library',type=Path,required=True)
options,remaining=parser.parse_known_args();LIBRARY=options.library.resolve()


class ExportTests(unittest.TestCase):
    def test_direct_slot_export_follows_empty_pages_and_preserves_equal_names(self):
        from actor_export_query import query
        from actor_export_summary import summarize
        from export_scene_actor_slots import capture as export_slots, FORMAT

        self.query('''
            local a={{class_name='Root',ordinal=1}}
            local b={a[1],{class_name='Child',ordinal=1}}
            fdk.scene_identity=function() return {kind='path',value='scene/first.json',atomic=false} end
            slot_calls=0
            fdk.scene_paths_snapshot=function()
                return {scene_count=2,atomic=false,scenes={{path=a,slot_count=65},{path=b,parent_index=1,slot_count=1}}}
            end
            fdk.scene_actor_slots_by_path=function(path,first,limit)
                slot_calls=slot_calls+1
                assert(limit==64)
                local root=#path==1
                local number=root and 65 or 1
                local examined=math.min(limit,number-first+1)
                local rows={}
                if not root or first==65 then
                    rows[1]={path=path,direct_slot=first,class_name='Actor',first_name=string.char(129,255)}
                end
                return {first_slot=first,slot_count=number,examined_slots=examined,skipped_slots=examined-#rows,
                    next_slot=first+examined<=number and first+examined or nil,slots=rows,truncated=false,atomic=false}
            end
        ''')
        exported=export_slots(self.query,self.profile)
        self.assertEqual(exported['format'],FORMAT)
        self.assertEqual(exported['transfer'],dict(mode='direct-slot-pages',page_size=64,sweeps=2,pages=6))
        self.assertEqual(self.query('return tostring(slot_calls)'), '6')
        exported.update(mod='Synthetic',identity=dict(pid=20,creation_filetime=30,image_base=40,
            path='C:/Games/'+self.profile['executable'],executable_sha256=self.profile['sha256'],
            module=dict(name='fdkss.dll',path='C:/Stage/fdkss.dll',base=50,size=60,disk_sha256='a'*64)))
        summary=summarize(exported)
        self.assertEqual((summary['stored_references'],summary['direct_slots'],summary['skipped_slots']),(2,66,64))
        spec=dict(format='fdkss.actor-export-query',version=1,where={'stored_string':{'slot':1,'hex_equals':'81ff'}})
        result=query(exported,spec,all_records=True)
        self.assertEqual(result['scene_identity'],dict(kind='path',value='scene/first.json',atomic=False))
        self.assertEqual([(r['value']['scene_index'],r['value']['direct_slot']) for r in result['records']],[(1,65),(2,1)])
        self.assertEqual(result['omitted_records'],0)
        spec['where']['scene_path']=exported['snapshot']['scenes'][1]['path']
        self.assertEqual(query(exported,spec,all_records=True)['matched_references'],1)
        unscoped = dict(exported,version=1)
        del unscoped['scene_identity']
        self.assertNotIn('scene_identity',query(unscoped,spec,all_records=True))
        spec['where']['stored_string']={'slot':1,'hash_equals':1}
        with self.assertRaises(ValueError):query(exported,spec)

    def test_direct_slot_export_through_large_copied_tree(self):
        from export_scene_actor_slots import capture as export_slots

        # Only the low-level typed records are synthetic. Exercise the public
        # tree, path, Actor page and locator decoders on both export sweeps.
        self.query('''
            fdk.scene_identity=function() return {kind='path',value='scene/large.json',atomic=false} end
            local root=string.pack('<I1s1',1,'Root')
            local child=root..string.pack('<I1s1',1,'Child')
            local nodes=string.pack('<I4I4c128I4I4c128',0,4096,'Root',1,4096,'Child')
            local bytes=string.pack('<I4c128I4I4c32I4I4c32fffffff',
                7,'.?AVActor@fdk@@',1,0,'a',0,0,'',0,0,0,0,0,0,1)
            fdk.binding_kind=function(name)
                if name=='engine.scene_tree' or name=='engine.scene_actor_page_by_path' then return 'typed' end
            end
            fdk.invoke=function(name,path,first,limit)
                if name=='engine.scene_tree' then return 8192,2,nodes end
                assert(name=='engine.scene_actor_page_by_path' and (path==root or path==child))
                assert(first>=1 and first<=4033 and limit==64)
                local index=path==root and 1 or 2
                return 64,2,1,0,bytes:rep(64),string.pack('<I4',index):rep(64),nodes
            end
        ''')
        exported=export_slots(self.query,self.profile)
        self.assertEqual(exported['transfer']['pages'],256)
        self.assertEqual(exported['snapshot']['actor_count'],8192)
        actors=exported['snapshot']['actors']
        self.assertEqual([(r['scene_index'],r['direct_slot']) for r in actors[4095:4097]],[(1,4096),(2,1)])
        self.assertEqual(actors[-1],dict(scene_index=2,direct_slot=4096,class_name='.?AVActor@fdk@@',name_hex='61'))

    def test_direct_slot_export_refuses_wrong_continuation_and_changing_rows(self):
        from export_scene_actor_slots import capture as export_slots

        self.query('''
            local path={{class_name='Root',ordinal=1}}
            fdk.scene_identity=function() return {kind='path',value='scene/first.json',atomic=false} end
            calls=0
            fdk.scene_paths_snapshot=function()
                return {scene_count=1,atomic=false,scenes={{path=path,slot_count=1}}}
            end
            fdk.scene_actor_slots_by_path=function()
                calls=calls+1
                return {first_slot=1,slot_count=1,examined_slots=1,skipped_slots=0,truncated=false,atomic=false,
                    next_slot=bad_cursor,slots={{path=path,direct_slot=1,class_name='Actor',first_name=tostring(calls)}}}
            end
            bad_cursor=2
        ''')
        with self.assertRaisesRegex(ValueError,'continuation'):
            export_slots(self.query,self.profile)
        self.query('bad_cursor=nil')
        with self.assertRaisesRegex(ValueError,'changed between traversal passes'):
            export_slots(self.query,self.profile)
        self.query('fdk.scene_paths_snapshot=function() return nil end')
        exported=export_slots(self.query,self.profile)
        self.assertIsNone(exported['snapshot'])
        self.assertEqual(exported['transfer']['pages'],0)

    def test_direct_slot_export_keeps_physical_count_at_portable_limit(self):
        from export_scene_actor_slots import capture as export_slots

        self.query('''
            local path={{class_name='Root',ordinal=1}}
            fdk.scene_identity=function() return {kind='path',value='scene/first.json',atomic=false} end
            fdk.scene_paths_snapshot=function()
                return {scene_count=1,atomic=false,scenes={{path=path,slot_count=4097}}}
            end
            fdk.scene_actor_slots_by_path=function(_,first,limit)
                local last=math.min(first+limit-1,4096)
                local examined=last-first+1
                local rows={}
                if last==4096 then
                    rows[1]={path=path,direct_slot=4096,class_name='Actor',first_name=''}
                end
                return {first_slot=first,slot_count=4097,examined_slots=examined,skipped_slots=examined-#rows,
                    next_slot=last<4096 and last+1 or nil,slots=rows,truncated=true,atomic=false}
            end
        ''')
        result=export_slots(self.query,self.profile)
        self.assertEqual(result['transfer']['pages'],128)
        self.assertEqual(result['snapshot']['scenes'][0]['slot_count'],4097)
        self.assertEqual(result['snapshot']['scenes'][0]['skipped_slots'],4095)
        self.assertEqual(result['snapshot']['actors'][0]['direct_slot'],4096)

    def test_scene_changes_refuse_equal_slot_trees_and_guarded_inspection(self):
        from export_scene_actor_slots import capture as export_slots
        from inspect_exported_actor_slot import inspect

        path = [dict(class_name='Root',ordinal=1)]
        locator = dict(direct_slot=1,class_name='Actor',name_hex='81ff')
        scene = dict(kind='path',value='scene/first.json',atomic=False)
        self.query('''
            current='scene/first.json'
            fdk.scene_identity=function() return current and {kind='path',value=current,atomic=false} end
            fdk.scene_paths_snapshot=function()
                current='scene/second.json'
                return {scene_count=1,atomic=false,scenes={{path={{class_name='Root',ordinal=1}},slot_count=0}}}
            end
            fdk.scene_actor_slots_by_path=function()
                return {first_slot=1,slot_count=0,examined_slots=0,skipped_slots=0,slots={},truncated=false,atomic=false}
            end
            reads=0
            fdk.scene_actor_slot_query=function(path,slot,class,name)
                assert(path[1].class_name=='Root' and slot==1 and class=='Actor' and name==string.char(129,255))
                return {copy_properties=function()
                    reads=reads+1
                    if change_after_read then current='scene/second.json' end
                    return {state='unique',count=1,atomic=false,values={class='Actor',scene_class='Root',position={1,2,3}}}
                end}
            end
        ''')
        with self.assertRaisesRegex(ValueError,'Stored Scene identity changed'):
            export_slots(self.query,self.profile)
        def run():
            return inspect(self.query,self.profile,timeout=1,scene=scene,path=path,locator=locator)
        self.assertEqual(run(),dict(status='scene-changed',values=None,atomic=False))
        self.assertEqual(self.query('return tostring(reads)'), '0')
        self.query("current='scene/first.json'")
        self.assertEqual(run()['values'],dict(class_name='Actor',scene_class='Root',position=[1,2,3]))
        self.query('change_after_read=true')
        self.assertEqual(run(),dict(status='scene-changed',values=None,atomic=False))
        self.query('current=nil')
        self.assertEqual(run(),dict(status='scene-unavailable',values=None,atomic=False))

    def test_observed_load_invalidates_a_saved_slot_even_when_the_path_matches(self):
        from actor_export_query import query
        from actor_export_summary import summarize
        from export_scene_actor_slots import capture as capture_slots
        from inspect_exported_actor_slot import inspect

        self.query('''
            local root={{class_name='Root',ordinal=1}}
            sequence=0
            load_supported=true
            reads=0
            fdk.binding_kind=function(name)
                if name=='engine.scene_load' and load_supported then return 'typed' end
            end
            fdk.scene_load_snapshot=function()
                if sequence==0 then return nil end
                return {sequence=sequence,path='scene/same.json',succeeded=true}
            end
            fdk.scene_identity=function()
                if advance_after_read and reads>0 then sequence=sequence+1 end
                return {kind='path',value='scene/same.json',atomic=false}
            end
            fdk.scene_paths_snapshot=function()
                return {scene_count=1,atomic=false,scenes={{path=root,slot_count=1}}}
            end
            fdk.scene_actor_slots_by_path=function()
                if advance_during_export then sequence=sequence+1 end
                return {first_slot=1,slot_count=1,examined_slots=1,skipped_slots=0,truncated=false,atomic=false,
                    slots={{path=root,direct_slot=1,class_name='Actor',first_name='same'}}}
            end
            fdk.scene_actor_slot_query=function()
                return {copy_properties=function()
                    reads=reads+1
                    return {state='unique',count=1,atomic=false,values={class='Actor',scene_class='Root',position={1,2,3}}}
                end}
            end
        ''')
        exported = capture_slots(self.query,self.profile)
        self.assertEqual((exported['version'],exported['scene_load_sequence']),(3,0))
        exported.update(mod='Synthetic',identity=dict(pid=20,creation_filetime=30,image_base=40,
            path='C:/Games/'+self.profile['executable'],executable_sha256=self.profile['sha256'],
            module=dict(name='fdkss.dll',path='C:/Stage/fdkss.dll',base=50,size=60,disk_sha256='a'*64)))
        self.assertEqual(summarize(exported)['scene_load_sequence'],0)
        spec = dict(format='fdkss.actor-export-query',version=1,where={'class_name':'Actor'})
        self.assertEqual(query(exported,spec)['scene_load_sequence'],0)
        with self.assertRaises(ValueError):
            summarize(dict(exported,scene_load_sequence=True))
        with self.assertRaises(ValueError):
            summarize(dict(exported,version=2))

        path = exported['snapshot']['scenes'][0]['path']
        locator = exported['snapshot']['actors'][0]

        def run(sequence):
            return inspect(self.query,self.profile,timeout=1,scene=exported['scene_identity'],path=path,
                           locator=locator,scene_load_sequence=sequence)

        self.assertEqual(run(0)['status'],'unique')
        self.query('sequence=1; reads=0')
        self.assertEqual(run(0),dict(status='scene-changed',values=None,atomic=False))
        self.assertEqual(self.query('return reads'),'0')
        self.assertEqual(run(None)['status'],'unique')
        self.query('reads=0; advance_after_read=true')
        self.assertEqual(run(1),dict(status='scene-changed',values=None,atomic=False))
        self.assertEqual(self.query('return reads'),'1')
        self.query('advance_after_read=false; load_supported=false')
        self.assertEqual(run(1),dict(status='scene-unavailable',values=None,atomic=False))
        self.assertEqual(capture_slots(self.query,self.profile)['version'],2)
        self.query('load_supported=true; advance_during_export=true')
        with self.assertRaisesRegex(ValueError,'Observed Scene load changed'):
            capture_slots(self.query,self.profile)

    def test_same_load_inspection_copies_the_current_matching_occupant(self):
        from inspect_exported_actor_slot import inspect

        scene = dict(kind='path',value='scene/same.json',atomic=False)
        path = [dict(class_name='Root',ordinal=1)]
        locator = dict(direct_slot=1,class_name='Actor',name_hex='81ff')
        self.query('''
            reads=0
            fdk.binding_kind=function(name) if name=='engine.scene_load' then return 'typed' end end
            fdk.scene_load_snapshot=function() return {sequence=2} end
            fdk.scene_identity=function() return {kind='path',value='scene/same.json',atomic=false} end
            fdk.scene_actor_slot_query=function(path,slot,class,name)
                assert(path[1].class_name=='Root' and slot==1 and class=='Actor' and name==string.char(129,255))
                return {copy_properties=function()
                    reads=reads+1
                    if not occupant then return {state='missing',count=0,atomic=false} end
                    return {state='unique',count=1,atomic=false,values=occupant}
                end}
            end
        ''')

        def run(sequence):
            return inspect(self.query,self.profile,timeout=1,scene=scene,path=path,
                           locator=locator,scene_load_sequence=sequence)

        stale = dict(status='scene-changed',values=None,atomic=False)
        self.assertEqual(run(1),stale)
        self.assertEqual(run(2),dict(status='missing',values=None,atomic=False))
        self.query("occupant={class='Actor',scene_class='Root',position={1,2,3}}")
        first = run(2)
        self.query("occupant={class='Actor',scene_class='Root',position={4,5,6}}")
        self.assertEqual(run(1),stale)
        second = run(2)
        self.assertEqual(self.query('return reads'),'3')
        for result,xyz in ((first,[1,2,3]),(second,[4,5,6])):
            self.assertEqual(result,dict(status='unique',atomic=False,
                values=dict(class_name='Actor',scene_class='Root',position=xyz)))

    def slot_artifact(self, game='ysx', count=3):
        from export_scene_actor_slots import FORMAT, PROFILES as slot_profiles, SCENE_KINDS, SKY_PROFILES, page_count

        profile = slot_profiles[game]
        root = [dict(class_name='Root', ordinal=1)]
        child = root + [dict(class_name='Child', ordinal=1)]
        scenes = [dict(path=root, parent_index=None, slot_count=65, skipped_slots=64),
                  dict(path=child, parent_index=1, slot_count=count-1, skipped_slots=0)]
        actors = [dict(scene_index=1, direct_slot=65, class_name='Actor', name_hex='81ff')]
        actors.extend(dict(scene_index=2, direct_slot=i, class_name='Actor', name_hex='81ff') for i in range(1, count))
        snapshot = dict(actor_count=count, scene_count=2, actors=actors, scenes=scenes, atomic=False)
        identity = dict(pid=20, creation_filetime=30, image_base=40, path='C:/Games/'+profile['executable'],
                        executable_sha256=profile['sha256'], module=dict(name='fdkss.dll', path='C:/Stage/fdkss.dll',
                                                                       base=50, size=60, disk_sha256='a'*64))
        artifact = dict(format=FORMAT, version=2, game=game, build_sha256=profile['sha256'], snapshot=snapshot,
                        mod='Synthetic', identity=identity, scope='Synthetic direct slots',
                        scene_identity=dict(kind=SCENE_KINDS[game], value='same', atomic=False),
                        transfer=dict(mode='direct-slot-pages', page_size=64, sweeps=2, pages=2*page_count(snapshot)))
        if game not in SKY_PROFILES:
            artifact.update(version=3, scene_load_sequence=7)
        return artifact

    def inspect_cli(self, artifact, numbers, *, open_process=True, query=None, check_slot_count=False):
        import hashlib
        import io
        from contextlib import redirect_stdout
        import inspect_exported_actor_slot as client

        def live(pid, mod, profile, *, operation, require_module, expected_identity):
            self.assertTrue(require_module)
            self.assertEqual((pid, mod, profile['id'], expected_identity),
                             (20, 'Synthetic', artifact['game'], artifact['identity']))
            result = operation(query or self.query, profile, timeout=20)
            return dict(result, identity=expected_identity, game=profile['id'], mod=mod)

        source = self.root/'slots.json'
        source.write_text(json.dumps(artifact), encoding='utf8')
        output = io.StringIO()
        args = [str(source)] + [arg for n in numbers for arg in ('--record', str(n))]
        if check_slot_count:
            args.append('--check-slot-count')
        with patch.object(client, 'live', side_effect=live) as opened, redirect_stdout(output):
            code = client.main(args)
        self.assertEqual(opened.call_count, int(open_process))
        value = json.loads(output.getvalue())
        if value['status'] != 'rejected':
            self.assertEqual(value['artifact_sha256'], hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertFalse(value['atomic'])
        return code, value

    def slot_runtime(self, artifact):
        self.query("""
            reads=0; seq=7; scene='same'; mode='normal'
            fdk.call=function() return '@SHA@' end
            fdk.binding_kind=function() if seq then return 'typed' end end
            fdk.scene_load_snapshot=function() return {sequence=seq} end
            fdk.scene_identity=function()
                if scene then return {kind='@KIND@',value=scene,atomic=false} end
            end
            fdk.scene_actor_slot_query=function(path,slot,class,name)
                assert(class=='Actor' and name==string.char(129,255))
                assert((#path==1 and slot==65) or (#path==2 and path[2].class_name=='Child'))
                return {copy_properties=function(_,props)
                    reads=reads+1
                    if mode=='empty-room' then return {state='missing',count=0,atomic=false} end
                    if reads==2 then
                        if mode=='reload' then seq=8 end
                        if mode=='change' then scene='other' end
                        if mode=='unavailable' then scene=nil end
                        if mode=='unsupported' then seq=nil end
                        if mode=='missing' or mode=='absent' then return {state=mode,atomic=false} end
                    end
                    local v={class=class,scene_class=path[#path].class_name}
                    local x=mode=='signed-zero' and -0.0 or slot
                    if '@KIND@'=='map_id' then
                        assert(props[3]=='position_x' and props[5]=='position_z')
                        v.position_x,v.position_y,v.position_z=x,#path,reads
                    else
                        assert(props[3]=='position')
                        v.position={x,#path,reads}
                    end
                    return {state='unique',count=1,atomic=false,values=v}
                end}
            end
        """.replace('@SHA@',artifact['build_sha256']).replace('@KIND@',artifact['scene_identity']['kind']))

    def counted_runtime(self, artifact):
        self.slot_runtime(artifact)
        self.query("""
            pages=0; counts={Root=65,Child=2}; on_page=nil
            fdk.scene_actor_slots_by_path=function(path,first,limit)
                assert(first==1 and limit==1 and path[1].class_name=='Root' and path[1].ordinal==1)
                pages=pages+1
                local page={first_slot=first,slot_count=counts[path[#path].class_name],atomic=false}
                if on_page then return on_page(page) end
                return page
            end
        """)

    def test_slot_count_guard_uses_each_saved_owner_on_all_profiles(self):
        from export_scene_actor_slots import PROFILES as slot_profiles

        for game in slot_profiles:
            with self.subTest(game=game):
                artifact = self.slot_artifact(game)
                self.counted_runtime(artifact)
                code, group = self.inspect_cli(artifact, [3, 1, 2], check_slot_count=True)
                self.assertEqual((code, group['status'], group['slot_count_guard']), (0, 'complete', True))
                self.assertEqual([r['values']['position'] for r in group['records']], [[2,2,1],[65,1,2],[1,2,3]])
                self.assertEqual(self.query("return pages..'/'..reads"), '6/3')
                self.query('counts.Root=64')
                code, one = self.inspect_cli(artifact, [1], check_slot_count=True)
                self.assertEqual((code, one['status'], one['values']), (1, 'slot-count-changed', None))
                self.assertIs(one['slot_count_guard'], True)
                self.assertEqual(self.query("return pages..'/'..reads"), '7/3')
                code, legacy = self.inspect_cli(artifact, [1])
                self.assertEqual((code, legacy['status']), (0, 'unique'))
                self.assertNotIn('slot_count_guard', legacy)
                self.assertEqual(self.query("return pages..'/'..reads"), '7/4')

    def test_changed_slot_count_discards_the_group_before_or_after_a_copy(self):
        artifact = self.slot_artifact('kyoto')
        for page_number, reads in ((1,0), (2,1), (3,1), (4,2), (6,3)):
            for changed, status in (('p.slot_count=0', 'slot-count-changed'),
                                    ('p.slot_count=p.slot_count+1', 'slot-count-changed'),
                                    ('p=nil', 'scene-unavailable'),
                                    ("scene='other'", 'scene-changed'),
                                    ('seq=8', 'scene-changed')):
                with self.subTest(page=page_number, change=changed):
                    self.counted_runtime(artifact)
                    self.query(f'on_page=function(p) if pages=={page_number} then {changed} end return p end')
                    code, group = self.inspect_cli(artifact, [2,1,3], check_slot_count=True)
                    self.assertEqual((code, group['status'], group['records']), (1, status, []))
                    self.assertEqual(self.query("return pages..'/'..reads"), f'{page_number}/{reads}')

    def test_count_guard_uses_full_vector_including_skips_and_truncation(self):
        from export_scene_actor_slots import page_count

        artifact = self.slot_artifact()
        snapshot = artifact['snapshot']
        snapshot['scenes'][0].update(slot_count=4097, skipped_slots=4095)
        artifact['transfer']['pages'] = 2 * page_count(snapshot)
        self.counted_runtime(artifact)
        self.query('counts.Root=4097')
        code, result = self.inspect_cli(artifact, [1], check_slot_count=True)
        self.assertEqual((code, result['status']), (0, 'unique'))
        self.query('counts.Root=4096')
        code, result = self.inspect_cli(artifact, [1], check_slot_count=True)
        self.assertEqual((code, result['status'], result['values']), (1, 'slot-count-changed', None))
        self.assertEqual(self.query('return reads'), '1')

    def test_count_guard_cannot_identify_a_replacement_with_equal_size(self):
        artifact = self.slot_artifact('kyoto')
        self.counted_runtime(artifact)
        for mode, status, xyz in (('normal','unique',[65,1,1]), ('empty-room','missing',None),
                                  ('normal','unique',[65,1,3])):
            self.query(f"mode='{mode}'")
            code, row = self.inspect_cli(artifact, [1], check_slot_count=True)
            self.assertEqual((code, row['status']), (int(xyz is None), status))
            self.assertEqual(row['values'] and row['values']['position'], xyz)
        self.assertEqual(self.query('return pages'), '6')

    def test_count_guard_rejects_malformed_page_without_partial_values(self):
        artifact = self.slot_artifact()
        for change in ('p.slot_count=-1','p.slot_count=1.5','p.slot_count=true','p.slot_count=nil',
                       'p.slot_count=16385','p.first_slot=2','p.atomic=true'):
            with self.subTest(change=change):
                self.counted_runtime(artifact)
                self.query(f'on_page=function(p) if pages==3 then {change} end return p end')
                code, result = self.inspect_cli(artifact, [1,2], check_slot_count=True)
                self.assertEqual((code, result['status']), (1, 'rejected'))
                self.assertNotIn('records', result)
                self.assertIn('Invalid Scene slot count', result['reason'])
                self.assertEqual(self.query('return reads'), '1')

    def test_slot_count_guard_refuses_invalid_expectations_and_unsolicited_results(self):
        from export_scene_actor_slots import PROFILES as slot_profiles
        from inspect_exported_actor_slot import inspect

        artifact = self.slot_artifact()
        snapshot = artifact['snapshot']
        query = unittest.mock.Mock()
        for count in (True, 0, 64, 65.0, '65', 16385):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, 'Invalid saved Scene slot count'):
                inspect(query, slot_profiles[artifact['game']], timeout=1, scene=artifact['scene_identity'],
                        path=snapshot['scenes'][0]['path'], locator=snapshot['actors'][0], expected_slot_count=count)
        query.assert_not_called()
        for enabled, reply in ((False,'["slot-count-changed",null]'), (True,'["slot-count-changed",{}]')):
            code, result = self.inspect_cli(artifact, [1], check_slot_count=enabled, query=lambda source:reply)
            self.assertEqual((code, result['status']), (1, 'rejected'))
            self.assertNotIn('values', result)

    def test_count_guard_keeps_the_group_deadline_and_selection_limit(self):
        artifact = self.slot_artifact(count=65)
        self.counted_runtime(artifact)
        self.query('counts.Child=64')
        code, group = self.inspect_cli(artifact, range(64,0,-1), check_slot_count=True)
        self.assertEqual((code, len(group['records']), self.query('return pages')), (0, 64, '128'))
        code, group = self.inspect_cli(artifact, range(65,0,-1), check_slot_count=True, open_process=False)
        self.assertEqual((code, group['status']), (1, 'rejected'))
        with patch('inspect_exported_actor_slot.time.monotonic', side_effect=[0,1,2,3,21]):
            code, group = self.inspect_cli(artifact, [1,2,3], check_slot_count=True)
        self.assertEqual((code, group['status'], self.query('return pages')), (1, 'rejected', '132'))
        self.assertNotIn('records', group)

    def test_inspect_export_records_preserves_order_for_all_profiles_and_single_result(self):
        from export_scene_actor_slots import PROFILES as slot_profiles
        for game in slot_profiles:
            with self.subTest(game=game):
                artifact = self.slot_artifact(game)
                self.slot_runtime(artifact)
                code, result = self.inspect_cli(artifact, [3, 1, 2])
                self.assertEqual((code, result['format'], result['version'], result['status']),
                                 (0, 'fdkss.actor-slot-inspections', 1, 'complete'))
                self.assertEqual([(r['source_ordinal'], r['scene_index'], r['direct_slot'], r['values']['position'])
                                  for r in result['records']], [(3,2,2,[2,2,1]), (1,1,65,[65,1,2]), (2,2,1,[1,2,3])])
                self.assertTrue(all(r['status']=='unique' and r['atomic'] is False for r in result['records']))
                code, single = self.inspect_cli(artifact, [1])
                self.assertEqual((code, single['format'], single['version'], single['status'], single['source_ordinal']),
                                 (0, 'fdkss.actor-slot-inspection', 1, 'unique', 1))
                self.assertEqual(single['values']['position'], [65,1,4])
                self.assertNotIn('records',single)

    def test_inspect_same_export_across_room_exit_and_reentry(self):
        from export_scene_actor_slots import PROFILES as slot_profiles

        # Five locators disappear and return before the Scene guard changes.
        selection = [6, 2, 5, 3, 4]
        for game in slot_profiles:
            with self.subTest(game=game):
                artifact = self.slot_artifact(game, count=6)
                self.slot_runtime(artifact)
                first_code, first = self.inspect_cli(artifact, selection)
                self.query("mode='empty-room'")
                gap_code, gap = self.inspect_cli(artifact, selection)
                self.query("mode='normal'")
                last_code, last = self.inspect_cli(artifact, selection)

                self.assertEqual((first_code, gap_code, last_code), (0, 1, 0))
                self.assertEqual([r['status'] for r in (first, gap, last)],
                                 ['complete', 'incomplete', 'complete'])
                for response in (first, gap, last):
                    self.assertEqual([(r['source_ordinal'], r['scene_index'], r['direct_slot'])
                                      for r in response['records']], [(n, 2, n - 1) for n in selection])
                    self.assertTrue(all(r['atomic'] is False for r in response['records']))
                self.assertTrue(all(r['status'] == 'missing' and r['values'] is None for r in gap['records']))
                for response, start in ((first, 1), (last, 11)):
                    self.assertTrue(all(r['status'] == 'unique' for r in response['records']))
                    self.assertEqual([r['values']['position'] for r in response['records']],
                                     [[n - 1, 2, i] for i, n in enumerate(selection, start)])
                # Invalidate the same export. A rejected guard must not read any more slots.
                self.query('seq=8' if 'scene_load_sequence' in artifact else "scene='other'")
                code, stale = self.inspect_cli(artifact, selection)
                self.assertEqual((code, stale['status'], stale['records']), (1, 'scene-changed', []))
                self.assertEqual(self.query('return reads'), '15')

    def test_saved_process_and_module_guard_each_group_read(self):
        import io
        from contextlib import nullcontext, redirect_stdout
        from types import SimpleNamespace
        from unittest.mock import Mock
        from export_scene_actor_slots import PROFILES as profiles
        from inspect_exported_actor_slot import main

        # Keep the CLI and live() checks. Only the process and console are synthetic.
        def inspect(artifact, *, new_creation=False, change_at=None):
            saved = artifact['identity']
            self.slot_runtime(artifact)
            process = SimpleNamespace(handle=1, path=saved['path'], base=saved['image_base'])

            def times(handle, creation, *unused):
                self.assertEqual(handle, process.handle)
                C.cast(creation, C.POINTER(C.c_uint64))[0] = saved['creation_filetime'] + int(new_creation)
                return 1

            def opened(proc, profile):
                self.assertIs(proc, process)
                self.assertEqual(profile['id'], artifact['game'])
                module = saved['module']
                if change_at is not None and status.call_count >= change_at:
                    module = dict(module, base=module['base'] + 1)
                return dict(modules=[module])

            def execute(pid, mod, source, *, timeout):
                self.assertEqual((pid, mod), (saved['pid'], artifact['mod']))
                return self.query(source)

            status = Mock(side_effect=opened)
            console = Mock(side_effect=execute)
            backend = SimpleNamespace(kernel=SimpleNamespace(GetProcessTimes=Mock(side_effect=times)),
                                      ProfileProcess=lambda pid, profile: nullcontext(process))
            source = self.root/'slots.json'
            source.write_text(json.dumps(artifact), encoding='utf8')
            out = io.StringIO()
            with patch.dict(sys.modules, game_live_backend=backend, console=SimpleNamespace(execute=console),
                            runtime_status=SimpleNamespace(opened_process_identity=status)), redirect_stdout(out):
                code = main([str(source), '--record', '2', '--record', '1'])
            return code, json.loads(out.getvalue()), console.call_count

        for game in profiles:
            with self.subTest(game=game):
                artifact = self.slot_artifact(game)
                code, result, calls = inspect(artifact)
                self.assertEqual((code, result['status'], calls), (0, 'complete', 2))
                self.assertEqual([r['source_ordinal'] for r in result['records']], [2, 1])
                # Compare the saved identity, then check before and after each send.
                for change, sends in ((dict(new_creation=True), 0), (dict(change_at=1), 0),
                                      (dict(change_at=2), 0), (dict(change_at=3), 1),
                                      (dict(change_at=4), 1), (dict(change_at=5), 2)):
                    with self.subTest(change=change):
                        code, result, calls = inspect(artifact, **change)
                        self.assertEqual((code, result['status'], calls), (1, 'rejected', sends))
                        self.assertIn('process or module', result['reason'])
                        self.assertNotIn('records', result)
                        self.assertNotIn('values', result)

    def test_round_trip_to_identical_slots_checks_the_saved_scene_guard(self):
        from export_scene_actor_slots import PROFILES as profiles, SKY_PROFILES, capture as export_slots
        from run_game_tests import select_profile

        # Return to an identical tree. The first two reads of each visit also
        # yield identical positions. Only a typed loader can report the round trip.
        for game in profiles:
            with self.subTest(game=game):
                profile = select_profile(game, 'core-lifecycle')
                template = self.slot_artifact(game)
                self.slot_runtime(template)
                self.query("""
                    local root={{class_name='Root',ordinal=1}}
                    local child={root[1],{class_name='Child',ordinal=1}}
                    fdk.scene_paths_snapshot=function()
                        return {scene_count=2,atomic=false,scenes={{path=root,slot_count=0},
                            {path=child,parent_index=1,slot_count=2}}}
                    end
                    fdk.scene_actor_slots_by_path=function(path)
                        local slots={}
                        if #path==2 then
                            for i=1,2 do
                                slots[i]={path=path,direct_slot=i,class_name='Actor',first_name=string.char(129,255)}
                            end
                        end
                        return {first_slot=1,slot_count=#slots,examined_slots=#slots,skipped_slots=0,
                            slots=slots,truncated=false,atomic=false}
                    end
                """)

                def visit(name, sequence):
                    self.query(f"scene='{name}'; seq={sequence if game not in SKY_PROFILES else 'nil'}; reads=0")
                    return dict(export_slots(self.query, profile), identity=template['identity'], mod='Synthetic')

                first = visit('same', 7)
                code, original = self.inspect_cli(first, [2, 1])
                self.assertEqual((code, original['status']), (0, 'complete'))
                away = visit('other', 8)
                code, stale = self.inspect_cli(first, [2, 1])
                self.assertEqual((code, stale['status'], stale['records']), (1, 'scene-changed', []))
                self.assertEqual(self.query('return reads'), '0')

                current = visit('same', 9)
                self.assertEqual(current['scene_identity'], first['scene_identity'])
                self.assertEqual(current['snapshot'], first['snapshot'])
                code, stale = self.inspect_cli(away, [1])
                self.assertEqual((code, stale['status'], stale['values']), (1, 'scene-changed', None))
                self.assertEqual(self.query('return reads'), '0')
                if game in SKY_PROFILES:
                    # Map-only guards cannot distinguish separate visits to the same map.
                    self.assertEqual(current, first)
                    self.assertEqual(current['version'], 2)
                    code, match = self.inspect_cli(first, [2, 1])
                    self.assertEqual((code, match['records']), (0, original['records']))
                    self.query('reads=0')
                else:
                    self.assertEqual([a['scene_load_sequence'] for a in (first, away, current)], [7, 8, 9])
                    code, stale = self.inspect_cli(first, [1])
                    self.assertEqual((code, stale['status'], stale['values']), (1, 'scene-changed', None))
                    code, stale = self.inspect_cli(first, [2, 1])
                    self.assertEqual((code, stale['status'], stale['records']), (1, 'scene-changed', []))
                    self.assertEqual(self.query('return reads'), '0')
                code, fresh = self.inspect_cli(current, [2, 1])
                self.assertEqual((code, fresh['records']), (0, original['records']))
                self.assertEqual(self.query('return reads'), '2')

    def test_inspect_preserves_negative_zero_in_single_and_group_output(self):
        import struct
        for game in ('sky2', 'ysx'):
            artifact = self.slot_artifact(game)
            self.slot_runtime(artifact)
            self.query("mode='signed-zero'")
            for numbers in ([1], [2, 1]):
                with self.subTest(game=game, numbers=numbers):
                    code, result = self.inspect_cli(artifact, numbers)
                    self.assertEqual(code, 0)
                    for row in result.get('records', [result]):
                        self.assertEqual(struct.pack('<f', row['values']['position'][0]), struct.pack('<f', -0.0))

    def test_inspect_group_discards_values_on_late_scene_or_transport_failure(self):
        artifact = self.slot_artifact()
        self.slot_runtime(artifact)
        for mode, status in [('reload','scene-changed'), ('change','scene-changed'),
                             ('unavailable','scene-unavailable'), ('unsupported','scene-unavailable')]:
            with self.subTest(mode=mode):
                self.query(f"reads=0;seq=7;scene='same';mode='{mode}'")
                code, value = self.inspect_cli(artifact, [1, 2, 3])
                self.assertEqual((code, value['status'], value['records']), (1, status, []))
                self.assertEqual(self.query('return reads'), '2')
        for mode in ('missing','absent'):
            self.query(f"reads=0;seq=7;scene='same';mode='{mode}'")
            code, value = self.inspect_cli(artifact, [1, 2, 3])
            self.assertEqual((code, value['status']), (1, 'incomplete'))
            self.assertEqual([r['status'] for r in value['records']], ['unique', mode, 'unique'])
            self.assertIsNone(value['records'][1]['values'])
        self.query("reads=0;mode='normal'")
        for fault in (ValueError('Identity changed'), '["unique",null]', '["unknown",null]'):
            code, result = self.inspect_cli(artifact, [1, 2, 3], query=unittest.mock.Mock(
                side_effect=['["unique",{"class_name":"Actor","scene_class":"Root","position":[1,2,3]}]',fault]))
            self.assertEqual((code, result['status']), (1, 'rejected'))
            self.assertNotIn('records',result)
        with patch('inspect_exported_actor_slot.time.monotonic',side_effect=[0,1,2,3,21]):
            code, result = self.inspect_cli(artifact, [1, 2, 3])
        self.assertEqual((code,result['status'],self.query('return reads')), (1,'rejected','2'))
        self.assertNotIn('records',result)

    def test_inspect_group_checks_whole_selection_before_open(self):
        artifact = self.slot_artifact(count=65)
        for numbers in ([1, 0], [1, 66], [1, 2, 1], [1, -1], range(1, 66)):
            code, result = self.inspect_cli(artifact, numbers, open_process=False)
            self.assertEqual((code,result['status']), (1,'rejected'))
        self.slot_runtime(artifact)
        code, value = self.inspect_cli(artifact, range(64, 0, -1))
        self.assertEqual((code,len(value['records']),self.query('return reads')), (0,64,'64'))
        artifact['snapshot']['actors'][-1]['direct_slot']=0
        code, result = self.inspect_cli(artifact, [1, 2], open_process=False)
        self.assertEqual((code,result['status']), (1,'rejected'))

    def query_with_flush(self,source):
        if sys.platform!='win32':
            return self.query(source)
        control=C.CDLL('ucrtbase')._controlfp_s
        current=C.c_uint()
        mask=0x03000000  # _MCW_DN
        self.assertEqual(control(C.byref(current),0,0),0)
        saved=current.value
        try:
            self.assertEqual(control(C.byref(current),0x01000000,mask),0)  # _DN_FLUSH
            self.assertEqual(current.value&mask,0x01000000)
            return self.query(source)
        finally:
            self.assertEqual(control(C.byref(current),saved,mask),0)

    def test_spatial_and_detail_transports_match_float32_words_with_flush_enabled(self):
        import struct
        from export_scene_actor_spatial import capture as spatial_capture
        from export_scene_actor_details import capture as details_capture

        self.query("""local t={2^-149,-2^-149,-0.0}
            local q={(2^23-1)*2^-149,2^-126,(2^24-1)*2^104,1}
            local class='.?AVBasicActor@fdk@@'
            fdk.scene_actor_spatial_snapshot=function()
                return {actor_count=1,scene_count=1,atomic=false,
                        actors={{class_name=class,translation=t,rotation_xyzw=q}}}
            end
            fdk.scene_actor_details_snapshot=function()
                local s=fdk.scene_actor_spatial_snapshot()
                s.string_hashes={true}
                s.actors[1].update_flags=0
                s.actors[1].strings={{hex='',hash=0}}
                return s
            end""")
        expected=(1,0x80000001,0x80000000,0x007fffff,0x00800000,0x7f7fffff,0x3f800000)
        for capture_pose in (spatial_capture,details_capture):
            result=capture_pose(self.query_with_flush,self.profile)
            actor=result['snapshot']['actors'][0]
            raw=struct.pack('<7f',*actor['translation'],*actor['rotation_xyzw'])
            self.assertEqual(struct.unpack('<7I',raw),expected)
            self.assertTrue(result['transfer']['cleanup_confirmed'])

    def test_placement_query_compiles_for_negative_coordinates(self):
        from isolated_actor_placement import edit_code

        source = edit_code(dict(player_address='0x20000',map_id='mp2000'),-1018.25,-1018.24,
                           (-1018.25,24.5,-1005.75),2.2)
        self.assertEqual(self.query(f"return type(assert(load([==[{source}]==],'@placement-test','t')))"),'function')

    def test_combined_copy_matches_one_independent_walk_on_six_profiles(self):
        import struct
        from application_state import ObservationTransition
        from export_scene_actor_details import capture as export_details
        from scene_actor_details import PROFILES as details_profiles, capture_from, compare
        from scene_actor_metadata_tests import Memory
        from scene_actor_spatial import PROFILES as spatial_profiles

        for game,profile in details_profiles.items():
            memory=Memory(game)
            spatial=spatial_profiles[game]
            for index,address in enumerate(memory.actors,1):
                memory.write(address+spatial['translation'],struct.pack('<3f',-0.,index+.5,0.))
                memory.write(address+spatial['rotation'],struct.pack('<4f',2.,0.,0.,-1.))
            self.query(f"fdk.call=function() return '{profile['sha256']}' end; details_calls=0")
            hashed=memory.layout['strings'][0]['has_hash']
            self.query('''fdk.scene_actor_details_snapshot=function(class_name,slot,name,derived)
                details_calls=details_calls+1
                if type(slot)=='boolean' then derived,slot=slot,nil end
                local rows={}
                for i=1,3 do
                    local class=i==2 and '.?AVBasicActor@fdk@@' or '.?AVActor@fdk@@'
                    local strings={{hex='81ff',hash=@HASH@}}
                    if @DUAL@ then strings[2]={hex='7365636f6e64'} end
                    local expected=slot==1 and string.char(129,255) or 'second'
                    local matches=class_name==nil or class_name==class or (derived and class_name=='.?AVActor@fdk@@')
                    if matches and (slot==nil or name==expected) then
                        rows[#rows+1]={class_name=class,update_flags=2147483647+i,strings=strings,
                                       translation={-0.0,i+.5,0},rotation_xyzw={2,0,0,-1}}
                    end
                end
                return {actor_count=#rows,scene_count=2,string_hashes=@HASHES@,actors=rows,atomic=false}
            end'''.replace('@HASH@','4294967295' if hashed else 'nil').replace('@DUAL@','false' if hashed else 'true')
                .replace('@HASHES@','{true}' if hashed else '{false,false}'))
            before=capture_from(memory,memory.profile)
            self.assertEqual(memory.calls[memory.root],2)
            exported=export_details(self.query,profile)
            api=exported['snapshot']
            self.assertEqual(compare(before,api,capture_from(memory,memory.profile),memory.profile),before)
            self.assertEqual(self.query('return details_calls'),'1')
            self.assertEqual(self.caches(),0)
            self.assertEqual(api['actors'][0]['class_name'],api['actors'][2]['class_name'])
            self.assertEqual(api['actors'][2]['translation'][1],3.5)
            selected = api['actors'][0]['class_name']
            filtered = export_details(self.query,profile,class_name=selected)
            self.assertEqual(filtered['class_name'],selected)
            independent = capture_from(memory,memory.profile,class_name=selected)
            self.assertEqual(compare(independent,filtered['snapshot'],independent,memory.profile)['actor_count'],2)
            empty = export_details(self.query,profile,class_name='missing "\\ class')
            self.assertEqual(empty['snapshot']['actor_count'],0)
            named = export_details(self.query,profile,class_name=selected,slot=1,stored_name='81ff')
            self.assertEqual((named['class_name'],named['slot'],named['stored_name']),(selected,1,'81ff'))
            named_memory = capture_from(memory,memory.profile,class_name=selected,slot=1,stored_name='81ff')
            self.assertEqual(compare(named_memory,named['snapshot'],independent,memory.profile)['actor_count'],2)
            self.assertEqual(capture_from(memory,memory.profile,slot=1,stored_name='')['actor_count'],0)
            inherited = export_details(self.query,profile,class_name=selected,include_derived=True)
            self.assertIs(inherited['include_derived'],True)
            self.assertNotIn('include_derived',filtered)
            self.assertEqual(compare(before,inherited['snapshot'],before,memory.profile)['actor_count'],3)
            inherited_name = export_details(self.query,profile,class_name=selected,slot=1,stored_name='81ff',include_derived=True)
            self.assertEqual(compare(before,inherited_name['snapshot'],before,memory.profile)['actor_count'],3)
            calls = self.query('return details_calls')
            with self.assertRaisesRegex(ValueError,'requires a class name'):
                export_details(self.query,profile,include_derived=True)
            self.assertEqual(self.query('return details_calls'),calls)
            self.assertEqual(export_details(self.query,profile,slot=1,stored_name='')['snapshot']['actor_count'],0)
            for slot,name in [(None,'81ff'),(1,None),(1,'00'),(1,'A0'),(True,'81ff'),(3,'81ff'),(1,'af'*32)]:
                with self.assertRaises(ValueError):
                    export_details(self.query,profile,slot=slot,stored_name=name)
                with self.assertRaises(ValueError):
                    capture_from(memory,memory.profile,slot=slot,stored_name=name)
            if hashed:
                with self.assertRaisesRegex(ValueError,'slot is unavailable'):
                    export_details(self.query,profile,slot=2,stored_name='')
            else:
                self.assertEqual(export_details(self.query,profile,slot=2,stored_name='7365636f6e64')['snapshot']['actor_count'],3)
                self.assertEqual(capture_from(memory,memory.profile,slot=2,stored_name='7365636f6e64')['actor_count'],3)
            slot = memory.layout['strings'][0]
            excluded_name = memory.actors[0]+slot['offset']
            excluded_pose = memory.actors[0]+spatial['translation']
            name_count = memory.calls[excluded_name]
            pose_count = memory.calls[excluded_pose]
            digest = 0xffffffff if slot['has_hash'] else None
            memory.string(excluded_name,b'other',digest)
            only = capture_from(memory,memory.profile,class_name=selected,slot=1,stored_name='81ff')
            self.assertEqual(only['actors'],[before['actors'][2]])
            self.assertEqual(memory.calls[excluded_name],name_count+2)
            self.assertEqual(memory.calls[excluded_pose],pose_count)
            changed_at = memory.calls[excluded_name]+2

            def rename_on_reread(address,size,count):
                if address==excluded_name and count==changed_at:
                    memory.string(address,b'\x81\xff',digest)

            memory.mutate = rename_on_reread
            with self.assertRaises(ObservationTransition):
                capture_from(memory,memory.profile,class_name=selected,slot=1,stored_name='81ff')
            memory.mutate = None
            self.assertEqual(self.caches(),0)
            api['actors'][2]['translation'][0]=0.
            with self.assertRaisesRegex(AssertionError,'differs from the independent copy'):
                compare(before,api,before,memory.profile)
            with self.assertRaises(ObservationTransition):
                compare(before,before,api,memory.profile)
            memory.calls.clear()
            target=memory.actors[2]+spatial['rotation']

            def mutate(address,size,count):
                if address==target and count==2:
                    memory.write(address,struct.pack('<f',17.))

            memory.mutate=mutate
            with self.assertRaises(ObservationTransition):
                capture_from(memory,memory.profile)

    def test_combined_large_transfer_cleans_up_one_copy_and_lost_reply(self):
        from export_scene_actor_details import capture as export_details
        from scene_actor_details import PROFILES as details_profiles

        profile=details_profiles['kyoto']
        self.query(f"fdk.call=function() return '{profile['sha256']}' end; details_calls=0")
        self.query('''fdk.scene_actor_details_snapshot=function()
            details_calls=details_calls+1
            local rows={}
            for i=1,4096 do
                rows[i]={class_name='.?AVActor@fdk@@',update_flags=4294967295,
                         strings={{hex=string.rep('af',31)},{hex=string.rep('ba',31)}},
                         translation={-0.0,i,0},rotation_xyzw={2,0,0,-1}}
            end
            return {actor_count=4096,scene_count=1,string_hashes={false,false},actors=rows,atomic=false}
        end''')
        result=export_details(self.query,profile)
        self.assertEqual(result['snapshot']['actors'][-1]['translation'][1],4096.)
        self.assertEqual(result['snapshot']['actors'][-1]['strings'][1],dict(hex='ba'*31,hash=None))
        transfer=result['transfer']
        self.assertGreater(transfer['bytes'],16384)
        self.assertLessEqual(transfer['bytes'],MAX_BYTES)
        self.assertEqual(transfer['pages'],(transfer['bytes']+PAGE_BYTES-1)//PAGE_BYTES)
        self.assertEqual(self.caches(),0)

        def lost_reply(source):
            result=self.query(source)
            if 'local snapshot=fdk.scene_actor_details_snapshot()' in source:
                raise TimeoutError('synthetic lost combined begin reply')
            return result

        with self.assertRaises(CaptureError) as caught:
            export_details(lost_reply,profile)
        self.assertEqual(caught.exception.receipt['cleanup_state'],'deleted')
        self.assertEqual(self.query('return details_calls'),'2')
        self.assertEqual(self.caches(),0)

    def test_spatial_export_preserves_signed_zero_nonunit_values_and_large_copy(self):
        import struct
        from export_scene_actor_spatial import capture as spatial_capture,wire_bytes,decode
        from scene_actor_spatial import PROFILES as spatial_profiles
        for game in spatial_profiles:
            profile=spatial_profiles[game]
            self.query("fdk.call=function() return '"+profile['sha256']+"' end; spatial_calls=0")
            self.query('''fdk.scene_actor_spatial_snapshot=function()
                spatial_calls=spatial_calls+1;local rows={}
                for i=1,4096 do rows[i]={class_name='.?AVBasicActor@fdk@@',translation={-0.0,1.5,-2.25},rotation_xyzw={2,-3,4,-0.5}} end
                return {actor_count=4096,scene_count=1,actors=rows,atomic=false}
            end''')
            exported=spatial_capture(self.query,profile);snapshot=exported['snapshot']
            self.assertEqual(snapshot['actor_count'],4096);self.assertEqual(self.query('return spatial_calls'),'1')
            self.assertEqual(struct.pack('<f',snapshot['actors'][0]['translation'][0]),b'\0\0\0\x80')
            self.assertEqual(snapshot['actors'][0]['rotation_xyzw'],[2.,-3.,4.,-.5])
            self.assertEqual(exported['transfer']['bytes'],wire_bytes(snapshot));self.assertGreater(exported['transfer']['pages'],1)
            self.assertEqual(self.caches(),0)
        profile=spatial_profiles['ysx']
        for raw in ['00'*27,'00'*29,'FF'*28,struct.pack('<7f',float('nan'),0,0,0,0,0,1).hex()]:
            wire=json.dumps(dict(actor_count=1,scene_count=1,atomic=False,actors=[['.?AVBasicActor@fdk@@',raw]]))
            with self.assertRaises(ValueError):decode(wire,profile)

    def test_metadata_export_preserves_optional_hashes_and_large_dual_strings(self):
        from export_scene_actor_metadata import capture as metadata_capture,wire_bytes
        from scene_actor_metadata import PROFILES as metadata_profiles
        for game in ('ysx','daybreak2'):
            profile=metadata_profiles[game];hashed=game=='ysx'
            self.query("fdk.call=function() return '"+profile['sha256']+"' end; metadata_calls=0")
            self.query('''fdk.scene_actor_metadata_snapshot=function()
                metadata_calls=metadata_calls+1;local rows={}
                for i=1,4096 do
                    local strings={{hex='81ff',hash=HASH}}
                    if DUAL then strings[2]={hex='7365636f6e64'} end
                    rows[i]={class_name='.?AVBasicActor@fdk@@',update_flags=4294967295,strings=strings}
                end
                return {actor_count=4096,scene_count=1,string_hashes=HASHES,actors=rows,atomic=false}
            end'''.replace('HASHES','{true}' if hashed else '{false,false}').replace('HASH','4294967295' if hashed else 'nil').replace('DUAL','false' if hashed else 'true'))
            value=metadata_capture(self.query,profile);snapshot=value['snapshot']
            self.assertEqual(snapshot['actor_count'],4096);self.assertEqual(self.query('return metadata_calls'),'1')
            self.assertEqual(snapshot['actors'][0]['strings'][0],dict(hex='81ff',hash=4294967295 if hashed else None))
            if not hashed:self.assertEqual(snapshot['actors'][0]['strings'][1],dict(hex='7365636f6e64',hash=None))
            self.assertEqual(value['transfer']['bytes'],wire_bytes(snapshot));self.assertGreater(value['transfer']['pages'],1)
            self.assertEqual(self.caches(),0)
    @classmethod
    def setUpClass(cls):
        cls.api=C.CDLL(str(LIBRARY))
        for name,args in dict(fdkss_create=[C.c_char_p,C.c_void_p,C.c_void_p,C.POINTER(C.c_void_p)],
            fdkss_start=[C.c_void_p],fdkss_execute=[C.c_void_p,C.c_char_p,C.c_char_p,C.c_void_p,C.c_size_t],
            fdkss_reload=[C.c_void_p,C.c_char_p],fdkss_destroy=[C.c_void_p]).items():
            f=getattr(cls.api,name);f.argtypes=args;f.restype=C.c_int
        cls.api.fdkss_last_error.argtypes=[C.c_void_p];cls.api.fdkss_last_error.restype=C.c_char_p

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='fdk-owned-transport-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.handle=C.c_void_p();self.addCleanup(self.destroy)
        self.profile=dict(PROFILES['ysx']);self.sent=[]
        mod=self.root/'Export';(mod/'Scripts').mkdir(parents=True);(mod/'enabled.txt').write_text('1',encoding='utf8')
        self.script='''calls=0;count=4096;scenes=1;absent=false;wrong_build=false;bad_count=false
            unrelated={preserved=true}
            fdk.call=function(name) assert(name=='game.build_sha256');return wrong_build and string.rep('0',64) or '@SHA@' end
            fdk.scene_actors_snapshot=function()
                calls=calls+1;if absent then return nil end;local rows={}
                for i=1,count do rows[i]={class_name='.?AVBasicActor@fdk@@',name_hex=string.rep('ff',31),name_hash=4294967295,update_flags=7} end
                return {actor_count=bad_count and count+1 or count,scene_count=scenes,actors=rows,atomic=false}
            end
        '''.replace('@SHA@',self.profile['sha256'])
        (mod/'Scripts/main.lua').write_text(self.script,encoding='utf8')
        self.assertEqual(self.api.fdkss_create(str(self.root).encode('utf8'),None,None,C.byref(self.handle)),0)
        self.assertEqual(self.api.fdkss_start(self.handle),0)

    def destroy(self):
        if self.handle:
            self.assertEqual(self.api.fdkss_destroy(self.handle),0);self.handle=C.c_void_p()

    def query(self,source):
        self.sent.append(source);out=C.create_string_buffer(16384)
        result=self.api.fdkss_execute(self.handle,b'Export',source.encode('ascii'),out,len(out))
        if result:raise RuntimeError(self.api.fdkss_last_error(self.handle).decode('utf8'))
        return out.value.decode('ascii')

    def caches(self):
        return int(self.query("local n=0;for k in pairs(_G) do if k:find('__fdkss_owned_',1,true)==1 then n=n+1 end end;return n"))

    def test_maximum_copy_is_captured_once_paged_and_deleted(self):
        value=capture(self.query,self.profile);snapshot=value['snapshot'];transfer=value['transfer']
        self.assertEqual(snapshot['actor_count'],4096);self.assertEqual(len(snapshot['actors']),4096)
        self.assertEqual(snapshot['actors'][-1],dict(class_name='.?AVBasicActor@fdk@@',name_hex='ff'*31,name_hash=4294967295,update_flags=7))
        self.assertGreater(transfer['bytes'],16384);self.assertLessEqual(transfer['bytes'],MAX_BYTES)
        self.assertEqual(transfer['pages'],(transfer['bytes']+PAGE_BYTES-1)//PAGE_BYTES)
        self.assertTrue(transfer['cleanup_confirmed']);self.assertEqual(transfer['cleanup_state'],'deleted')
        self.assertEqual(self.query('return calls'),'1');self.assertEqual(self.caches(),0)
        self.assertEqual(self.query('return unrelated.preserved'),'true')
        with self.assertRaises(RuntimeError):self.query("return string.rep('x',16384)")

    def test_absent_and_available_empty_remain_distinct(self):
        self.query('absent=true');self.assertIsNone(capture(self.query,self.profile)['snapshot'])
        self.query('absent=false;count=0');value=capture(self.query,self.profile)['snapshot']
        self.assertEqual(value,dict(actor_count=0,scene_count=1,actors=[],atomic=False));self.assertEqual(self.caches(),0)

    def test_unknown_field_builds_and_deadlines_refuse_without_queries(self):
        for p in [dict(self.profile,sha256='0'*64),dict(self.profile,id='kyoto')]:
            before=len(self.sent)
            with self.assertRaises(ValueError):capture(self.query,p)
            self.assertEqual(len(self.sent),before)
        for timeout in [True,0,-1,61,float('nan'),float('inf')]:
            before=len(self.sent)
            with self.assertRaises(ValueError):capture(self.query,self.profile,timeout=timeout)
            self.assertEqual(len(self.sent),before)

    def test_wrong_live_build_refuses_before_copy_and_still_reconciles(self):
        self.query('wrong_build=true')
        with self.assertRaises(CaptureError) as caught:capture(self.query,self.profile)
        self.assertTrue(caught.exception.receipt['cleanup_confirmed']);self.assertEqual(self.query('return calls'),'0')
        self.assertEqual(self.caches(),0)

    def test_lost_begin_reply_is_not_replayed_and_its_copy_is_deleted(self):
        lost=[False]
        def query(source):
            result=self.query(source)
            if 'local s=fdk.scene_actors_snapshot()' in source and not lost[0]:
                lost[0]=True;raise TimeoutError('synthetic lost begin reply')
            return result
        with self.assertRaises(CaptureError) as caught:capture(query,self.profile)
        self.assertTrue(caught.exception.receipt['cleanup_confirmed']);self.assertEqual(caught.exception.receipt['cleanup_state'],'deleted')
        self.assertEqual(self.query('return calls'),'1');self.assertEqual(self.caches(),0)

    def test_bad_page_does_not_become_a_truncated_success(self):
        def query(source):
            result=self.query(source)
            return result[:-1] if 'return string.sub' in source else result
        with self.assertRaises(CaptureError) as caught:capture(query,self.profile)
        self.assertIn('length/encoding',caught.exception.receipt['error']);self.assertTrue(caught.exception.receipt['cleanup_confirmed'])
        self.assertEqual(self.query('return calls'),'1');self.assertEqual(self.caches(),0)

    def test_assembled_record_schema_is_independently_validated(self):
        self.query('count=1;bad_count=true')
        with self.assertRaises(CaptureError) as caught:capture(self.query,self.profile)
        self.assertIn('bounds',caught.exception.receipt['error']);self.assertTrue(caught.exception.receipt['cleanup_confirmed'])
        self.assertEqual(self.caches(),0)

    def test_reload_discards_the_old_copy_and_transfer_refuses(self):
        reloaded=[False]
        def query(source):
            if 'return string.sub' in source and not reloaded[0]:
                reloaded[0]=True;self.assertEqual(self.api.fdkss_reload(self.handle,b'Export'),0)
            return self.query(source)
        with self.assertRaises(CaptureError) as caught:capture(query,self.profile)
        self.assertIn('missing or mod reloaded',caught.exception.receipt['error'])
        self.assertTrue(caught.exception.receipt['cleanup_confirmed']);self.assertEqual(self.caches(),0)

    def test_cleanup_failure_has_a_reconcilable_receipt_without_recapture(self):
        def query(source):
            if "return 'deleted'" in source:raise TimeoutError('synthetic cleanup timeout')
            return self.query(source)
        with self.assertRaises(CaptureError) as caught:capture(query,self.profile)
        receipt=caught.exception.receipt;self.assertFalse(receipt['cleanup_confirmed']);self.assertEqual(self.caches(),1)
        self.assertEqual(reconcile(self.query,receipt['key'],receipt['token']),'deleted')
        self.assertEqual(reconcile(self.query,receipt['key'],receipt['token']),'absent')
        self.assertEqual(self.query('return calls'),'1');self.assertEqual(self.caches(),0)

    def test_lost_cleanup_reply_reconciles_absence_without_recapture(self):
        def query(source):
            result=self.query(source)
            if "return 'deleted'" in source:raise TimeoutError('synthetic lost cleanup reply')
            return result
        with self.assertRaises(CaptureError) as caught:capture(query,self.profile)
        receipt=caught.exception.receipt;self.assertFalse(receipt['cleanup_confirmed']);self.assertEqual(self.caches(),0)
        self.assertEqual(reconcile(self.query,receipt['key'],receipt['token']),'absent')
        self.assertEqual(self.query('return calls'),'1')

    def test_bad_metadata_refuses_before_pages_and_cleans_its_copy(self):
        self.query('count=1')
        for change in [dict(bytes=True),dict(bytes=MAX_BYTES+1),dict(key='foreign'),dict(build_sha256='0'*64),dict(collision=1)]:
            pages=[]
            def query(source):
                result=self.query(source)
                if 'return string.sub' in source:pages.append(source)
                if 'local s=fdk.scene_actors_snapshot()' in source:
                    metadata=json.loads(result)
                    if 'collision' in change:metadata=dict(key=metadata['key'],**change)
                    else:metadata.update(change)
                    return json.dumps(metadata)
                return result
            with self.subTest(change=change),self.assertRaises(CaptureError) as caught:capture(query,self.profile)
            self.assertTrue(caught.exception.receipt['cleanup_confirmed']);self.assertEqual(pages,[]);self.assertEqual(self.caches(),0)

    def test_collision_and_foreign_cache_are_preserved(self):
        class Id:hex='a'*32
        key='__fdkss_owned_'+Id.hex
        self.query(f'_G.{key}={{token="{Id.hex}",original=true}}')
        with patch('export_scene_actors.uuid.uuid4',return_value=Id()):
            with self.assertRaises(CaptureError) as caught:capture(self.query,self.profile)
        self.assertEqual(caught.exception.receipt['cleanup_state'],'collision-preserved')
        self.assertEqual(self.query(f'return _G.{key}.original'),'true');self.assertEqual(self.query('return calls'),'0')
        self.assertEqual(reconcile(self.query,key,'b'*32),'foreign-preserved')
        self.assertEqual(self.query(f'return _G.{key}.original'),'true')

    def test_deadline_and_interrupt_attempt_cleanup_without_another_copy(self):
        clock=[0]
        def query(source):
            result=self.query(source)
            if 'local s=fdk.scene_actors_snapshot()' in source:clock[0]=100
            return result
        with patch('export_scene_actors.time.monotonic',side_effect=lambda:clock[0]):
            with self.assertRaises(CaptureError) as caught:capture(query,self.profile,timeout=1)
        self.assertTrue(caught.exception.receipt['cleanup_confirmed']);self.assertEqual(self.caches(),0)
        def interrupted(source):
            if 'return string.sub' in source:raise KeyboardInterrupt()
            return self.query(source)
        with self.assertRaises(KeyboardInterrupt) as caught:capture(interrupted,self.profile)
        self.assertTrue(caught.exception.export_receipt['cleanup_confirmed']);self.assertEqual(self.caches(),0)


if __name__=='__main__':unittest.main(argv=[sys.argv[0],*remaining])
