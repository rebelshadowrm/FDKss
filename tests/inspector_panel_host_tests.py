"""Run the installed panel contract in two real Lua states with synthetic data."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


PROVIDER = r"""
panel = require('inspector_panel')
changes, ticks = 0, 0
fdk.on('update', function() ticks = ticks + 1 end)
function spec(value)
    return {title='Party', status=value and 'Short' or 'Full', available=true,
            controls={{id='compact', label='Compact', value=value}}}
end
function set(id, desired)
    assert(id == 'compact')
    changes = changes + 1
    return spec(desired)
end
original = spec(false)
panel.publish(original, set)
original.title = 'Edited'
original.controls[1].value = true
function check(provider, value, revision)
    local data, rev = fdk.read_mod_snapshot(provider, 'fdkss_inspector', 1)
    if not revision then assert(not data) return end
    local copy = fdk.decode_json(data)
    assert(copy.title == 'Party' and copy.controls[1].value == value and rev == revision)
end
function view(i, previous)
    local key = ('%032x'):format(i)
    local data = fdk.decode_json(panel._view(key, previous and previous.ticket))
    assert(data.mod == fdk.mod_name and data.ticket == key and data.schema == 1)
    return data
end
function change(data, expected, id, desired)
    if desired == nil then desired = true end
    local result = panel._apply(data.ticket, data.instance, data.revision, id or 'compact', desired)
    assert(result == expected, result)
end
function invalid()
    for _, mutate in ipairs({
        function(v) v.status = 'bad\ntext' end,
        function(v) v.title = utf8.char(0xfffd) end,
        function(v) v.title = string.char(255) end,
        function(v) v.status = ('x'):rep(513) end,
        function(v) v.unexpected = 1 end,
        function(v) v.available = 1 end,
        function(v) v.controls = {} end,
        function(v) v.controls[3] = v.controls[1] end,
        function(v) v.controls[2] = v.controls[1] end,
        function(v) v.controls[1].id = 'bad"' end,
        function(v) v.controls[1].value = 0 end,
        function(v) v.controls[1].label = '' end,
        function(v) v.controls[1].extra = true end,
        function(v) v.controls.extra = {} end,
        function(v) setmetatable(v, {}) end,
        function(v) setmetatable(v, {__metatable=false}) end,
        function(v) setmetatable(v.controls, {__metatable=false}) end,
        function(v) setmetatable(v.controls[1], {__metatable=false}) end,
    }) do
        local data = spec(false)
        mutate(data)
        assert(not pcall(panel.publish, data, set))
    end
    assert(not pcall(panel.publish, spec(false), nil))
    assert(not pcall(panel._view, 'bad'))
    return 'validations passed'
end
"""


def fixture(mods, name, module):
    scripts = mods / name / 'Scripts'
    scripts.mkdir(parents=True)
    (mods / name / 'enabled.txt').touch()
    (scripts / 'main.lua').write_text(PROVIDER, encoding='utf-8')
    shutil.copyfile(module, scripts / module.name)


def exercise(host, module):
    with tempfile.TemporaryDirectory() as temporary:
        mods = Path(temporary) / 'Mods'
        for name in ('Display', 'Peer'):
            fixture(mods, name, module)
        commands = [
            'tick 0.01',
            'exec Display return invalid()',
            "exec Peer check('Display', false, 1); return panel._view(('b'):rep(32))",
            'exec Display return panel._view(("a"):rep(32))',
            'reload Display',
            'exec Display return panel._view(("c"):rep(32))',
            # A ticket for a previous instance cannot be used, even with new identifiers.
            """exec Display d=view(1); d.ticket=('a'):rep(32); change(d, 'stale')""",
            "exec Display d=view(2); d.instance=d.instance+1; change(d, 'stale')",
            "exec Display d=view(3); d.revision=d.revision+1; change(d, 'stale')",
            "exec Display change(view(4), 'stale', 'other'); change(view(5), 'stale', 'compact', false)",
            "exec Display change(view(6), 'stale', 'compact', 1); assert(changes == 0)",
            "exec Display d=view(7); e=view(8,d); change(d, 'stale'); assert(changes == 0)",
            "exec Display d=view(9); change(e, 'applied'); change(e, 'stale'); change(d, 'stale')",
            "exec Peer check('Display', true, 2); check('Peer', false, 1); assert(changes == 0)",
            "exec Display assert(changes == 1); d=view(10); panel.publish(spec(false),set); change(d,'stale')",
            "exec Display d=view(11); for i=12,27 do view(i) end; change(d,'stale'); assert(changes == 1)",
            "exec Display v=spec(false); v.available=false; panel.publish(v,set); change(view(28),'stale')",
            "exec Display panel.publish(spec(false),function() return false end); d=view(29); change(d,'declined'); change(d,'stale')",
            "exec Display panel.publish(spec(false),set); d=view(30); assert(panel.withdraw()); change(d,'stale')",
            "exec Display assert(panel._view(('d'):rep(32))=='absent' and not panel.withdraw())",
            "exec Peer check('Display',nil,nil)",
            "exec Display panel.publish(spec(false),function() error('synthetic error') end); change(view(31),'unconfirmed')",
            "exec Peer check('Display',nil,nil)",
            "exec Display panel.publish(spec(false),function() return spec(false) end); change(view(32),'unconfirmed')",
            "exec Display panel.publish(spec(false),function() panel.publish(spec(true),set) end); change(view(33),'unconfirmed')",
            "exec Display function protected() local s=spec(true); setmetatable(s.controls[1],{__metatable=false}); return s end",
            "exec Display panel.publish(spec(false),protected); change(view(36),'unconfirmed')",
            "exec Peer check('Display',nil,nil)",
            "exec Display panel.publish(spec(false),set); d=view(34); fdk.publish_mod_snapshot('fdkss_inspector',1,'other'); change(d,'stale')",
            "exec Display assert(changes == 1); panel.publish(spec(true),set); change(view(35),'applied','compact',false); assert(changes == 2)",
            'unload Display',
            'tick 0.01',
            "exec Peer check('Display',nil,nil); check('Peer',false,1); assert(ticks == 2); return 'peer survived'",
            'quit',
        ]
        run = subprocess.run([str(host), '--batch', str(mods)], input='\n'.join(commands) + '\n',
                             encoding='utf-8', capture_output=True, timeout=15)
        if run.returncode or run.stderr:
            raise AssertionError((run.returncode, run.stdout, run.stderr))
        lines = run.stdout.splitlines()
        assert 'validations passed' in lines and 'peer survived' in lines, run.stdout
        peer, before, after = [json.loads(line) for line in lines if line.startswith('{')]
        assert peer['mod'] == 'Peer' and peer['instance'] != before['instance']
        assert before['mod'] == after['mod'] == 'Display' and before['revision'] == after['revision'] == 1
        assert before['instance'] != after['instance'] and before['panel'] == after['panel'] == peer['panel']
        assert before['panel']['controls'] == [dict(id='compact', label='Compact', value=False)]
        print('Panel host passed with current, stale, competing, invalid, withdrawn and unloaded controls')


if __name__ == '__main__':
    exercise(Path(sys.argv[1]).resolve(), Path(__file__).resolve().parents[1] / 'include/fdkss/inspector_panel.lua')
