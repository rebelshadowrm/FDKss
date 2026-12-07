"""Preserve selected matrix inputs and detect drift between cleaned trials.

This is file provenance, not an execution sandbox or a claim that Python's
already imported modules, OS libraries or the complete game environment are pinned.
"""
import argparse
import hashlib
from importlib import metadata
import json
from pathlib import Path
import platform
import re
import sys

MAX_FILES=8192
MAX_FILE_BYTES=64*1024*1024
MAX_TOTAL_BYTES=256*1024*1024
MODS={'with-diagnostics':'RuntimeDiagnostics',
      'with-application-state':'ApplicationStateObserver',
      'with-application-viewport':'ViewportObserver','with-scene-loads':'SceneLoadJournal',
      'with-current-scene':'CurrentSceneObserver'}


def native_clock_files(repo, dll):
    return {'Native/main.dll': Path(dll), 'Scripts/main.lua': Path(repo)/'examples/Mods/NativeClock/Scripts/main.lua'}


def collect(repo,runner_tools,cases):
    """Conservative source/tool sets plus the exact selected scenarios/fixtures."""
    repo=Path(repo).resolve();files={}
    def tree(label,root,suffixes=None,recursive=True):
        root=Path(root).resolve()
        if not root.is_dir():raise ValueError('Input directory missing: '+str(root))
        for path in sorted(root.rglob('*') if recursive else root.iterdir()):
            if path.is_dir():continue
            if suffixes is not None and path.suffix not in suffixes:continue
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                raise ValueError('Linked matrix input refused: '+str(path))
            if not path.is_file():raise ValueError('Regular matrix input required: '+str(path))
            files[label+'/'+path.relative_to(root).as_posix()]=path
    # Include both installed/imported tools and source subprocess tools. No caches,
    # private original-code fixtures, planning documents or game binaries are copied.
    for label,folder in (('runner-tools',runner_tools),('source-tools',repo/'tools')):
        tree(label,folder,{'.py','.lua','.json','.h','.inc','.txt'},False)
    tree('source-windows',repo/'src/windows',{'.cpp','.h','.hpp','.inc'})
    tree('source-include',repo/'include',{'.h','.hpp','.inc'})
    for mod in sorted({mod for case in cases for option,mod in MODS.items() if option in case['options']}):
        tree('mods/'+mod,repo/'examples/Mods'/mod)
    for case in cases:
        for key in ('scenario_file','scene_preparation','known_field_contract'):
            if key in case:files['cases/'+case['id']+'/'+key+'.json']=Path(case[key])
        if 'save_fixture' in case:tree('cases/'+case['id']+'/fixture',case['save_fixture'])
        if 'passive_batch_source' in case:
            from prepare_passive_game_tests import batch_inputs
            files.update({'cases/'+case['id']+'/passive-batch/'+name:path
                          for name,path in batch_inputs(case['passive_batch_source']).items()})
        if 'native_clock' in case:
            files.update({f"cases/{case['id']}/native-clock/{name}":path
                          for name,path in native_clock_files(repo,case['native_clock']).items()})
    if not files or len(files)>MAX_FILES:raise ValueError('Matrix input file-count bound exceeded')
    return dict(sorted(files.items()))


