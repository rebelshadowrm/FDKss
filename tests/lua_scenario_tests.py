"""Run strict command scenarios through the actual standalone host."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch


TOOL = Path(__file__).resolve().parents[1]/'tools/run_lua_scenario.py'
sys.path.insert(0, str(TOOL.parent))
from run_lua_scenario import wait_for_host

HOST = Path(sys.argv[1]).resolve()
SCRIPT = """local clock=0
fdk.on('update',function(delta) clock=clock+delta end)
fdk.on('stop',function() fdk.log('fixture stopped') end)
function elapsed() return clock end
"""


child = Mock()
early_timeout = subprocess.TimeoutExpired(['host'], .999)
child.wait.side_effect = [early_timeout, 0]
with patch('run_lua_scenario.time.monotonic_ns', side_effect=[0, 0, 999_000_000, 999_000_000]):
    assert wait_for_host(child, 1) == 0
assert child.wait.call_count == 2


def invoke(*args):
    return subprocess.run([sys.executable,str(TOOL),*map(str,args)],capture_output=True,text=True,timeout=12)


with tempfile.TemporaryDirectory() as directory:
    folder = Path(directory)
    mods = folder/'Original Mods'
    fixture = mods/'Probe'
    (fixture/'Scripts').mkdir(parents=True)
    (fixture/'enabled.txt').write_text('1',encoding='utf8')
    script = fixture/'Scripts/main.lua'
    script.write_text(SCRIPT,encoding='utf8')
    commands = folder/'source.txt'

    def execute(name,text,timeout=3):
        commands.write_bytes(text.encode('utf-8-sig'))
        return invoke('run','--host',HOST,'--mods',mods,'--commands',commands,
                      '--output',folder/name,'--timeout',timeout)

    good = execute('good',"tick 0.25\r\nexec Probe assert(elapsed()==0.25); return 'verified'\r\n")
    assert good.returncode==0 and not good.stderr,good
    data = json.loads(good.stdout)
    good_out = folder/'good'
    log = good_out/'stdout.log'
    assert data['status']=='passed' and data['exit_code']==0 and data['failure'] is None,data
    assert data['host_sha256']==hashlib.sha256(HOST.read_bytes()).hexdigest(),data
    assert log.read_text(encoding='utf8').splitlines().count('verified')==1
    assert log.read_text(encoding='utf8').count('fixture stopped')==1
    assert (good_out/'inputs/commands.txt').read_bytes()==b"tick 0.25\nexec Probe assert(elapsed()==0.25); return 'verified'\n"
    assert log.read_bytes() and data['artifacts']['stdout.log']==hashlib.sha256(log.read_bytes()).hexdigest()
    assert script.read_text(encoding='utf8')==SCRIPT

    failed = execute('failed',"exec Probe error('expected Lua failure')\nexec Probe return 'unexpected'\n")
    data = json.loads(failed.stdout)
    fail_out = folder/'failed'
    assert failed.returncode==1 and data['status']=='failed' and data['failure']=='process-exit',failed
    assert 'Batch stopped at line 1' in (fail_out/'stderr.log').read_text(encoding='utf8')
    fail_log = (fail_out/'stdout.log').read_text(encoding='utf8')
    assert 'unexpected' not in fail_log and fail_log.count('fixture stopped')==1

    timeout = execute('timeout','exec Probe while true do end\n',1)
    assert timeout.returncode == 1 and timeout.stdout and not timeout.stderr, timeout
    data = json.loads(timeout.stdout)
    assert timeout.returncode==1 and data['failure']=='timeout' and data['exit_code'] is None,timeout
    assert (folder/'timeout/stdout.log').is_file()

    commands.unlink()
    script.write_text("error('original changed after the scenario')",encoding='utf8')
    replay = invoke('report',good_out/'result.json')
    assert replay.returncode==0 and json.loads(replay.stdout)['status']=='passed',replay
    replay = invoke('report',fail_out/'result.json')
    assert replay.returncode==1 and json.loads(replay.stdout)['failure']=='process-exit',replay
    original_receipt = (fail_out/'result.json').read_bytes()
    invalid = dict(json.loads(original_receipt),status='passed')
    (fail_out/'result.json').write_text(json.dumps(invalid),encoding='utf8')
    tampered = invoke('report',fail_out/'result.json')
    assert tampered.returncode==2 and 'contradicts' in tampered.stderr,tampered
    (fail_out/'result.json').write_bytes(original_receipt)
    log.write_bytes(log.read_bytes()+b'changed\n')
    tampered = invoke('report',good_out/'result.json')
    assert tampered.returncode==2 and 'commands or logs differ' in tampered.stderr,tampered
    archived = fail_out/'inputs/Mods/Probe/Scripts/main.lua'
    archived.write_text("error('modified')",encoding='utf8')
    tampered = invoke('report',fail_out/'result.json')
    assert tampered.returncode==2 and 'Mods input differs' in tampered.stderr,tampered
