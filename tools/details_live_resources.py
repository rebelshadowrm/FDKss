"""Stream Sky2 player samples or original resource setters to a local Details protocol 2 receiver."""
import argparse
from contextlib import contextmanager
import ctypes
import json
import re
import secrets
import sys
import time

from combat_observations import JOURNAL, PLAYER_JOURNAL, SKY2, encode, player_values, validate_setter_row
from details_resource_replay import (details_time, message, observation_hello, observation_identity,
                                     player_actor, player_changes, setter_actors, setter_effect, setter_gap, window_start)


MOD = "PlayerResourceJournal"
DEFAULT_PIPE = "sora2-details-capture-v1"


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_sample(row, sequence, scope, present):
    check(isinstance(row,dict) and row.get("kind")=="sample" and type(row.get("sequence")) is int and
          row["sequence"]==sequence and type(row.get("at_unix")) is int and "state" in row,
          "Player journal sequence or timestamp differs")
    details_time(row["at_unix"])
    return player_values(row,scope,present)


class PlayerWindow:
    def __init__(self, send, session):
        self.send, self.session = send, session
        self.window_id, self.previous, self.scope = None, None, None
        self.windows = self.total_events = self.lost = 0

    def close(self):
        if self.window_id is not None:
            self.send(message("observation-stop",encounterId=self.window_id))
            self.window_id = None
            self.previous = None

    def gap(self, reason):
        self.send(message("gap",encounterId=self.window_id,reason=reason))

    def accept(self, row, missed=0):
        loss = None
        if missed:
            self.lost += missed
            loss = f"Missing player samples {row['sequence']-missed} through {row['sequence']-1}."
            if self.window_id is not None:
                self.gap(loss)
                loss = None
            self.close()
        scope = row.get("scope")
        if scope is not None and scope != self.scope:
            self.close()
        if self.window_id is None:
            self.windows += 1
            self.window_id = f"fdkss-player-{self.session}-{self.windows}"
            self.scope, self.sequence = scope, 0
            actors = [] if scope is None else [player_actor(scope)]
            label = "Player resource samples" if scope is None else f"Player resource samples (scope {scope})"
            identity = observation_identity("sky2", SKY2, PLAYER_JOURNAL, self.session)
            self.send(window_start(self.window_id,label,details_time(row["at_unix"]),actors,identity))
        if loss is not None:
            self.gap(loss)
        if row["state"] != "present":
            self.gap(f"Player resource sample {row['sequence']}: {row['state']}.")
        for event in player_changes(self.previous,row,self.sequence):
            self.send(message("effect",encounterId=self.window_id,effect=event))
            self.sequence = event["sequence"]
            self.total_events += 1
        self.previous = row


def open_cursor(query, verify, journal):
    verify()
    nonce = secrets.token_hex(16)
    opened = query(f'return open_{journal}_journal("{nonce}")')
    epoch, cursor = opened["epoch"], opened["sequence"]
    check(type(opened["version"]) is int and opened["version"] == 1 and opened["build"].lower() == SKY2 and
          isinstance(epoch, str) and re.fullmatch("[0-9a-f]{32}", epoch) and type(cursor) is int and cursor >= 0,
          "Invalid live journal identity or cursor")
    verify()
    return opened


def drain(query, verify, journal, opened, capacity, page_size, key, accept, duration, stop):
    epoch, cursor = opened["epoch"], opened["sequence"]
    started = checked_at = time.monotonic()
    end_sequence = None
    while True:
        ending = (duration is not None and time.monotonic() - started >= duration) or (stop and stop())
        page = query(f'return read_{journal}_journal("{epoch}",{cursor})')
        latest, missed, rows = page["latest"], page["missed"], page[key]
        check(type(page["version"]) is int and page["version"] == 1 and page["epoch"] == epoch and
              type(page["after"]) is int and page["after"] == cursor and type(latest) is int and latest >= cursor and
              type(missed) is int and missed == max(0, latest - cursor - capacity) and
              isinstance(rows, list) and len(rows) == min(page_size, latest - cursor - missed),
              "Invalid live journal page")
        if rows or time.monotonic() - checked_at >= 2:
            verify()
            checked_at = time.monotonic()
        if end_sequence is None and ending:
            end_sequence = latest
        if end_sequence is not None:
            missed = min(missed, end_sequence - cursor)
            rows = rows[:end_sequence - cursor - missed]
        accept(cursor, missed, rows)
        cursor += missed + len(rows)
        if cursor == end_sequence:
            verify()
            return cursor
        if cursor == latest:
            time.sleep(.10)


def consume(query, verify, send, session, *, duration=None, ready=None, stop=None):
    """Read one Lua instance. A failure leaves any open observation window interrupted."""
    opened = open_cursor(query, verify, "player")
    cursor, last = opened["sequence"], opened["last"]
    check((last is None) == (cursor == 0), "Invalid live player sample")
    scope = check_sample(last, cursor, None, False) if last is not None else None
    present = scope is not None
    send(observation_hello("Game", SKY2))
    window = PlayerWindow(send, session)
    if last is not None:
        window.accept(last)
    if ready:
        ready()

    def accept(after, missed, rows):
        nonlocal scope, present
        if missed:
            scope, present = None, False
        for index, row in enumerate(rows, after + missed + 1):
            scope = check_sample(row, index, scope, present)
            present = row["state"] == "present"
        for index, row in enumerate(rows):
            window.accept(row, missed if index == 0 else 0)
        if missed and not rows:
            window.lost += missed
            window.gap(f"Missing player samples {after + 1} through {after + missed}.")

    cursor = drain(query, verify, "player", opened, 64, 24, "samples", accept, duration, stop)
    window.close()
    return dict(session=session, epoch=opened["epoch"], last_sequence=cursor, windows=window.windows,
                events=window.total_events, missed=window.lost)


