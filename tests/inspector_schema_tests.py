"""Command object inspection must retain read-only fields and existing actor schemas."""
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from inspector import Client, ROOTS, runtime_schema, schema


class InspectorSchemaTests(unittest.TestCase):
    def test_runtime_declarations_drive_sky_clients(self):
        for game, digest in (
            ('sky1', '4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf'),
            ('sky2', 'd8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf'),
        ):
            with self.subTest(game=game):
                expected = schema(game)
                payload = self.runtime_payload(expected)
                payload['scene'].append({'name': 'new_field', 'type': 'integer', 'writable': True})
                with patch.object(Client, 'query', side_effect=[digest, json.dumps(payload)]) as query:
                    client = Client(123, 'Fixture')
                self.assertIn('fdk.property_schema(root)', query.call_args.args[0])
                expected['scene'].append(('new_field', True))
                self.assertEqual(client.fields, expected)
                self.assertIsNot(client.fields['script_group:0'], client.fields['script_group:27'])
                with patch.object(Client, 'query', side_effect=[digest, 'nil']):
                    self.assertEqual(Client(123, 'Fixture').fields, schema(game))

    def test_invalid_runtime_payload_refuses(self):
        for invalid in ('missing root', 'duplicate name', 'integer flag', 'writable identity', 'group layout'):
            with self.subTest(invalid=invalid):
                payload = self.runtime_payload(schema('sky1'))
                if invalid == 'missing root':
                    del payload['scene']
                elif invalid == 'duplicate name':
                    payload['scene'].append(payload['scene'][0])
                elif invalid == 'integer flag':
                    payload['scene'][0]['writable'] = 0
                elif invalid == 'writable identity':
                    payload['scene'][0]['writable'] = True
                else:
                    payload['script_group:0'].pop()
                with self.assertRaises(ValueError):
                    runtime_schema(lambda source: json.dumps(payload))

    @staticmethod
    def runtime_payload(fields):
        return {
            root: [{'name': name, 'type': 'string' if name in ('class', 'address') else 'integer',
                    'writable': writable} for name, writable in fields[root]]
            for root in (*ROOTS, 'actor', 'script_group:0')
        }

    def test_read_only_module_snapshot_retry_is_specific_and_bounded(self):
        from windows_process import Process
        process=Process.__new__(Process)
        error=OSError('loader changed');error.winerror=24
        with patch.object(process,'_modules_once',side_effect=[error,[{'name':'fixture'}]]) as read:
            self.assertEqual(process._modules(),[{'name':'fixture'}]);self.assertEqual(read.call_count,2)
        error=OSError('access denied');error.winerror=5
        with patch.object(process,'_modules_once',side_effect=error) as read,self.assertRaises(OSError):process._modules()
        self.assertEqual(read.call_count,1)
        error.winerror=24
        with patch.object(process,'_modules_once',side_effect=error) as read,self.assertRaises(OSError):process._modules()
        self.assertLessEqual(read.call_count,8)
    def test_non_sky_object_and_write_paths_refuse_without_queries(self):
        client=Client.__new__(Client);client.game='horizon';client.fields={}
        client.query=lambda source:self.fail('Unavailable API was queried: '+source)
        client.enable_background()
        for operation in (client.battle,client.objects,lambda:client.properties('player'),
                          lambda:client.set_property('player','hp',1),lambda:client.set_time_scale(1)):
            with self.assertRaises(RuntimeError):operation()

    def test_non_sky_status_requires_unchanged_identity(self):
        from run_game_tests import select_profile
        from runtime_status import STATUS_LUA,CURRENT_SCENE_LUA,CHARACTER_LUA
        client=Client.__new__(Client);client.game='horizon';client.pid=123
        client.profile=select_profile('horizon','core-lifecycle');client.identity={'creation':1}
        value=dict(build_sha256=client.profile['sha256'],capabilities=dict(update_source='fdk.framework.frame',
            engine_properties=False,actor_api=False,vm_api=False,application_state=True,application_viewport=False,current_scene=True),
            updates=dict(source='fdk.framework.frame',count=2,thread=123,delta_seconds=.016),mods=['RuntimeDiagnostics'])
        calls=[]
        def query(source):
            calls.append(source);return json.dumps(value if source==STATUS_LUA else
                dict(kind='name',value='d6010',atomic=False) if source==CURRENT_SCENE_LUA else
                ['ff',None,1,'0'*112] if source==CHARACTER_LUA else dict(state_id=2))
        client.query=query
        with patch('runtime_status.process_identity',return_value={'creation':1}):
            self.assertEqual(client.runtime_status()['application_state']['snapshot'],dict(state_id=2))
            self.assertEqual(client.runtime_status()['current_scene']['snapshot'],dict(kind='name',value='d6010',atomic=False))
            self.assertNotIn(CHARACTER_LUA,calls)
            copied=client.runtime_status(with_controlled_character=True)['controlled_character']['snapshot']
            self.assertEqual((copied['stored_name_hex'],copied['stored_name_hash'],copied['translation']),('ff',None,[0.,0.,0.]))
        calls.clear()
        with patch('runtime_status.process_identity',return_value={'creation':2}),self.assertRaises(RuntimeError):client.runtime_status()
        self.assertEqual(calls,[])
        with patch('runtime_status.process_identity',side_effect=[{'creation':1},{'creation':2}]),self.assertRaises(RuntimeError):client.runtime_status()

    def test_resource_edit_integer_transport_and_read_only_maxima(self):
        client=Client.__new__(Client);client.query=lambda source:source
        self.assertIn(', 2147483647)',client.set_property('player','hp',2147483647))
        self.assertIn(', -1)',client.set_property('player','cp',-1))
        for value in (1.5,2147483648,-2147483649):
            with self.assertRaises(ValueError):client.set_property('player','ep',value)
        for game in ('sky1','sky2'):
            fields=dict(schema(game)['player'])
            self.assertTrue(all(fields[name] for name in ('hp','ep','cp')))
            self.assertTrue(all(not fields[name] for name in ('max_hp','max_ep','max_cp')))

    def test_yaw_and_state_edit_validation_and_transport(self):
        client=Client.__new__(Client);client.query=lambda source:source
        self.assertIn('yaw_radians',client.set_property('player','yaw_radians',.5))
        self.assertIn('native_state_byte',client.set_property('player','native_state_byte',255))
        self.assertIn(', 255)',client.set_property('player','native_state_byte',255))
        for name,value in [('yaw_radians',7),('native_state_byte',-.5),('native_state_byte',256),('native_state_byte',.5)]:
            with self.subTest(name=name,value=value),self.assertRaises(ValueError):client.set_property('player',name,value)

    def client(self, game):
        client=Client.__new__(Client)
        client.fields=schema(game)
        client.roots=tuple(root for root in client.fields if root!='actor')
        client.errors={}
        def query(source):
            if "engine.list" in source:
                return json.dumps({'next':-1,'objects':[{'id':'@fixture','class':'.?AVActor@chara@sora@@','address':'0x123'}]})
            root=re.search(r'fdk.object\("([^"]+)"\)',source).group(1)
            if 'local rows, errors' not in source:
                return json.dumps({'class':'.?AVCommandSys@script@sora@@' if root.startswith('script_group:') else 'Root','address':'0x123'})
            return json.dumps({'values':{'class':'.?AVCommandSys@script@sora@@','address':'0x123','group':0,
                                        'slot_count':40 if game=='sky1' else 43,'implemented_count':40 if game=='sky1' else 43},
                               'errors':client.errors})
        client.query=query
        return client

    def test_roots_and_readonly_group_properties(self):
        for game in ('sky1','sky2'):
            with self.subTest(game=game):
                client=self.client(game)
                self.assertEqual(len(client.roots),36)
                rows=client.objects()
                self.assertEqual(len(rows),37)
                self.assertEqual([row['id'] for row in rows[8:36]],[f'script_group:{group}' for group in range(28)])
                properties=client.properties('script_group:0','.?AVCommandSys@script@sora@@')
                self.assertEqual([p[0] for p in properties],['class','address','group','slot_count','implemented_count'])
                self.assertFalse(any(p[2] for p in properties))
                self.assertIn(('position_x',True),client.fields['player'])
                client.errors={'implemented_count':'group unavailable'}
                partial=client.properties('script_group:0')
                self.assertEqual(partial[4],('implemented_count','Unavailable: group unavailable',False))
                self.assertIsInstance(partial[3][1],int)


if __name__=='__main__':
    unittest.main()
