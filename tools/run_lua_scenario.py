"""Run and audit standalone FDKss Lua scenarios without starting a game."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from game_test_saves import directory_identity, write_journal
from run_sky2_integration import inventory, tree_digest


FORMAT = 'fdkss.standalone-lua-scenario'
MAX_COMMAND_BYTES = 1024 * 1024
MAX_RECEIPT_BYTES = 64 * 1024
ARTIFACTS = ('inputs/commands.txt', 'stdout.log', 'stderr.log')


def regular(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f'Expected a regular file at {path}')
    return path


def file_digest(path):
    with regular(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def read_small(path, limit):
    with regular(path).open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data)>limit:
        raise ValueError(f'File exceeds {limit} bytes: {path}')
    return data


def mods_digest(path):
    directory_identity(path)
    return tree_digest(inventory(path))


def check_timeout(seconds):
    if type(seconds) is not int or not 1<=seconds<=300:
        raise ValueError('Timeout must be an integer from 1 to 300 seconds')


def unique_object(items):
    values = dict(items)
    if len(values)!=len(items):
        raise ValueError('Duplicate standalone scenario receipt field')
    return values


def wait_for_host(child, timeout):
    deadline = time.monotonic_ns() + timeout * 1_000_000_000
    while True:
        remaining = max(0, deadline - time.monotonic_ns()) / 1_000_000_000
        try:
            return child.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            # The Windows process wait rounds its timeout to milliseconds.
            if time.monotonic_ns() >= deadline:
                raise


def run(host, mods, commands, output, *, timeout=30):
    check_timeout(timeout)
    host = regular(Path(host)).resolve()
    if os.name=='nt' and host.suffix.lower()!='.exe':
        raise ValueError('Windows batch host must be an explicit executable')
    host_sha = file_digest(host)
    mods = Path(mods)
    directory_identity(mods)
    mods = mods.resolve()
    output = Path(output).resolve()
    if output.is_relative_to(mods):
        raise ValueError('Scenario output must be outside the original Mods directory')
    source_sha = mods_digest(mods)
    command_bytes = read_small(Path(commands),MAX_COMMAND_BYTES).decode('utf-8-sig')
    command_bytes = command_bytes.replace('\r\n','\n').encode('utf8')
    if not command_bytes:
        raise ValueError('Scenario commands are empty')

    output.mkdir(parents=True)
    inputs = output/'inputs'
    work = output/'work'
    shutil.copytree(mods,inputs/'Mods',symlinks=True)
    shutil.copytree(inputs/'Mods',work/'Mods',symlinks=True)
    if (mods_digest(inputs/'Mods')!=source_sha or mods_digest(work/'Mods')!=source_sha or
            mods_digest(mods)!=source_sha or file_digest(host)!=host_sha):
        raise ValueError('Standalone scenario inputs changed during staging')
    archived_commands = output/ARTIFACTS[0]
    archived_commands.write_bytes(command_bytes)

    options = {}
    if os.name=='nt':
        options['creationflags'] = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
    exit_code, failure, diagnostic = None, None, None
    started = time.monotonic_ns()
    with archived_commands.open('rb') as source, (output/'stdout.log').open('xb') as stdout, (output/'stderr.log').open('xb') as stderr:
        try:
            with subprocess.Popen([str(host),'--batch',str(work/'Mods')],cwd=work,stdin=source,
                                  stdout=stdout,stderr=stderr,**options) as child:
                try:
                    exit_code = wait_for_host(child, timeout)
                except BaseException:
                    child.kill()
                    child.wait()
                    raise
            if exit_code:
                failure = 'process-exit'
        except subprocess.TimeoutExpired:
            failure = 'timeout'
        except OSError as error:
            failure = 'launch'
            diagnostic = str(error)[:512]
    elapsed = time.monotonic_ns()-started
    receipt = dict(format=FORMAT,version=1,status='passed' if failure is None else 'failed',
                   host_sha256=host_sha, input_mods_sha256=source_sha, timeout_seconds=timeout,
                   elapsed_ns=elapsed, exit_code=exit_code, failure=failure, launch_error=diagnostic,
                   artifacts={name:file_digest(output/name) for name in ARTIFACTS})
    write_journal(output/'result.json',receipt)
    return report(output/'result.json')


def report(path):
    path = Path(path)
    value = json.loads(read_small(path,MAX_RECEIPT_BYTES).decode('utf8'),object_pairs_hook=unique_object)
    if (not isinstance(value,dict) or
            set(value)!=set('format version status host_sha256 input_mods_sha256 timeout_seconds '
                            'elapsed_ns exit_code failure launch_error artifacts'.split()) or
            value['format']!=FORMAT or type(value['version']) is not int or value['version']!=1):
        raise ValueError('Invalid standalone scenario receipt')
    check_timeout(value['timeout_seconds'])
    code, failure, elapsed = value['exit_code'],value['failure'],value['elapsed_ns']
    error = value['launch_error']
    if (type(elapsed) is not int or elapsed<0 or
            failure not in (None,'process-exit','timeout','launch') or
            (failure is None and (type(code) is not int or code!=0)) or
            (failure=='process-exit' and (type(code) is not int or code==0)) or
            (failure in ('timeout','launch') and code is not None) or
            (failure=='launch' and (not isinstance(error,str) or not 0<len(error)<=512)) or
            (failure!='launch' and error is not None) or
            value['status']!=('passed' if failure is None else 'failed') or
            (failure=='timeout' and elapsed<value['timeout_seconds']*1_000_000_000) or
            not isinstance(value['host_sha256'],str) or re.fullmatch('[0-9a-f]{64}',value['host_sha256']) is None):
        raise ValueError('Standalone scenario result contradicts recorded process state')
    if not isinstance(value['artifacts'],dict) or set(value['artifacts'])!=set(ARTIFACTS):
        raise ValueError('Unexpected standalone scenario artifact links')
    folder = path.parent
    directory_identity(folder/'inputs')
    if any(file_digest(folder/name)!=value['artifacts'][name] for name in ARTIFACTS):
        raise ValueError('Archived standalone scenario commands or logs differ')
    if mods_digest(folder/'inputs/Mods')!=value['input_mods_sha256']:
        raise ValueError('Archived standalone scenario Mods input differs')
    return dict(value,receipt=str(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action',required=True)
    execute = actions.add_parser('run')
    for option in ('host','mods','commands','output'):
        execute.add_argument('--'+option,type=Path,required=True)
    execute.add_argument('--timeout',type=int,default=30)
    actions.add_parser('report').add_argument('receipt',type=Path)
    args = parser.parse_args()
    try:
        result = (run(args.host,args.mods,args.commands,args.output,timeout=args.timeout) if args.action=='run'
                  else report(args.receipt))
    except (OSError,TypeError,ValueError) as error:
        parser.exit(2,f'{error}\n')
    print(json.dumps(result,indent=2))
    return 0 if result['status']=='passed' else 1


if __name__=='__main__':
    raise SystemExit(main())
