"""Synthetic evidence format/consistency checks, with no original game bytes."""
import copy,hashlib,json
from pathlib import Path
import subprocess,sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from summarize_engine_evidence import summarize


class SummaryTests(unittest.TestCase):
    def setUp(self):
        code=bytes.fromhex('90e8fa000000c3')
        self.function=dict(code_hex=code.hex(),walk=dict(function_rva='0x100',end_rva='0x107',
             body_sha256=hashlib.sha256(code).hexdigest(),complete_static_walk=False,unresolved=[dict(reason='synthetic unresolved path')]),
             instructions=[dict(rva=hex(at),size=len(bytes.fromhex(raw)),kind=kind,target_rva=target,code_hex=raw)
                for at,raw,kind,target in ((0x100,'90','ordinary',None),(0x101,'e8fa000000','direct_call','0x200'),(0x106,'c3','return',None))])
        self.value=dict(format='fdkss.engine_direct_calls',version=1,functions=[self.function],callers=[],rejected=[],runtime_profile_accepted=False)

    def test_calls_nearby_bytes_and_incomplete_walk_remain_explicit(self):
        result=summarize(self.value,calls=True);row=result['rows'][0]
        self.assertEqual([i['rva'] for i in row['instructions']],['0x101'])
        self.assertFalse(row['complete_static_walk']);self.assertEqual(row['unresolved_count'],1)
        self.assertNotIn('runtime_profile_accepted',result)
        row=summarize(self.value,around=0x100,radius=0,decode=lambda raw,at:'synthetic nop')['rows'][0]
        self.assertEqual(row['instructions'][0]['assembly'],'synthetic nop')
        self.assertEqual(row['bytes'],7)

    def test_four_tool_shapes_and_walk_only_caller_are_distinguished(self):
        for format,functions in (('fdkss.engine_direct_calls',[self.function]),
               ('fdkss.engine_references',[dict(evidence=self.function)]),
               ('fdkss.engine_member_effects',[dict(function=self.function)])):
            with self.subTest(format=format):self.assertEqual(summarize(dict(format=format,version=1,functions=functions))['rows'][0]['bytes'],7)
        value=dict(format='fdkss.frozen_engine_evidence',version=1,fixtures=[dict(entry=0x100,function=self.function)])
        self.assertEqual(summarize(value)['rows'][0]['role'],'fixture')
        self.value['callers']=[dict(walk=self.function['walk'],sites=[dict(rva='0x101')])]
        row=summarize(self.value)['rows'][1]
        self.assertEqual(row['status'],'walk-only');self.assertFalse(row['body_bytes_available'])
        self.assertNotIn('sha256',row)
        self.assertEqual(summarize(dict(format='fdkss.engine_references',version=1,functions=[]))['rows'],[])

    def test_import_call_sites_match_the_recorded_selected_slots(self):
        imports = [dict(iat_rva='0x200', dll='EXAMPLE.dll', name='Signal', ordinal=None),
                   dict(iat_rva='0x208', dll='EXAMPLE.dll', name=None, ordinal=3)]
        walk = dict(self.function['walk'], complete_static_walk=True, unresolved=[])
        candidate = dict(rva='0x100', iat_rva='0x200')
        site = dict(candidate, kind='import_call', code_hex='ff15fa000000')
        value = dict(format='fdkss.engine_import_calls', version=1, imports=imports,
                     callers=[dict(walk=walk, sites=[site], raw_candidates=[candidate])])
        report = summarize(value, entries=[0x100])
        self.assertEqual(report['source_imports'], imports)
        self.assertEqual(report['rows'][0]['selected_sites'], [site])
        self.assertEqual(report['rows'][0]['status'], 'walk-only')
        for mutate in (
            lambda r: r['callers'][0]['sites'][0].update(iat_rva='0x208'),
            lambda r: r['callers'][0]['sites'][0].update(code_hex='ff25fa000000'),
            lambda r: r['callers'][0]['sites'][0].update(code_hex='ff15fb000000'),
            lambda r: r['callers'][0]['raw_candidates'].clear(),
            lambda r: r['callers'][0]['walk'].update(complete_static_walk=False),
            lambda r: r['imports'][0].update(ordinal=5),
            lambda r: r['imports'][1].update(iat_rva='0x200'),
        ):
            altered = copy.deepcopy(value)
            mutate(altered)
            with self.assertRaises(ValueError):
                summarize(altered)

    def test_import_jump_summary_checks_anchor_counts_and_end_relative_bytes(self):
        imports = [dict(iat_rva='0x300', dll='EXAMPLE.dll', name='Signal', ordinal=None)]
        thunks = [dict(entry_rva='0x200', iat_rva='0x300', code_hex='48ff25f9000000', incoming_sites=1),
                  dict(entry_rva='0x210', iat_rva='0x300', code_hex='ff25ea000000', incoming_sites=0)]
        walk = dict(self.function['walk'], complete_static_walk=True, unresolved=[])
        candidate = dict(rva='0x101', target_rva='0x200')
        site = dict(candidate, kind='direct_call', code_hex='e8fa000000')
        value = dict(format='fdkss.engine_import_thunks', version=1, imports=imports, thunks=thunks,
                     callers=[dict(walk=walk, sites=[site], raw_candidates=[candidate])])
        result = summarize(value)
        self.assertEqual(result['source_import_thunks'], thunks)
        self.assertEqual(result['source_imports'], imports)
        self.assertEqual(result['rows'][0]['selected_sites'], [site])
        for mutate in (
            lambda r: r['thunks'][0].update(code_hex='48ff25fa000000'),
            lambda r: r['thunks'][1].update(incoming_sites=1),
            lambda r: r['callers'][0]['sites'][0].update(kind='tail_jump'),
            lambda r: r['callers'][0]['raw_candidates'].clear(),
            lambda r: r['callers'].append(copy.deepcopy(r['callers'][0])),
            lambda r: r['imports'].append(dict(iat_rva='0x308', dll='EXAMPLE.dll', name=None, ordinal=7)),
        ):
            altered = copy.deepcopy(value)
            mutate(altered)
            with self.assertRaises(ValueError):
                summarize(altered)

    def test_anchored_leaf_is_byte_checked_without_becoming_a_registered_family(self):
        from freeze_engine_evidence import decode_leaf_sequence
        code=bytes.fromhex('488d4170c3')
        fn=copy.deepcopy(self.function);fn['walk'].update(complete_static_walk=True,unresolved=[])
        leaf=dict(entry=0x200,end_rva=0x205,code_hex=code.hex(),body_sha256=hashlib.sha256(code).hexdigest(),
            instructions=decode_leaf_sequence(code,0x200),anchors=[
                dict(kind='direct-call',rva='0x101',code_hex='e8fa000000'),
                dict(kind='pointer-word',rva='0x50',code_hex=(0x140000200).to_bytes(8,'little').hex())])
        value=dict(format='fdkss.frozen_engine_evidence',version=1,preferred_image_base=0x140000000,
                   fixtures=[dict(entry=0x100,function=fn)],leaf_sequences=[leaf])
        result=summarize(value,entries=[0x200],around=0x200,radius=8)
        row=result['rows'][0];self.assertEqual(result['source_rows'],2)
        self.assertEqual((row['role'],row['bytes'],row['instruction_count']),('leaf-sequence',5,2))
        self.assertFalse(row['complete_static_walk']);self.assertFalse(row['registered_function_family'])
        self.assertEqual(len(row['anchors']),2)
        for mutate in [lambda v:v['leaf_sequences'][0]['anchors'][0].update(rva='0x102'),
                       lambda v:v['leaf_sequences'][0]['anchors'][1].update(code_hex='00'*8),
                       lambda v:v['leaf_sequences'][0]['instructions'][0].update(code_hex='90'*4),
                       lambda v:v['fixtures'][0]['function']['walk'].update(complete_static_walk=False)]:
            bad=copy.deepcopy(value);mutate(bad)
            with self.assertRaises(ValueError):summarize(bad,entries=[0x200])
        for raw in ['c3c3','eb00c3']:
            bad=copy.deepcopy(value);item=bad['leaf_sequences'][0];body=bytes.fromhex(raw)
            item.update(code_hex=raw,end_rva=0x200+len(body),body_sha256=hashlib.sha256(body).hexdigest())
            with self.assertRaises(ValueError):summarize(bad)

    def test_selected_member_accounting_survives_compact_row_filters(self):
        value=dict(format='fdkss.engine_member_effects',version=1,functions=[dict(function=self.function,sites=[])],
            selection=dict(mode='primary_entries',requested_entries=['0x100','0x200','0x300']),
            rejected=[dict(entry_rva='0x300',reason='unregistered entry')],
            unmatched_entries=[dict(entry_rva='0x200',body_sha256='1'*64)])
        s=summarize(value,entries=[0x100]);self.assertEqual(len(s['rows']),1)
        self.assertEqual(s['source_selection'],dict(mode='primary_entries',requested_entries=['0x100','0x200','0x300'],matching_entries=1,rejected_entries=1,unmatched_entries=1))
        self.assertEqual(s['unmatched_source_entries'],value['unmatched_entries'])
        for mutate in (lambda v:v['selection']['requested_entries'].append('0x100'),lambda v:v['unmatched_entries'].clear(),
                       lambda v:v['unmatched_entries'][0].update(body_sha256='bad'),lambda v:v['rejected'][0].update(entry_rva='0x200')):
            bad=copy.deepcopy(value);mutate(bad)
            with self.assertRaises(ValueError):summarize(bad)

    def test_selected_rtti_slot_provenance_stays_with_compact_body_accounting(self):
        value = dict(format='fdkss.engine_member_effects', version=1, functions=[dict(function=self.function, sites=[])],
                     selection=dict(mode='primary_entries', requested_entries=['0x100', '0x200']), rejected=[],
                     unmatched_entries=[dict(entry_rva='0x200', body_sha256='1'*64)],
                     rtti_selection=dict(class_name='.?AVSynthetic@@', type_descriptor_rva='0x60', primary_vtable_rva='0x80',
                         slots=[dict(slot=0, word_rva='0x80', entry_rva='0x100'),
                                dict(slot=1, word_rva='0x88', entry_rva='0x100'),
                                dict(slot=2, word_rva='0x90', entry_rva='0x200')]))
        result = summarize(value, entries=[0x100])
        self.assertEqual(result['source_rtti_selection'], value['rtti_selection'])
        self.assertEqual(result['source_selection']['unmatched_entries'], 1)
        for change in (dict(slot=0, word_rva='0x80'), dict(word_rva='0x8c'), dict(entry_rva='0x300')):
            altered = copy.deepcopy(value)
            altered['rtti_selection']['slots'][1].update(change)
            with self.assertRaises(ValueError):
                summarize(altered)

    def test_explicit_rtti_locator_is_verified_and_retained_with_rejected_entries(self):
        from struct import pack

        locator = pack('<6I', 1, 16, 4, 0x180, 0x1c0, 0x200).hex()
        selection = dict(class_name='.?AVSynthetic@@', type_descriptor_rva='0x180', vtable_rva='0x80',
                         locator_rva='0x200', locator_code_hex=locator, subobject_offset=16,
                         constructor_displacement=4, slots=[dict(slot=0, word_rva='0x80', entry_rva='0x100'),
                                                            dict(slot=1, word_rva='0x88', entry_rva='0x300')])
        value = dict(format='fdkss.engine_member_effects', version=1, unmatched_entries=[],
                     functions=[dict(function=self.function, sites=[])],
                     selection=dict(mode='primary_entries', requested_entries=['0x100', '0x300']),
                     rejected=[dict(entry_rva='0x300', reason='unregistered entry')], rtti_selection=selection)
        result = summarize(value, entries=[0x100])
        self.assertEqual(result['source_rtti_selection'], selection)
        self.assertEqual(result['source_selection']['rejected_entries'], 1)
        for change in (dict(locator_code_hex=locator[:-2]), dict(locator_rva='0x204'), dict(subobject_offset=0),
                       dict(constructor_displacement=True), dict(type_descriptor_rva='0x188'),
                       dict(vtable_rva='0x88'), dict(primary_vtable_rva='0x80')):
            with self.subTest(change=change):
                changed = dict(value, rtti_selection=selection | change)
                with self.assertRaises(ValueError):
                    summarize(changed)

    def test_fixed_adjustor_summary_replays_bytes_and_accounts_for_both_entries(self):
        from struct import pack

        locator = pack('<6I', 1, 16, 0, 0x180, 0x1c0, 0x200).hex()
        rtti = dict(class_name='.?AVSynthetic@@', type_descriptor_rva='0x180', vtable_rva='0x80',
                    locator_rva='0x200', locator_code_hex=locator, subobject_offset=16, constructor_displacement=0,
                    slots=[dict(slot=0, word_rva='0x80', entry_rva='0x300')])
        raw = b'\x48\x83\xe9\x10\xe9' + pack('<i', 0x100 - 0x309)
        route = dict(entry_rva='0x300', target_rva='0x100', receiver_delta=-16,
                     code_hex=raw.hex(), body_sha256=hashlib.sha256(raw).hexdigest())
        value = dict(format='fdkss.engine_member_effects', version=1, unmatched_entries=[],
                     functions=[dict(function=self.function, sites=[])],
                     selection=dict(mode='primary_entries', requested_entries=['0x100', '0x300']),
                     rejected=[dict(entry_rva='0x300', reason='unregistered entry')],
                     rtti_selection=rtti, rtti_adjustors=[route])
        result = summarize(value, entries=[0x100])
        self.assertEqual(result['source_rtti_selection'], rtti)
        self.assertEqual(result['source_rtti_adjustors'], [route])
        self.assertEqual(result['source_selection']['rejected_entries'], 1)
        for change in (dict(entry_rva='0x301'), dict(target_rva='0x102'), dict(receiver_delta=-4), dict(body_sha256='0'*64)):
            with self.assertRaisesRegex(ValueError, 'does not match its bytes, slot or offset'):
                summarize(value | {'rtti_adjustors': [route | change]})
        with self.assertRaisesRegex(ValueError, 'adjustor targets differ'):
            summarize(value | {'rtti_adjustors': []})

    def test_compact_report_checks_optional_large_member_ceiling(self):
        value = dict(format='fdkss.engine_member_effects', version=1, functions=[], rejected=[],
                     members=['0x2bf3a8'], watches=[dict(member='0x2bf3a8', bytes=8)], max_member_offset='0x300000')
        self.assertEqual(summarize(value)['source_max_member_offset'], '0x300000')
        for changed in (dict(max_member_offset='0x100000'), dict(max_member_offset='0x1000001'),
                        dict(members=['0x300001']), dict(watches=[dict(member='0x300000', bytes=2)])):
            with self.assertRaises(ValueError):
                summarize(value | changed)

    def test_rejections_and_wrong_hash_bytes_bounds_order_refuse(self):
        self.value['functions'].append(dict(entry_rva='0x900',rejected=True,reason='unregistered leaf'))
        self.assertEqual(summarize(self.value)['rows'][1]['reason'],'unregistered leaf')
        original=copy.deepcopy(self.value)
        for mutate in (lambda v:v.update(format='unknown'),lambda v:v.update(version=2),
                       lambda v:v['functions'][0]['walk'].update(body_sha256='0'*64),
                       lambda v:v['functions'][0]['instructions'][0].update(code_hex='cc'),
                       lambda v:v['functions'][0]['instructions'][0].update(size=16),
                       lambda v:v['functions'][0]['instructions'].reverse()):
            value=copy.deepcopy(original);mutate(value)
            with self.assertRaises(ValueError):summarize(value)
        with self.assertRaises(ValueError):summarize(original,entries=[0x999])
        with self.assertRaises(ValueError):summarize(original,radius=513)

    def test_cli_new_output_and_no_overwriting_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);source=root/'source.json';source.write_text(json.dumps(self.value));before=source.read_bytes()
            tool=Path(__file__).resolve().parents[1]/'tools/summarize_engine_evidence.py'
            result=subprocess.run([sys.executable,str(tool),str(source),'--calls','--output',str(source)],capture_output=True,text=True)
            self.assertEqual(result.returncode,2);self.assertEqual(source.read_bytes(),before)
            target=root/'summary.json'
            result=subprocess.run([sys.executable,str(tool),str(source),'--around','0x101','--output',str(target)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(json.loads(target.read_text())['source_sha256'],hashlib.sha256(before).hexdigest())

    def test_large_inventory_filters_entries_and_preserves_checked_member_sites(self):
        wrappers=[]
        for index in range(681):
            f=copy.deepcopy(self.function);at=0x100+index*0x10
            f['walk'].update(function_rva=hex(at),end_rva=hex(at+7))
            for i in f['instructions']:i['rva']=hex(int(i['rva'],16)+index*0x10)
            wrappers.append(dict(function=f,sites=[dict(rva=hex(at),code_hex='90',member='0x148',read=True)]))
        value=dict(format='fdkss.engine_member_effects',version=1,functions=wrappers)
        summary=summarize(value);self.assertEqual(len(summary['rows']),64);self.assertTrue(summary['rows_truncated'])
        self.assertEqual(summary['matched_rows'],681)
        summary=summarize(value,entry_range=(0x2900,0x2920));self.assertFalse(summary['rows_truncated']);self.assertEqual(len(summary['rows']),2)
        self.assertEqual(summary['rows'][0]['selected_sites'][0]['member'],'0x148')
        context=summarize(value,entries=[0x2900],site_context=True,radius=1)['rows'][0]['instructions']
        self.assertEqual([i['rva'] for i in context],['0x2900','0x2901'])
        wrappers[640]['sites'][0]['code_hex']='cc'
        with self.assertRaisesRegex(ValueError,'Selected site bytes'):summarize(value,entries=[0x2900])
        with self.assertRaises(ValueError):summarize(value,entry_range=(0x2920,0x2900))


if __name__=='__main__':unittest.main()
