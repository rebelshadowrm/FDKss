"""Summarize selected Windows minidump metadata from one saved file."""

import argparse
import hashlib
import json
import ntpath
import os
from pathlib import Path
import stat
import struct


HEADER = struct.Struct('<4s5IQ')
DIRECTORY = struct.Struct('<III')
MODULE = struct.Struct('<Q4I52x4I16x')
EXCEPTION = struct.Struct('<I4xIIQQI4x15QII')
UINT32 = struct.Struct('<I')
MODULE_LIST_STREAM = 4
EXCEPTION_STREAM = 6
MINIDUMP_VERSION = 42899
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_STREAMS = 4096
MAX_MODULES = 4096
MAX_NAME_BYTES = 4096
MAX_REPORTED_MODULES = 16


class DumpError(ValueError):
    """The requested metadata cannot be read safely from this dump."""


def extent(data, offset, size, label):
    if offset > len(data) or size > len(data) - offset:
        raise DumpError(f'{label} extends beyond the dump')
    return offset, offset + size


def overlaps(first, second):
    return first[0] < second[1] and second[0] < first[1]


def streams(data):
    extent(data, 0, HEADER.size, 'Header')
    signature, version, count, offset, _, timestamp, flags = HEADER.unpack_from(data)
    if signature != b'MDMP' or version & 0xffff != MINIDUMP_VERSION:
        raise DumpError('Unsupported minidump signature or version')
    if count > MAX_STREAMS or (count and offset < HEADER.size):
        raise DumpError('Invalid stream directory placement or count')
    directory = extent(data, offset, count * DIRECTORY.size, 'Stream directory')
    reserved = [(0, HEADER.size), directory] if count else [(0, HEADER.size)]
    selected = {}
    for index in range(count):
        kind, size, rva = DIRECTORY.unpack_from(data, offset + index * DIRECTORY.size)
        if kind not in (MODULE_LIST_STREAM, EXCEPTION_STREAM):
            continue
        region = extent(data, rva, size, 'Selected stream')
        if not size or kind in selected or any(overlaps(region, other) for other in reserved):
            raise DumpError('Empty, duplicate or overlapping selected stream')
        selected[kind] = region
        reserved.append(region)
    return selected, reserved, timestamp, flags


def referenced_extent(data, offset, size, reserved, label):
    region = extent(data, offset, size, label)
    if any(overlaps(region, other) for other in reserved):
        raise DumpError(f'{label} overlaps header, directory or selected stream')
    return region


def module_name(data, offset, reserved):
    referenced_extent(data, offset, UINT32.size, reserved, 'Module name length')
    size = UINT32.unpack_from(data, offset)[0]
    if not 0 < size <= MAX_NAME_BYTES or size % 2:
        raise DumpError('Invalid UTF-16 module name length')
    _, end = referenced_extent(data, offset, UINT32.size + size, reserved, 'Module name')
    try:
        name = data[offset + UINT32.size:end].decode('utf-16-le')
    except UnicodeDecodeError as error:
        raise DumpError('Invalid UTF-16 module name') from error
    if '\0' in name:
        raise DumpError('Embedded NUL in module name')
    basename = ntpath.basename(name)
    if not basename or basename in ('.', '..'):
        raise DumpError('Missing module basename')
    return basename


def read_modules(data, region, reserved):
    start, end = region
    if end - start < UINT32.size:
        raise DumpError('Truncated module list header')
    count = UINT32.unpack_from(data, start)[0]
    if count > MAX_MODULES or start + UINT32.size + count * MODULE.size != end:
        raise DumpError('Invalid module list count or size')
    modules = []
    for index in range(count):
        offset = start + UINT32.size + index * MODULE.size
        base, size, checksum, timestamp, name_rva, cv_size, cv_rva, misc_size, misc_rva = MODULE.unpack_from(data, offset)
        if not size or base + size > 1 << 64:
            raise DumpError('Invalid module image interval')
        if cv_size:
            referenced_extent(data, cv_rva, cv_size, reserved, 'CodeView record')
        if misc_size:
            referenced_extent(data, misc_rva, misc_size, reserved, 'Module miscellaneous record')
        modules.append(dict(name=module_name(data, name_rva, reserved), image_base=base,
                            image_bytes=size, timestamp=timestamp, checksum=checksum))
    return modules


