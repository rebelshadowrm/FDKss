"""Offline-only driver for a pinned copy of the actual Details bridge."""
import json
from pathlib import Path
import sys

programs, trace, table, store, starts = map(Path, sys.argv[1:])
sys.path.insert(0, str(programs))
from live_capture_bridge import LiveBridge

store.mkdir()
bridge = LiveBridge(store, trace.name, table_rows=json.loads(table.read_bytes()))
snapshots = []
for line in trace.read_text(encoding='utf-8').splitlines():
    record = json.loads(line)
    bridge.handle(record)
    if record.get('name') == 'BattleInit':
        snapshots.append(json.loads(json.dumps(bridge.current)))
starts.write_text(json.dumps(snapshots), encoding='utf-8')
