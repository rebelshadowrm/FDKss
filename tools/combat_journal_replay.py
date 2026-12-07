"""Verify the complete seal and observations in a CombatObservation replay."""
from collections import Counter, deque
import hashlib

from combat_observation_log import (
    JOURNAL_REPLAY_FORMAT, MAX_BYTES, checked_records, decode_log_json, integer, object_fields, stream_name,
    validate_header,
)


FOOTER_FIELDS = {'records', 'sha256', 'open_window_id'}


def replay_line(stream):
    raw = stream.readline(MAX_BYTES + 1)
    if raw and (len(raw) > MAX_BYTES or not raw.endswith(b'\n')):
        raise ValueError('Incomplete or oversized combat journal replay line')
    return raw


def verify_journal_replay(source, *, observe=None, on_header=None):
    with source.open('rb') as stream:
        raw = replay_line(stream)
        header = decode_log_json(raw) if raw else None
        validate_header(header, JOURNAL_REPLAY_FORMAT, {'journal_number'})
        if not integer(header['journal_number']):
            raise ValueError('Combat journal replay number must be positive')
        if on_header is not None:
            on_header(header)
        digest = hashlib.sha256(raw)
        footer = None

        def records():
            nonlocal footer
            while line := replay_line(stream):
                row = decode_log_json(line)
                if object_fields(row, FOOTER_FIELDS):
                    footer = row
                    return
                digest.update(line)
                yield row

        windows = deque(maxlen=1)
        counts = Counter()
        for row in checked_records(records(), 0, header['sources'], windows):
            counts[stream_name(row, header['sources'])] += 1
            if observe is not None:
                observe(row)
        total = sum(counts.values())
        open_window = windows[-1]['window_id'] if windows and windows[-1]['closing'] == 'capture_stopped' else None
        if footer is None or stream.read(1):
            raise ValueError('Expected one final combat journal replay footer')
        if (not integer(footer['records'], total, total) or footer['sha256'] != digest.hexdigest() or
                footer['open_window_id'] != open_window or
                (open_window is not None and not integer(footer['open_window_id']))):
            raise ValueError('Combat journal replay seal disagrees with its records')
        return dict(journal_number=header['journal_number'], sources=header['sources'],
                    build_sha256=header.get('build_sha256'), records=total, streams=dict(counts),
                    open_window_id=open_window, sha256=digest.hexdigest())
