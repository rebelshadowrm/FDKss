"""Synthetic pinned-image dependency bounds and saved-provenance refusal tests."""
import copy,hashlib,json,struct,subprocess,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from engine_leaf_data import capture,validate,read_sites
from freeze_engine_evidence import decode_leaf_sequence,freeze_pe
from summarize_engine_evidence import summarize


def leaf(entry=0x200,target=0x500,opcode='0f1005',reads=1):
    code=b''
    for _ in range(reads):
        code+=bytes.fromhex(opcode)+struct.pack('<i',target-(entry+len(code)+7))
    code+=b'\xc3'
    return dict(entry=entry,end_rva=entry+len(code),code_hex=code.hex(),
        body_sha256=hashlib.sha256(code).hexdigest(),instructions=decode_leaf_sequence(code,entry),
        anchors=[dict(kind='pointer-word',rva='0x410',code_hex=(0x140000000+entry).to_bytes(8,'little').hex())])


def fixture(leaves=None):
    leaves=leaves or [leaf()];image=bytearray(0x1000)
    for row in leaves:image[row['entry']:row['end_rva']]=bytes.fromhex(row['code_hex'])
    image[0x500:0x510]=bytes(range(16))
    sections=[dict(rva=0x100,bytes=0x200,characteristics=0x60000020),
              dict(rva=0x400,bytes=0x200,characteristics=0x40000040),
              dict(rva=0x700,bytes=0x20,characteristics=0x40000040)]
    return image,sections,leaves