def access_details(code, parameters):
    if code not in (0xc0000005, 0xc0000006):
        return None
    required = 2 if code == 0xc0000005 else 3
    if len(parameters) < required:
        raise DumpError('Incomplete access exception parameters')
    operation, address = parameters[:2]
    result = dict(operation={0: 'read', 1: 'write', 8: 'execute'}.get(operation, 'unknown'),
                  operation_code=hex(operation), target_address=hex(address))
    if code == 0xc0000006:
        result['underlying_status'] = hex(parameters[2] & 0xffffffff)
    return result


def read_exception(data, region, reserved):
    start, end = region
    if end - start != EXCEPTION.size:
        raise DumpError('Invalid exception stream size')
    thread, code, flags, _, address, count, *rest = EXCEPTION.unpack_from(data, start)
    if count > 15:
        raise DumpError('Too many exception parameters')
    context_size, context_rva = rest[-2:]
    if context_size:
        referenced_extent(data, context_rva, context_size, reserved, 'Thread context')
    parameters = rest[:count]
    return dict(thread_id=thread, code=hex(code), flags=hex(flags), address=hex(address),
                parameters=[hex(word) for word in parameters], access=access_details(code, parameters))


def module_metadata(module):
    return dict(module, image_base=hex(module['image_base']), checksum=hex(module['checksum']))


def fault_location(exception, modules):
    if exception is None or modules is None:
        return dict(status='unavailable', module=None, rva=None, matches=None)
    address = int(exception['address'], 16)
    matches = [module for module in modules if module['image_base'] <= address <
               module['image_base'] + module['image_bytes']]
    if len(matches) == 1:
        module = matches[0]
        return dict(status='mapped', module=module_metadata(module),
                    rva=hex(address - module['image_base']), matches=1)
    return dict(status='ambiguous' if matches else 'unmapped', module=None, rva=None, matches=len(matches))


def summarize(data):
    if len(data) > MAX_FILE_BYTES:
        raise DumpError('Dump exceeds 128 MiB')
    selected, reserved, timestamp, flags = streams(data)
    exception_region = selected.get(EXCEPTION_STREAM)
    module_region = selected.get(MODULE_LIST_STREAM)
    exception = read_exception(data, exception_region, reserved) if exception_region else None
    modules = read_modules(data, module_region, reserved) if module_region else None
    fdkss = None
    if modules is not None:
        matches = [module for module in modules if module['name'].casefold() == 'fdkss.dll']
        reported = matches[:MAX_REPORTED_MODULES]
        fdkss = dict(count=len(matches), omitted=len(matches) - len(reported),
                     modules=[module_metadata(module) for module in reported])
    return dict(format='fdkss.minidump-summary', version=1, status='summarized',
                bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), timestamp=timestamp,
                dump_flags=hex(flags), exception=exception, fault_location=fault_location(exception, modules),
                recorded_module_count=None if modules is None else len(modules), recorded_fdkss=fdkss)


def read_file(path):
    initial = path.stat()
    if not stat.S_ISREG(initial.st_mode) or not HEADER.size <= initial.st_size <= MAX_FILE_BYTES:
        raise DumpError('Expected a regular minidump file between 32 bytes and 128 MiB')
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if not os.path.samestat(initial, opened) or opened.st_size != initial.st_size:
            raise DumpError('Dump changed while opening')
        data = stream.read(opened.st_size + 1)
        after = os.fstat(stream.fileno())
        if len(data) != opened.st_size or after.st_size != opened.st_size or after.st_mtime_ns != opened.st_mtime_ns:
            raise DumpError('Dump changed while reading')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dump', type=Path, help='Explicit path to a saved Windows minidump')
    args = parser.parse_args()
    try:
        result = summarize(read_file(args.dump))
    except DumpError as error:
        print(json.dumps(dict(status='refused', reason=str(error))))
        return 2
    except OSError:
        print(json.dumps(dict(status='refused', reason='Could not read the selected dump file')))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
