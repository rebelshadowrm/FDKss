"""Exercise the distributed mod in the real standalone Lua host without game bindings."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

host=Path(sys.argv[1]).resolve()
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    mods=Path(directory)/'Mods';mods.mkdir()
    shutil.copytree(root/'examples/Mods/RuntimeDiagnostics',mods/'RuntimeDiagnostics')
    result=subprocess.run([str(host),str(mods)],input='tick\nexec RuntimeDiagnostics return diagnostics_snapshot()\nreload RuntimeDiagnostics\nexec RuntimeDiagnostics return diagnostics_snapshot()\nquit\n',text=True,capture_output=True,timeout=10)
    assert result.returncode==0,(result.stdout,result.stderr)
    assert not result.stderr,result.stderr
    snapshots=[json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    assert len(snapshots)==2
    assert snapshots[0]['updates']==1 and snapshots[1]['updates']==0
    assert all(s['native_game'] is False and s['build_sha256']=='standalone' and s['owner']['thread']==0 for s in snapshots)
    for event in ('start','stop'):assert result.stdout.count('RuntimeDiagnostics '+event+' standalone')==2
print('Standalone example start/update/reload/stop and explicit unavailable game bindings passed.')