class LeafDataTests(unittest.TestCase):
    def test_exact_read_spans_origins_and_owned_section_records(self):
        image,sections,leaves=fixture();value=capture(image,sections,leaves);refs=validate(value,leaves)
        self.assertEqual(len(refs),1);self.assertEqual((refs[0]['sequence_entry'],refs[0]['instruction_rva'],refs[0]['rva'],refs[0]['bytes']),(0x200,0x200,0x500,16))
        self.assertEqual(refs[0]['code_hex'],bytes(range(16)).hex())
        sections[0]['rva']=99;self.assertEqual(value['sections'][0]['rva'],0x100)
        self.assertEqual(image[0x500:0x510],bytes(range(16)))

    def test_address_only_and_scalar_immediate_leaves_record_zero_reads(self):
        for code in (bytes.fromhex('488d05f9020000c3'),bytes.fromhex('c7010000803fc3')):
            row=leaf();row.update(code_hex=code.hex(),end_rva=row['entry']+len(code),body_sha256=hashlib.sha256(code).hexdigest(),instructions=decode_leaf_sequence(code,row['entry']))
            image,sections,leaves=fixture([row]);value=capture(image,sections,leaves)
            self.assertEqual(validate(value,leaves),[])

    def test_scalar_and_vector_rip_move_widths(self):
        for opcode,width in (('8a05',1),('668b05',2),('8b05',4),('488b05',8),
                             ('f30f1005',4),('f20f1005',8),('660f6f05',16)):
            row=leaf();prefix=bytes.fromhex(opcode);code=prefix+struct.pack('<i',0x500-(0x200+len(prefix)+4))+b'\xc3'
            row.update(code_hex=code.hex(),end_rva=0x200+len(code),body_sha256=hashlib.sha256(code).hexdigest(),instructions=decode_leaf_sequence(code,0x200))
            image,sections,leaves=fixture([row]);ref=capture(image,sections,leaves)['references'][0]
            self.assertEqual((ref['rva'],ref['bytes'],ref['code_hex']),(0x500,width,bytes(range(width)).hex()))

    def test_mutable_code_unreadable_crossing_and_overlapping_sections_refuse(self):
        for flags in (0xc0000040,0x60000040,0x40):
            image,sections,leaves=fixture();sections[1]['characteristics']=flags
            with self.assertRaises(ValueError):capture(image,sections,leaves)
        for target in (0x5f8,0xff8,-4):
            image,sections,leaves=fixture([leaf(target=target)])
            with self.assertRaises(ValueError):capture(image,sections,leaves)
        image,sections,leaves=fixture();sections.append(dict(sections[1]))
        with self.assertRaises(ValueError):capture(image,sections,leaves)
        for broken in ([],[None],[dict(rva=True,bytes=1,characteristics=0)],sections*40):
            with self.assertRaises(ValueError):capture(image,broken,leaves)

    def test_rip_writes_and_unsupported_reads_refuse_without_partial_output(self):
        for opcode in ('0f1105','0f5705'):
            image,sections,leaves=fixture([leaf(opcode=opcode)])
            with self.assertRaisesRegex(ValueError,'Unsupported leaf RIP'):capture(image,sections,leaves)

    def test_source_code_section_and_pinned_bytes_must_match(self):
        image,sections,leaves=fixture();image[0x200]^=1
        with self.assertRaisesRegex(ValueError,'pinned image'):capture(image,sections,leaves)
        image,sections,leaves=fixture();sections[0]['characteristics']=0x40000040
        with self.assertRaisesRegex(ValueError,'executable section'):capture(image,sections,leaves)
        leaves[0]['body_sha256']='0'*64
        with self.assertRaises(ValueError):read_sites(leaves)
        with self.assertRaises(ValueError):read_sites([])

    def test_saved_missing_duplicate_targets_bytes_and_claims_refuse(self):
        image,sections,leaves=fixture();value=capture(image,sections,leaves)
        mutations=[lambda v:v['references'].clear(),lambda v:v['references'].append(copy.deepcopy(v['references'][0])),
            lambda v:v['references'][0].update(rva=0x510),lambda v:v['references'][0].update(bytes=8),
            lambda v:v['references'][0].update(instruction_rva=0x201),lambda v:v['references'][0].update(sequence_entry=True),
            lambda v:v['references'][0].update(instruction_hex='90'*7),lambda v:v['references'][0].update(code_hex='00'*16),
            lambda v:v['references'][0].update(sha256='0'*64),lambda v:v.update(version=True),
            lambda v:v.update(image_bytes=0),lambda v:v['sections'][1].update(characteristics=0xc0000040)]
        for mutate in mutations:
            bad=copy.deepcopy(value);mutate(bad)
            with self.assertRaises(ValueError):validate(bad,leaves)

    def test_reference_bound_and_repeated_targets_keep_source_origins(self):
        leaves=[leaf(0x1000+n*0x100,reads=4) for n in range(16)]
        sites=read_sites(leaves);self.assertEqual(len(sites),64);self.assertEqual(len({r['instruction_rva'] for r in sites}),64)
        self.assertEqual({r['rva'] for r in sites},{0x500})
        with self.assertRaises(ValueError):read_sites([leaf(0x1000+n*0x100,reads=5) for n in range(16)])
        with self.assertRaises(ValueError):read_sites([leaf(),leaf()])

    def test_saved_summary_filters_without_omitting_coverage_validation(self):
        image,sections,leaves=fixture([leaf(),leaf(0x220)])
        value=dict(format='fdkss.frozen_engine_evidence',version=1,preferred_image_base=0x140000000,fixtures=[],leaf_sequences=leaves,leaf_data=capture(image,sections,leaves))
        full=summarize(value);self.assertEqual(full['leaf_data']['source_read_references'],2)
        selected=summarize(value,entries=[0x200]);self.assertEqual(selected['leaf_data']['matched_read_references'],1)
        self.assertEqual(selected['leaf_data']['omitted_read_references'],1)
        self.assertNotIn('code_hex',selected['leaf_data']['references'][0])
        value['leaf_data']['references'][1]['sha256']='0'*64
        with self.assertRaises(ValueError):summarize(value,entries=[0x200])

    def test_pinned_freezer_opt_in_preserves_defaults_and_cli_flag(self):
        from pe_unwind import FunctionFamilies
        image,sections,leaves=fixture();caller=bytes.fromhex('4883ec28e8f70000004883c428c3')
        image[0x100:0x100+len(caller)]=caller;image[0x700]=1
        image[0x410:0x418]=(0x140000200).to_bytes(8,'little')
        families=FunctionFamilies(image,[(0x100,0x100+len(caller),0x700)],[(0x100,0x300)])
        pe=SimpleNamespace(FILE_HEADER=SimpleNamespace(Machine=0x8664),OPTIONAL_HEADER=SimpleNamespace(Magic=0x20b,SizeOfImage=len(image),ImageBase=0x140000000),
            sections=[SimpleNamespace(VirtualAddress=s['rva'],Misc_VirtualSize=s['bytes'],Characteristics=s['characteristics']) for s in sections],get_memory_mapped_image=lambda:bytes(image))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'synthetic.exe';path.write_bytes(b'pinned synthetic PE stand-in');digest=hashlib.sha256(path.read_bytes()).hexdigest()
            with patch('pefile.PE',return_value=pe),patch('freeze_engine_evidence.from_pe',return_value=families):
                default=freeze_pe(path,digest,[0x100],leaf_calls=[(0x104,0x200)])
                captured=freeze_pe(path,digest,[0x100],leaf_calls=[(0x104,0x200)],leaf_data=True)
            self.assertNotIn('leaf_data',default);self.assertEqual(captured['fixtures'],default['fixtures'])
            self.assertEqual(summarize(captured)['leaf_data']['source_read_references'],1)
            reply=subprocess.run([sys.executable,str(ROOT/'tools/freeze_engine_evidence.py'),str(path),'--sha256','0'*64,'--entry','0x100','--leaf-data','--output',str(Path(folder)/'new.json')],capture_output=True,text=True)
            self.assertNotEqual(reply.returncode,0);self.assertIn('executable SHA-256 mismatch',reply.stderr)
            self.assertFalse((Path(folder)/'new.json').exists())


if __name__=='__main__':unittest.main()
