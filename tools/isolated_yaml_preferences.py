"""Prepare a quiet windowed copy of a supported game's YAML preferences."""
import hashlib
from pathlib import Path
import re
import shutil
import struct

from game_test_saves import directory_identity
from run_sky2_integration import digest, inventory, tree_digest


SETTINGS = 'settings.yaml'
MAX_BYTES = 64 * 1024
TUNING = {
    'General': {'keep_cursor_in_window': 'false'},
    'Display': {'window_mode': 'Windowed', 'fps_limit': '30', 'hdr': 'false'},
    'Audio': {'bgm_volume': '0', 'se_volume': '0', 'voice_volume': '0', 'movie_volume': '0', 'mute_while_inactive': 'true'},
}
HEADER = re.compile(r'([A-Za-z][A-Za-z0-9_]*):(.*)')
KEY = re.compile(r'  ([a-z][a-z0-9_]*):(.*)')
SCALAR = re.compile(r'([ \t]+)([A-Za-z0-9]+)([ \t]*(?:#[^\r\n]*)?)')
EMPTY = re.compile(r'[ \t]*(?:#[^\r\n]*)?')
DAYBREAK1 = '089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a'
DAYBREAK1_FIELDS = {
    'keep_cursor_in_window': (0xe9,'B',0), 'window_mode': (0x2d4,'I',2), 'fps_limit': (0x34c,'I',30),
    'hdr': (0x379,'B',0), 'bgm_volume': (0x55c,'I',0), 'se_volume': (0x574,'I',0),
    'voice_volume': (0x58c,'I',0), 'movie_volume': (0x5bc,'I',0), 'mute_while_inactive': (0x5d1,'B',1),
}
DAYBREAK1_BODIES = (
    (0x4d7ad0,100,'39710058e1aac77fe83a7aee9334cbc3f6d9a2460dd8ca4f8a006b5cc5d21ecc'),
    (0x4dd540,11711,'4f5283de408e38ac7247634f9b025db750454aa1db9bc4cae6c61e50dc96b4c1'),
)


def quiet_settings(raw, *, coop_off=False, environment_volume=False):
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_BYTES:
        raise ValueError('Expected bounded game YAML settings bytes')
    codec = 'utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8'
    text = raw.decode(codec)
    if '\x00' in text or any(ch in text for ch in '\x0b\x0c\x85\u2028\u2029'):
        raise ValueError('Invalid game YAML line encoding')
    lines, seen, sections = [],set(),set()
    tuning = dict(TUNING,Coop={'coop_enable': 'false'}) if coop_off else TUNING
    if environment_volume:
        tuning = dict(tuning, Audio=dict(TUNING['Audio'], env_volume='0'))
    audio_header = None
    section = None
    for line in text.splitlines(keepends=True):
        body = line.rstrip('\r\n')
        ending = line[len(body):]
        if '\t' in body[:len(body)-len(body.lstrip(' \t'))]:
            raise ValueError('Game settings indentation must use spaces')
        header = HEADER.fullmatch(body)
        if header:
            section = header[1]
            if section in tuning and (section in sections or EMPTY.fullmatch(header[2]) is None):
                raise ValueError(f'Unexpected duplicate or inline game settings section {section}')
            sections.add(section)
            if section == 'Audio':
                audio_header = len(lines)+1, ending
        elif section in tuning and (key := KEY.fullmatch(body)):
            if key[1] in tuning[section]:
                pair = section,key[1]
                scalar = SCALAR.fullmatch(key[2])
                if pair in seen or scalar is None:
                    raise ValueError(f'Unexpected duplicate or non-scalar game setting {section}.{key[1]}')
                replacement = tuning[section][key[1]]
                old = scalar[2]
                if key[1]=='window_mode':
                    valid = old in ('Windowed','Borderless','Fullscreen')
                elif replacement.isdigit():
                    valid = old.isascii() and old.isdigit() and len(old)<=4
                else:
                    valid = old in ('true','false')
                if not valid:
                    raise ValueError(f'Unexpected game setting value format for {section}.{key[1]}')
                seen.add(pair)
                line = f'  {key[1]}:{scalar[1]}{replacement}{scalar[3]}{ending}'
        elif section in tuning and body.startswith('  ') and not body.startswith('    ') and EMPTY.fullmatch(body) is None:
            raise ValueError(f'Unsupported game setting syntax in {section}')
        elif body and not body[0].isspace() and EMPTY.fullmatch(body) is None:
            raise ValueError('Unsupported top-level game settings syntax')
        lines.append(line)
    if environment_volume and audio_header and ('Audio','env_volume') not in seen:
        index, ending = audio_header
        lines.insert(index, '  env_volume: 0'+ending)
        seen.add(('Audio','env_volume'))
    if seen != {(group,key) for group,values in tuning.items() for key in values}:
        raise ValueError('The quiet windowed preset requires every selected scalar')
    return ''.join(lines).encode(codec)


