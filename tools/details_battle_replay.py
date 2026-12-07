"""Replay a sealed Sky2 probe recording with the separately installed Details projector."""
import hashlib
import json
import ntpath
from pathlib import Path, PureWindowsPath
import subprocess
import sys
from tempfile import TemporaryDirectory
import uuid

from combat_observations import ADAPTER, encode, output_file, read_recording


def trace_filename(header, supplied):
    recorded = header.get("trace_name")
    if recorded is not None and supplied is not None and recorded != supplied:
        raise ValueError("Original trace filename differs from the sealed recording")
    name = recorded if recorded is not None else supplied
    if (not isinstance(name, str) or not name or name in (".", "..") or
            PureWindowsPath(name).name != name or
            any(ord(c) < 32 or c in '<>:"|?*' for c in name) or name.endswith((" ", "."))):
        raise ValueError("Expected the original portable trace filename")
    reserved = ntpath.isreserved(name) if hasattr(ntpath, "isreserved") else PureWindowsPath(name).is_reserved()
    if reserved:
        raise ValueError("Expected the original portable trace filename")
    return name


def stage_projector(peer, destination):
    register = json.loads(Path(__file__).with_name("peer_resources.json").read_bytes())
    pins = register["Sora2-Details"]["battle_projector_lf_sha256"]
    destination.mkdir()
    for filename, expected in pins.items():
        data = (peer / "tools" / filename).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Unrecognized Details projector source: " + filename)
        (destination / filename).write_bytes(data)
    return pins


def write_battle_replay(encounters, name, output):
    battles = []
    count = sum(1 for _ in encounters.iterdir())
    # A changed/missing identity must not silently reorder the peer's numbered encounters.
    with output_file(output) as replay:
        replay.write(b"[\n")
        for index in range(1, count + 1):
            identity = "live-" + uuid.uuid5(uuid.NAMESPACE_URL, f"sora2-details:{name}:{index}").hex
            filename = hashlib.sha256(identity.encode()).hexdigest().upper() + ".json"
            data = (encounters / filename).read_bytes()
            battle = json.loads(data)
            if battle["id"] != identity:
                raise ValueError("Details encounter filename and identity differ")
            battles.append(dict(file=filename, id=identity, events=len(battle["events"]),
                                sha256=hashlib.sha256(data).hexdigest()))
            if index > 1:
                replay.write(b",\n")
            replay.write(data)
        replay.write(b"]\n")
    return battles


def export_battles(source, output, peer, trace_name=None):
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent) as temporary:
        work = Path(temporary).resolve()
        traces = work / "input"
        traces.mkdir()
        digest = hashlib.sha256()
        with source.open("rb") as stream:
            header, rows = read_recording(stream)
            if header["adapter"] != ADAPTER:
                raise ValueError("Details battle projection requires a sealed Sky2 probe recording")
            name = trace_filename(header, trace_name)
            trace = traces / name
            with trace.open("xb") as restored:
                for raw in rows:
                    line = encode(raw)
                    digest.update(line)
                    restored.write(line)
        programs = work / "programs"
        pins = stage_projector(peer, programs)
        encounters = work / "encounters"
        encounters.mkdir()
        # Give the projector only its checked local modules and Python's standard library.
        bootstrap = ("import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); "
                     "sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name='__main__')")
        subprocess.run([sys.executable, "-I", "-S", "-B", "-c", bootstrap, str(programs),
                        str(programs / "live_capture_bridge.py"), str(trace), "--store-dir", str(encounters)],
                       cwd=work, check=True, stdout=subprocess.PIPE)
        battles = write_battle_replay(encounters, name, output)
    return dict(game=header["game"], build_sha256=header["build_sha256"], session=header["session"],
                trace_name=name, replayed_trace_sha256=digest.hexdigest(), projector_lf_sha256=pins,
                encounters=battles)