def file_bytes(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_FILE_BYTES:
        raise ValueError('Bounded regular matrix input required: '+str(path))
    with path.open('rb') as stream:data=stream.read(MAX_FILE_BYTES+1)
    if len(data)>MAX_FILE_BYTES:raise ValueError('Matrix input grew beyond bound')
    return data


def inspect(files):
    if not 1<=len(files)<=MAX_FILES:raise ValueError('Matrix input file-count bound exceeded')
    total=sum(len(file_bytes(path)) for path in files.values())
    if total>MAX_TOTAL_BYTES:raise ValueError('Matrix input total-size bound exceeded')
    return dict(files=len(files),bytes=total)


def digest(data):return hashlib.sha256(data).hexdigest()


def environment():
    versions={}
    for name in ('pefile','capstone'):
        try:versions[name]=metadata.version(name)
        except metadata.PackageNotFoundError:versions[name]=None
    return dict(python=sys.version,platform=platform.platform(),executable=str(Path(sys.executable).resolve()),
                executable_sha256=digest(file_bytes(sys.executable)),package_versions=versions)


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def capture(files,destination):
    """Save exact bytes and a canonical manifest before launching any trial."""
    if not 1<=len(files)<=MAX_FILES:raise ValueError('Matrix input file-count bound exceeded')
    destination=Path(destination);destination.mkdir(parents=True,exist_ok=False)
    rows=[];total=0
    for name,path in sorted(files.items()):
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts:raise ValueError('Unsafe input name')
        data=file_bytes(path);total+=len(data)
        if total>MAX_TOTAL_BYTES:raise ValueError('Matrix input total-size bound exceeded')
        output=destination/'files'/relative;output.parent.mkdir(parents=True,exist_ok=True);output.write_bytes(data)
        rows.append(dict(name=name,source=str(Path(path).resolve()),bytes=len(data),sha256=digest(data)))
    value=dict(format='fdkss.game-test-inputs',version=1,scope='Selected file provenance; no isolated Python or complete environment guarantee',
               environment=environment(),files=rows,total_bytes=total)
    value['content_sha256']=digest(canonical(value))
    (destination/'inputs.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf8')
    verify(files,value)
    return value


def staged_mods(stage,value,options,*,native_clock_case=None):
    """Check copied mod inputs actually used by a completed shared-runner trial."""
    checked=0
    selected={mod for option,mod in MODS.items() if option in options}
    names={row['name'] for row in value['files']}
    for mod in selected:
        if not {f'mods/{mod}/Scripts/main.lua',f'mods/{mod}/enabled.txt'}<=names:
            raise ValueError('Selected mod inputs missing from archive: '+mod)
    for row in value['files']:
        if not row['name'].startswith('mods/') or row['name'].split('/')[1] not in selected:continue
        path=Path(stage)/'Mods'/row['name'][len('mods/'):]
        data=file_bytes(path)
        if len(data)!=row['bytes'] or digest(data)!=row['sha256']:
            raise ValueError('Staged mod differs from archived input: '+row['name'])
        checked+=1
    if native_clock_case is not None:
        prefix=f'cases/{native_clock_case}/native-clock/'
        inputs={row['name'][len(prefix):]:row for row in value['files'] if row['name'].startswith(prefix)}
        if set(inputs)!={'Native/main.dll','Scripts/main.lua'}:
            raise ValueError('NativeClock fixture inputs missing or unexpected in archive')
        mod=Path(stage)/'Mods/NativeClock'
        for name,row in inputs.items():
            data=file_bytes(mod/name)
            if len(data)!=row['bytes'] or digest(data)!=row['sha256']:
                raise ValueError('Staged NativeClock input differs: '+name)
        if file_bytes(mod/'enabled.txt'):
            raise ValueError('Staged NativeClock enable marker differs')
        checked+=len(inputs)
    return dict(status='passed',files=checked)


def verify(files,value):
    expected={r['name']:r for r in value['files']}
    if set(files)!=set(expected):raise ValueError('Matrix input set changed')
    for name,path in files.items():
        row=expected[name];data=file_bytes(path)
        if str(Path(path).resolve())!=row['source'] or len(data)!=row['bytes'] or digest(data)!=row['sha256']:
            raise ValueError('Matrix input changed: '+name)


def verified_snapshot(destination, expected_hash):
    """Load and verify the saved copies independently of the working tree."""
    destination=Path(destination);value=json.loads((destination/'inputs.json').read_text(encoding='utf8'))
    if (value['format'],value['version'])!=('fdkss.game-test-inputs',1):raise ValueError('Unknown input snapshot format')
    recorded=value.pop('content_sha256')
    if recorded!=expected_hash or digest(canonical(value))!=expected_hash:raise ValueError('Input manifest hash differs')
    rows=value['files']
    if not 1<=len(rows)<=MAX_FILES or len({r['name'] for r in rows})!=len(rows):raise ValueError('Invalid input snapshot file list')
    total=0
    for row in rows:
        relative=Path(row['name']);path=destination/'files'/relative
        if relative.is_absolute() or '..' in relative.parts or not path.resolve().is_relative_to((destination/'files').resolve()):
            raise ValueError('Input snapshot path escaped')
        data=file_bytes(path);total+=len(data)
        if len(data)!=row['bytes'] or digest(data)!=row['sha256']:raise ValueError('Saved input differs: '+row['name'])
    if total!=value['total_bytes'] or total>MAX_TOTAL_BYTES:raise ValueError('Input snapshot byte count differs')
    return dict(value, content_sha256=recorded)


def audit(destination,expected_hash):
    """Verify saved copies independently of the current working tree."""
    value = verified_snapshot(destination,expected_hash)
    return dict(status='passed',files=len(value['files']),bytes=value['total_bytes'],content_sha256=expected_hash)


def matrix_snapshot(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError('Expected a saved matrix result file')
    result = json.loads(path.read_text(encoding='utf8'))
    if (not isinstance(result,dict) or (result.get('format'),result.get('version')) != ('fdkss.game-matrix-result',2)
            or result.get('status') not in ('running','passed','failed','stopped')):
        raise ValueError('Expected a version2 game matrix result with captured inputs')
    descriptor = result['input_snapshot']
    expected = descriptor['sha256']
    if descriptor['receipt'] != 'input-snapshot/inputs.json' or not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected):
        raise ValueError('Invalid matrix input snapshot link')
    native = result['native_inputs']
    if (not isinstance(native,dict) or set(native) != {'fdkss.dll','fdkss_inject.exe'} or
            any(not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{64}',sha) for sha in native.values())):
        raise ValueError('Invalid archived native binary pins')
    archive = path.parent/'input-snapshot'
    if archive.resolve().parent != path.parent or archive.is_symlink():
        raise ValueError('Input snapshot leaves its matrix directory')
    for name in ('inputs.json','files'):
        entry = archive/name
        if entry.resolve().parent != archive.resolve() or entry.is_symlink():
            raise ValueError('Input snapshot files leave their archive')
    snapshot = verified_snapshot(archive,expected)
    totals = {'files':len(snapshot['files']), 'bytes':snapshot['total_bytes']}
    if any(key in descriptor and (type(descriptor[key]) is not int or descriptor[key] != count)
           for key,count in totals.items()):
        raise ValueError('Input snapshot link totals differ')
    if not isinstance(snapshot['environment'],dict):
        raise ValueError('Invalid recorded Python environment')
    return result['status'], native, snapshot


def compare_matrices(before, after, *, max_rows=32):
    if type(max_rows) is not int or not 0 <= max_rows <= 64:
        raise ValueError('Max rows must be 0 to 64')
    old_status, old_native, old = matrix_snapshot(before)
    new_status, new_native, new = matrix_snapshot(after)

    def method_files(value):
        return {row['name']:dict(bytes=row['bytes'],sha256=row['sha256']) for row in value['files']}

    left, right = method_files(old), method_files(new)
    counts = dict(added=0,removed=0,changed=0,unchanged=0)
    by_status = {status:[] for status in ('changed','added','removed')}
    for name in sorted(left.keys() | right.keys()):
        prior, current = left.get(name), right.get(name)
        if prior == current:
            state = 'unchanged'
        elif prior is None:
            state = 'added'
        elif current is None:
            state = 'removed'
        else:
            state = 'changed'
        counts[state] += 1
        if state != 'unchanged' and len(by_status[state]) < max_rows:
            by_status[state].append(dict(name=name,status=state,before=prior,after=current))
    rows = (by_status['changed'] + by_status['added'] + by_status['removed'])[:max_rows]
    native = [dict(name=name,before=old_native[name],after=new_native[name])
              for name in sorted(old_native) if old_native[name] != new_native[name]]
    missing = object()
    old_env, new_env = old['environment'], new['environment']
    environment = sorted(name for name in old_env.keys() | new_env.keys()
                         if old_env.get(name,missing) != new_env.get(name,missing))
    changed = counts['added']+counts['removed']+counts['changed']
    return dict(format='fdkss.game-test-input-comparison',version=1,status='compared',
                selected_inputs_match=not changed and not native and not environment,
                before=dict(matrix_status=old_status,snapshot_sha256=old['content_sha256']),
                after=dict(matrix_status=new_status,snapshot_sha256=new['content_sha256']),
                copied_files=dict(**counts,rows=rows,omitted=changed-len(rows)),
                changed_native_pins=native,changed_environment_fields=environment,
                scope='Saved selected files and recorded native and Python pins only')


def main():
    parser = argparse.ArgumentParser(description='Compare the verified archived inputs of two saved game matrices')
    parser.add_argument('before',type=Path)
    parser.add_argument('after',type=Path)
    parser.add_argument('--max-rows',type=int,default=32,help='Show 0 to 64 differing input rows')
    parser.add_argument('--require-identical',action='store_true',help='Exit 1 when the recorded inputs differ')
    args = parser.parse_args()
    try:
        value = compare_matrices(args.before,args.after,max_rows=args.max_rows)
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,RecursionError) as error:
        print(json.dumps(dict(status='refused',reason=str(error)[:256])))
        return 2
    print(json.dumps(value,indent=2,allow_nan=False))
    return int(args.require_identical and not value['selected_inputs_match'])


if __name__=='__main__':
    raise SystemExit(main())
