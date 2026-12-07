"""Actual Lua host tests on synthetic scalar snapshots; no game acceptance."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

source='''
local state
local reads=0
local events,rectangles={},{}
-- Synthetic Lua readers isolate observer semantics; no native bindings installed.
fdk.application_state_snapshot=function() reads=reads+1; return state and {state_id=state} or nil end
fdk.application_viewport_snapshot=function() return state and {x=state,y=0,width=100+state,height=80} or nil end
local function record(target,new,old,initial,key)
    target[#target+1]='{"current":'..tostring(new and new[key] or 'null')..',"previous":'..
        tostring(old and old[key] or 'null')..',"initial":'..tostring(initial)..'}'
    if new then new[key]=999 end
    if old then old[key]=888 end
end
local token=fdk.observe_application_state(.01,function(new,old,initial) record(events,new,old,initial,'state_id') end)
local viewport_token=fdk.observe_application_viewport(.01,function(new,old,initial) record(rectangles,new,old,initial,'width') end)
function set_state(value) state=value end
function report()
    return '{"reads":'..reads..',"events":['..table.concat(events,',')..'],"rectangles":['..table.concat(rectangles,',')..']}'
end
function cancel() return fdk.cancel_timer(token) and fdk.cancel_timer(viewport_token) end
fdk.on('stop',function() fdk.log('fixture stopped') end)
function invalid_arguments_refused()
    for _,value in ipairs({-1,0,.001,60.1,math.huge,'1'}) do
        assert(not pcall(fdk.observe_application_state,value,function() end))
    end
    assert(not pcall(fdk.observe_application_state,0/0,function() end))
    assert(not pcall(fdk.observe_application_state,.1,1))
    return true
end
'''
with tempfile.TemporaryDirectory() as directory:
    mods=Path(directory)/'Mods';mod=mods/'SyntheticSnapshots';(mod/'Scripts').mkdir(parents=True)
    (mod/'enabled.txt').write_text('1');(mod/'Scripts/main.lua').write_text(source)
    commands=['tick','exec SyntheticSnapshots set_state(2)','tick','tick',
        'exec SyntheticSnapshots set_state(nil)','tick','exec SyntheticSnapshots set_state(3)','tick','tick',
        'exec SyntheticSnapshots return report()','exec SyntheticSnapshots return invalid_arguments_refused()',
        'exec SyntheticSnapshots return cancel()','tick','exec SyntheticSnapshots return report()',
        'reload SyntheticSnapshots','exec SyntheticSnapshots return report()','tick','exec SyntheticSnapshots return report()','quit']
    command='\n'.join('tick 0.02' if line=='tick' else line for line in commands)+'\n'
    run=subprocess.run([str(Path(sys.argv[1]).resolve()),str(mods)],input=command,capture_output=True,text=True,timeout=10)
    assert run.returncode==0 and not run.stderr,(run.stdout,run.stderr)
    values=[json.loads(line) for line in run.stdout.splitlines() if line.startswith('{')]
    assert len(values)==4,run.stdout
    expected=[dict(current=None,previous=None,initial=True),dict(current=2,previous=None,initial=False),
        dict(current=None,previous=2,initial=False),dict(current=3,previous=None,initial=False)]
    assert values[0]['events']==expected and values[0]['reads']==6,values
    expected_rectangles=[dict(v,current=None if v['current'] is None else 100+v['current'],
        previous=None if v['previous'] is None else 100+v['previous']) for v in expected]
    assert values[0]['rectangles']==expected_rectangles,values
    assert values[1]==values[0],values
    assert values[2]==dict(reads=0,events=[],rectangles=[]),values
    assert values[3]['reads']==1 and values[3]['events']==expected[:1],values
    assert run.stdout.splitlines().count('true')==2,run.stdout
    host=[str(Path(sys.argv[1]).resolve()),'--batch',str(mods)]
    strict=subprocess.run(host,input=command,capture_output=True,text=True,timeout=10)
    assert strict.returncode==0 and not strict.stderr,(strict.stdout,strict.stderr)
    assert [json.loads(line) for line in strict.stdout.splitlines() if line.startswith('{')]==values,strict.stdout
    for broken,diagnostic in (
        ('tick','Batch tick requires explicit seconds'), ('tick 61','Explicit tick requires finite'),
        ('exec SyntheticSnapshots', 'Usage: exec'), ('emit event', 'Usage: emit'),
        ("exec SyntheticSnapshots error('batch assertion')",'batch assertion'),
        ('reload NoSuchMod','Status '), ('tick 0.1\0','Batch command contains NUL'), ('unknown','Unknown command'),
    ):
        strict=subprocess.run(host,input=f"exec SyntheticSnapshots return 'before'\n{broken}\n"
                             "exec SyntheticSnapshots return 'after'\n",capture_output=True,text=True,timeout=10)
        assert strict.returncode==1 and diagnostic in strict.stderr and 'Batch stopped at line 2' in strict.stderr,strict
        lines=strict.stdout.splitlines()
        assert 'before' in lines and 'after' not in lines and strict.stdout.count('fixture stopped')==1,strict.stdout
    refused=subprocess.run([str(Path(sys.argv[1]).resolve()),str(mods)],input='tick -1\ntick nan\ntick 61\ntick 0.1extra\nexec SyntheticSnapshots return report()\nquit\n',capture_output=True,text=True,timeout=10)
    assert refused.returncode==0 and refused.stderr.count('Explicit tick requires finite seconds in 0..60')==4,(refused.stdout,refused.stderr)
    report=json.loads(next(line for line in refused.stdout.splitlines() if line.startswith('{')))
    assert report==dict(reads=0,events=[],rectangles=[]),report
    unavailable=Path(directory)/'UnavailableMods'/'UnavailableObserver';(unavailable/'Scripts').mkdir(parents=True)
    (unavailable/'enabled.txt').write_text('1')
    (unavailable/'Scripts/main.lua').write_text("local token=fdk.observe_application_state(.01,function() error('unexpected callback') end); function cancel() return fdk.cancel_timer(token) end")
    refused=subprocess.run([str(Path(sys.argv[1]).resolve()),str(unavailable.parent)],
        input='tick 0.02\ntick 0.02\nexec UnavailableObserver return cancel()\nquit\n',capture_output=True,text=True,timeout=10)
    assert refused.returncode==0 and not refused.stderr,(refused.stdout,refused.stderr)
    assert refused.stdout.count('timer callback failed:')==1 and 'unexpected callback' not in refused.stdout,refused.stdout
    assert refused.stdout.splitlines().count('false')==1,refused.stdout
print('Actual Lua host: nil/change suppression, copied callback isolation, cancellation, bounds and reload passed.')
