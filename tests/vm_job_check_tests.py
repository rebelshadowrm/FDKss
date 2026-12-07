"""Exercise the installed VM job structure check with generated programs."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(sys.argv.pop(1)).resolve()
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from compile_script import compile_source


def compile_cases(*functions):
    return compile_source(dict(format='fdk-asm-1',functions=[dict(name=name,code=code) for name,code in functions]))


class JobCheckTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.folder/'input.scp'

    def run_check(self, source, index=0):
        self.source.write_bytes(source)
        completed = subprocess.run([TOOL,self.source,str(index),'--check-job'],cwd=self.folder,
                                   capture_output=True,text=True,timeout=5)
        self.assertEqual(self.source.read_bytes(),source)
        self.assertEqual(list(self.folder.iterdir()),[self.source])
        return completed

    def test_compiler_cases_produce_each_structural_mode(self):
        compiled = compile_cases(('Pure',[['return']]),('Wait',[['wait',.2],['return']]),
                                 ('Read',[['read_timer'],['return']]))
        for index,mode in enumerate(('pure','private-wait','private-timer-read')):
            with self.subTest(mode=mode):
                result = self.run_check(compiled,index)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(result.stderr,'')
                row = json.loads(result.stdout)
                self.assertEqual((row['format'],row['version'],row['root_index'],row['mode']),
                                 ('fdkss.vm.job.structure',1,index,mode))
                self.assertEqual(row['function_count'],1)
                self.assertGreater(row['instruction_count'],0)
                self.assertIs(row['runtime_verified'],False)

    def test_refuses_mixed_timers_native_commands_shared_declarations_and_bad_index(self):
        data = compile_cases(('Pure',[['return']]),('Mixed',[['wait',.02],['read_timer'],['return']]),
                             ('Native',[['push',-2],['native_abs'],['return']]))
        shared = bytearray(data)
        struct.pack_into('<I',shared,16,1)
        for source,index,error in ((data,1,'cannot be combined'),(data,2,'unsupported native'),
                                   (shared,0,'no shared variable declarations'),(data,99,'metadata')):
            with self.subTest(index=index,error=error):
                result = self.run_check(source,index)
                self.assertEqual(result.returncode,1)
                self.assertEqual(result.stdout,'')
                self.assertIn(error,result.stderr)

    def test_legacy_preview_and_output_still_instrument(self):
        self.source.write_bytes(compile_cases(('Pure',[['return']])))
        output = self.folder/'instrumented.scp'
        result = subprocess.run([TOOL,self.source,'0',output],cwd=self.folder,capture_output=True,text=True,timeout=5)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)['format'],'fdkss.vm.budget.preview')
        self.assertGreater(output.stat().st_size,self.source.stat().st_size)


if __name__=='__main__':
    unittest.main()