def setter_coverage(info):
    keys = ("inactive", "foreign", "nested", "native", "unselected", "contract", "unreadable", "invalid")
    check(isinstance(info, dict) and info.get("hooked") is True and type(info.get("owner_thread")) is int and
          info["owner_thread"] > 0 and isinstance(info.get("bypassed"), dict) and set(info["bypassed"]) == set(keys),
          "Invalid live setter hook coverage")
    counts = {key: info[key] for key in ("calls", "observed", "copy_errors")}
    counts.update(info["bypassed"])
    check(all(type(v) is int and v >= 0 for v in counts.values()), "Invalid live setter hook counter")
    return counts


def consume_setters(query, verify, send, session, *, duration=None, ready=None, stop=None):
    opened = open_cursor(query, verify, "setter")
    check(type(opened["at_unix"]) is int, "Invalid live setter start time")
    first = setter_coverage(opened["coverage"])
    window_id = "fdkss-setter-" + session
    identity = observation_identity("sky2", SKY2, JOURNAL, session)
    opening = window_start(window_id, "Resource setters", details_time(opened["at_unix"]), setter_actors(True), identity)
    send(observation_hello("Game", SKY2))
    send(opening)
    if ready:
        ready()
    events = lost = 0

    def accept(after, missed, rows):
        nonlocal events, lost
        effects = []
        for sequence, row in enumerate(rows, after + missed + 1):
            validate_setter_row(row, sequence)
            effects.append(setter_effect(row))
        if missed:
            reason = setter_gap(dict(after_sequence=after, count=missed))
            send(message("gap", encounterId=window_id, reason=reason))
            lost += missed
        for effect in effects:
            send(message("effect", encounterId=window_id, effect=effect))
            events += 1

    cursor = drain(query, verify, "setter", opened, 128, 8, "entries", accept, duration, stop)
    final = query(f'return read_setter_coverage("{opened["epoch"]}")')
    last = setter_coverage(final)
    check(final["owner_thread"] == opened["coverage"]["owner_thread"] and
          all(last[k] >= v for k, v in first.items()), "Setter hook counters or owner changed")
    verify()
    send(message("observation-stop", encounterId=window_id))
    return dict(session=session, epoch=opened["epoch"], first_cursor=opened["sequence"], last_sequence=cursor,
                windows=1, events=events, missed=lost, hook_before=opened["coverage"], hook_after=final)


@contextmanager
def local_receiver(name):
    from console import close, open_pipe, transfer, wait_pipe, write
    check(isinstance(name,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,96}",name), "Expected a local capture pipe name")
    path = "\\\\.\\pipe\\"+name
    if not wait_pipe(path,2000):
        raise ctypes.WinError(ctypes.get_last_error())
    handle = open_pipe(path,0x40000000,0,None,3,0x40000000,None)
    if handle==ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    def send(packet):
        data = encode(packet)
        sent = transfer(handle,write,ctypes.create_string_buffer(data),len(data),2000)
        check(sent==len(data),"Incomplete capture pipe write")
    try:
        yield send
    finally:
        close(handle)


def follow(pid, creation_filetime, stage_sha, pipe=DEFAULT_PIPE, *, source="player", duration=None, ready=None, stop=None):
    from console import execute
    from game_process_resources import check_identity
    from run_game_tests import select_profile
    from runtime_status import process_identity
    check(type(pid) is int and pid>0 and type(creation_filetime) is int and creation_filetime>0 and
          re.fullmatch("[0-9a-f]{64}",stage_sha), "Expected process ID, creation FILETIME and candidate SHA-256")
    check(duration is None or 0<duration<=86400,"Duration must be in (0,86400] seconds")
    check(source in ("player", "setter"), "Unknown live resource source")
    mod = MOD if source == "player" else "ResourceJournal"
    consume_window = consume if source == "player" else consume_setters
    profile = select_profile("sky2","core-lifecycle")
    identity = process_identity(pid,profile)
    check_identity(identity,profile,pid,creation_filetime)
    check(len(identity["modules"])==1 and identity["modules"][0]["disk_sha256"]==stage_sha,"Unexpected FDKss stage")
    def verify():
        check(process_identity(pid,profile)==identity,"Live Sky2 process or loaded stage changed")
    def query(code):
        return json.loads(execute(pid,mod,code,1500))
    session = str(creation_filetime)+"-"+secrets.token_hex(12)
    with local_receiver(pipe) as send:
        result = consume_window(query,verify,send,session,duration=duration,ready=ready,stop=stop)
    return dict(identity=identity,**result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid",required=True,type=int)
    parser.add_argument("--creation-filetime",required=True,type=int)
    parser.add_argument("--stage-sha256",required=True)
    parser.add_argument("--source", choices=("player", "setter"), default="player")
    parser.add_argument("--pipe",default=DEFAULT_PIPE)
    parser.add_argument("--seconds",type=float)
    args = parser.parse_args()
    if sys.platform!="win32":
        parser.error("Live resource capture requires Windows")
    try:
        print(json.dumps(follow(args.pid,args.creation_filetime,args.stage_sha256,args.pipe,source=args.source,duration=args.seconds)))
    except KeyboardInterrupt:
        parser.exit(130,"Resource capture interrupted\n")
    except (OSError,ValueError,RuntimeError,KeyError,TimeoutError) as error:
        parser.exit(1,str(error)+"\n")


if __name__=="__main__":
    main()
