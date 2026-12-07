"""Run the shipped TimeScaleDemo through the Lua host lifecycle with a controlled clock."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


HOST = Path(sys.argv.pop(1)).resolve()
SOURCE = Path(__file__).resolve().parents[1]/'examples/Mods/TimeScaleDemo/Scripts/main.lua'
FIXTURE = '''
local fixture_value,attempts,writes = INITIAL,0,0
fdk.engine.framework = setmetatable({}, {__index=function(_,name)
    assert(name=='time_scale')
    return fixture_value
end})
function other_writer(value) fixture_value=value end
fdk.set_time_scale_if_current=function(expected,replacement)
    local prior=fixture_value
    attempts=attempts+1
    if prior~=expected then return {applied=false,previous=prior,value=prior} end
    writes=writes+1
    fixture_value=string.unpack('<f',string.pack('<f',replacement))
    return {applied=true,previous=prior,value=fixture_value}
end
'''
FINISH = '''
fdk.on('stop',function() print('fixture final '..fixture_value..','..attempts..','..writes) end)
'''


class TimeScaleDemoTests(unittest.TestCase):
    def run_demo(self, commands, *, initial=1.0):
        with tempfile.TemporaryDirectory() as folder:
            mod = Path(folder)/'Mods/TimeScaleDemo'
            (mod/'Scripts').mkdir(parents=True)
            (mod/'enabled.txt').touch()
            wrapped = FIXTURE.replace('INITIAL',str(initial)) + SOURCE.read_text(encoding='utf8') + FINISH
            (mod/'Scripts/main.lua').write_text(wrapped,encoding='utf8')
            completed = subprocess.run([HOST,mod.parent],input='\n'.join((*commands,'quit','')),
                                       capture_output=True,text=True,timeout=10)
        self.assertEqual(completed.returncode,0,completed.stderr)
        self.assertEqual(completed.stderr,'')
        rows = [line.split('fixture final ',1)[1] for line in completed.stdout.splitlines() if 'fixture final ' in line]
        self.assertEqual(len(rows),1,completed.stdout)
        value,attempts,writes = rows[0].split(',')
        return (float(value),int(attempts),int(writes)),completed.stdout

    def test_completed_demo_or_early_stop_restores_the_value_once(self):
        complete, log = self.run_demo(('tick 0.25','tick 0.25','tick 0.25','tick 0.25'))
        self.assertEqual(complete,(1.,2,2))
        self.assertIn('Time-scale test complete',log)
        early, log = self.run_demo(('tick 0.25',))
        self.assertEqual(early,(1.,2,2))
        self.assertNotIn('Time-scale test complete',log)

    def test_baseline_drift_and_target_already_present_leave_the_value_alone(self):
        drift, log = self.run_demo(('exec TimeScaleDemo other_writer(1.25)','tick 0.25','tick 0.75'))
        self.assertEqual(drift,(1.25,1,0))
        self.assertIn('Time scale changed before the demo write',log)
        correct, log = self.run_demo(('tick 0.25','tick 0.5'),initial=.5)
        self.assertEqual(correct,(.5,0,0))
        self.assertIn('Time scale already matches the demo target',log)

    def test_later_writer_survives_normal_and_early_stop(self):
        common = ('tick 0.25','exec TimeScaleDemo other_writer(1.25)')
        for commands in (common,(*common,'tick 0.5','tick 0.5')):
            with self.subTest(commands=commands):
                result, log = self.run_demo(commands)
                self.assertEqual(result,(1.25,2,1))
                self.assertIn('Time scale changed after the demo write',log)


if __name__=='__main__':
    unittest.main()