def quiet_template(*, environment_volume=False):
    raw = ''.join(f'{group}:\n'+''.join(f'  {key}: {value}\n' for key,value in fields.items())
                  for group,fields in TUNING.items()).encode('ascii')
    return quiet_settings(raw, environment_volume=True) if environment_volume else raw


def prepare_copy(source, destination, *, coop_off=False, allow_missing=False, environment_volume=False):
    source = Path(source).absolute()
    destination = Path(destination).absolute()
    source_id = directory_identity(source)
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('Preference copy requires separate directories')
    before = inventory(source)
    original = source/SETTINGS
    original_hash = before.get(SETTINGS)
    if original_hash is None and allow_missing and not coop_off:
        raw = None
        transformed = quiet_template(environment_volume=environment_volume)
    else:
        with original.open('rb') as file:
            raw = file.read(MAX_BYTES+1)
        transformed = quiet_settings(raw,coop_off=coop_off,environment_volume=environment_volume)
    shutil.copytree(source,destination)
    copied = destination/SETTINGS
    if (directory_identity(source) != source_id or inventory(source) != before or
            inventory(destination) != before):
        raise ValueError('Game preferences changed during fixture copy')
    if raw is None:
        with copied.open('xb') as file:
            file.write(transformed)
    else:
        with copied.open('rb') as file:
            if file.read(MAX_BYTES+1) != raw:
                raise ValueError('Game settings changed during fixture copy')
        copied.write_bytes(transformed)
    return dict(settings_sha256_before=original_hash,copied_settings_sha256=digest(copied),
                preferences_sha256_before=tree_digest(before),
                preference_files=len(before))


def check_daybreak1_settings(values):
    if not isinstance(values,dict) or set(values)!=set(DAYBREAK1_FIELDS) or any(
        type(values[key]) is not int or values[key]!=expected for key,(_,_,expected) in DAYBREAK1_FIELDS.items()
    ):
        raise ValueError('Owned Daybreak I settings differ from the quiet windowed preset')


def capture_daybreak1_settings(process,profile):
    if (profile['executable'],profile['sha256'])!=('kuro.exe',DAYBREAK1):
        raise ValueError('Daybreak I settings require the exact build')
    base = process.base
    for rva,size,expected in DAYBREAK1_BODIES:
        fingerprint = hashlib.sha256()
        for at in range(0,size,4096):
            fingerprint.update(process.read(base+rva+at,min(4096,size-at)))
        if fingerprint.hexdigest()!=expected:
            raise ValueError('Daybreak I settings getter or serializer body differs')
    slot = base+0x88a540
    root = process.pointer(slot)
    if not 0x10000<=root<=0x7fffffffffff-0x5d2 or root%8:
        raise ValueError('Invalid Daybreak I settings root')

    def read():
        raw = process.read(root+0xe9,0x5d2-0xe9)
        return {key:struct.unpack_from('<'+width,raw,offset-0xe9)[0]
                for key,(offset,width,_) in DAYBREAK1_FIELDS.items()}

    first = read()
    if process.pointer(slot)!=root or read()!=first or process.pointer(slot)!=root:
        raise ValueError('Owned Daybreak I settings changed during observation')
    check_daybreak1_settings(first)
    return first
