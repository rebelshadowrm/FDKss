"""Show eight-game coverage from audited saved tests and diagnostics."""
import argparse
import json
from pathlib import Path

from application_timing import PROFILES as APPLICATION_CLOCKS
from framework_timing import PROFILES as FRAMEWORK_CLOCKS
from game_test_inputs import digest as file_digest, file_bytes
from game_test_report import report as audit_owned
from game_test_summary import FEATURES
from live_actor_query_report import digest as valid_digest, fields, load, require
from memory_state_report import report as audit_stored
from passive_game_report import regular, report as audit_passive
from prepare_passive_game_tests import output_preflight
from run_game_tests import select_profile


FORMAT = 'fdkss.game-test-coverage'
SCOPE = 'Historical saved evidence across explicitly selected inputs.'
VIEWS = ('owned-core', 'owned-state-trace', 'passive-core', 'external-no-module')
JOB_VIEW = 'job-manager-series'
RESOURCE_RENDERER_VIEW = 'process-resources-renderer'
RESOURCE_RENDERER_COUNT = 'renderer_accounting_receipt_count'
RESOURCE_VIEWS = {
    'process-resources': 'receipt_count',
    'process-resources-window': 'os_window_receipt_count',
    'process-resources-clock': 'game_timing_receipt_count',
    RESOURCE_RENDERER_VIEW: RESOURCE_RENDERER_COUNT,
}
RENDERER_VIEWS = {
    'renderer-accounting-snapshot': 'snapshot_count',
    'renderer-accounting-series': 'series_count',
}
COVERAGE_VIEWS = (*VIEWS, JOB_VIEW, *RESOURCE_VIEWS, *RENDERER_VIEWS)
TIMING_VIEWS = ('owned-runtime', 'passive-runtime', 'external-no-module', 'external-attached')
OWNED_FEATURES = FEATURES+('background_state','passive_checks')
MAX_INPUTS = 64
MAX_FAILURES = 32
MANIFEST_FORMAT = 'fdkss.game-test-coverage-manifest'
MAX_MANIFEST_BYTES = 512 * 1024
LANES = ('owned', 'passive', 'stored')
JOB_LANE = 'job_manager'
RESOURCE_LANE = 'resources'
RENDERER_LANE = 'renderer_accounting'
RENDERER_LANES = (*LANES, JOB_LANE, RESOURCE_LANE, RENDERER_LANE)
MANIFEST_LANES = {1: LANES, 2: (*LANES, JOB_LANE), 3: (*LANES, JOB_LANE, RESOURCE_LANE),
                  4: RENDERER_LANES, 5: RENDERER_LANES}


def profiles():
    registry = json.loads(Path(__file__).with_name('game_test_profiles.json').read_text(encoding='utf8'))
    return [select_profile(row['id'],'core-lifecycle',registry)['id'] for row in registry['profiles']
            if row['verified_core_adapter']]


def timing_coverage(games, owned, passive, stored, required):
    clocks = {**dict.fromkeys(APPLICATION_CLOCKS, 'application_timing'),
              **dict.fromkeys(FRAMEWORK_CLOCKS, 'framework_timing')}
    owned_passes = [row for row in owned['runs'] if row['status'] == 'passed']
    passive_passes = [check for batch in passive['batches'] if batch['status'] == 'passed'
                      for check in batch['checks'] if check['kind'] == 'core']
    stored_passes = [row for row in stored['receipts'] if row['status'] == 'passed']
    evidence, missing = {}, {}
    for game in games:
        kind = clocks.get(game)
        if kind is None:
            evidence[game] = dict(profile=None, views=[], external_no_module_sources=[])
            continue
        startup = any(row['game'] == game and row.get('external_startup_state', {}).get('timing') == kind
                      for row in owned_passes)
        external = [row for row in stored_passes if row['game'] == game and kind in row.get('last', {})]
        no_module_sources = [source for source, seen in (
            ('owned-startup', startup), ('stored-input', any(row['attachment_observed'] is False for row in external)))
            if seen]
        views = {
            'owned-runtime': any(row['game'] == game and kind in row for row in owned_passes),
            'passive-runtime': any(row['game'] == game and row.get(kind + '_comparisons', 0) > 0 for row in passive_passes),
            'external-no-module': bool(no_module_sources),
            'external-attached': any(row['attachment_observed'] is True for row in external),
        }
        evidence[game] = dict(profile=kind, views=[view for view in TIMING_VIEWS if views[view]],
                              external_no_module_sources=no_module_sources)
        gaps = [view for view in required if not views[view]]
        if gaps:
            missing[game] = gaps
    return dict(required=list(required), games=evidence, missing_required=missing)


def summarize(games, owned, passive, stored, *, required=(), max_failures=8, include_timing=False, required_timing=(),
              job_manager=(), resources=(), renderer_accounting=()):
    coverage = {game:dict(owned_scenarios=set(),owned_evidence=set(),passive_checks=set(),external_attachment=set())
                for game in games}
    failures = []
    job_evidence = {game: dict(receipt_count=0, sample_count=0) for game in games}
    resource_evidence = {game: dict.fromkeys(RESOURCE_VIEWS.values(), 0) for game in games}
    renderer_evidence = {game: dict(snapshot_count=0, series_count=0, series_sample_count=0) for game in games}

    def failure(lane, row):
        reasons = row.get('errors') or [row.get('error') or 'Saved evidence did not pass audit']
        failures.append(dict(evidence=lane,receipt=str(row.get('receipt',''))[:1024],error=str(reasons[0])[:256]))

    for row in owned['runs']:
        if row['status']!='passed':
            failure('owned',row)
            continue
        game = coverage[row['game']]
        game['owned_scenarios'].add(row['scenario'])
        if row['state_traces']:
            game['owned_evidence'].add('state-trace')
        if row['cleanup_verified_in_receipt'] is True:
            game['owned_evidence'].add('cleanup')
        game['owned_evidence'].update(key for key in OWNED_FEATURES if key in row)
        if 'external_startup_state' in row:
            game['external_attachment'].add('absent')
    for matrix in owned['matrices']:
        if matrix['status']!='passed':
            failure('owned-matrix',matrix)
    for batch in passive['batches']:
        if batch['status']!='passed':
            failure('passive',batch)
            continue
        for check in batch['checks']:
            coverage[check['game']]['passive_checks'].add(check['kind'])
    for row in stored['receipts']:
        if row['status']!='passed':
            failure('external',row)
            continue
        attachment = 'observed' if row['attachment_observed'] else 'absent'
        coverage[row['game']]['external_attachment'].add(attachment)
    for row in job_manager:
        if row['status'] != 'passed':
            failure('job-manager', row)
            continue
        counts = job_evidence[row['game']]
        counts['receipt_count'] += 1
        counts['sample_count'] += row['sample_count']
    for row in resources:
        if row['status'] != 'passed':
            failure('process-resources', row)
            continue
        counts = resource_evidence[row['game']]
        counts['receipt_count'] += 1
        counts['os_window_receipt_count'] += 'os_window' in row
        counts['game_timing_receipt_count'] += 'game_timing' in row
        counts[RESOURCE_RENDERER_COUNT] += 'renderer_accounting' in row
    for row in renderer_accounting:
        if row['status'] != 'passed':
            failure('renderer-accounting', row)
            continue
        counts = renderer_evidence[row['game']]
        if 'sample_count' in row:
            counts['series_count'] += 1
            counts['series_sample_count'] += row['sample_count']
        else:
            counts['snapshot_count'] += 1

    gaps = {}
    for label,game in coverage.items():
        views = {
            'owned-core': 'core-lifecycle' in game['owned_scenarios'],
            'owned-state-trace': 'state-trace' in game['owned_evidence'],
            'passive-core': 'core' in game['passive_checks'],
            'external-no-module': 'absent' in game['external_attachment'],
            JOB_VIEW: bool(job_evidence[label]['receipt_count']),
        }
        views.update({view: bool(resource_evidence[label][count]) for view, count in RESOURCE_VIEWS.items()})
        views.update({view: bool(renderer_evidence[label][count]) for view, count in RENDERER_VIEWS.items()})
        missing = [key for key in required if not views[key]]
        if missing:
            gaps[label] = missing
        coverage[label] = {key:sorted(entries) for key,entries in game.items()}
    status = 'failed' if failures else 'incomplete' if gaps else 'passed'
    result = dict(format=FORMAT,version=1,status=status,scope=SCOPE,required=list(required),games=coverage,
                  missing_required=gaps,failed_receipts=failures[:max_failures],failures_omitted=max(0,len(failures)-max_failures))
    if job_manager or JOB_VIEW in required:
        result['job_manager_coverage'] = job_evidence
    if resources or any(view in RESOURCE_VIEWS for view in required):
        if RESOURCE_RENDERER_VIEW not in required and not any(row[RESOURCE_RENDERER_COUNT] for row in resource_evidence.values()):
            for row in resource_evidence.values():
                del row[RESOURCE_RENDERER_COUNT]
        result['process_resource_coverage'] = resource_evidence
    if renderer_accounting or any(view in RENDERER_VIEWS for view in required):
        result['renderer_accounting_coverage'] = renderer_evidence
    if include_timing or required_timing:
        timing = timing_coverage(games, owned, passive, stored, required_timing)
        result['timing_coverage'] = timing
        if status == 'passed' and timing['missing_required']:
            result['status'] = 'incomplete'
    return result


def audit_job_manager(paths, expected=None):
    from inspect_job_manager import report_series

    rows = []
    for path in paths:
        try:
            result = report_series(regular(path))
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
            rows.append(dict(status='failed', receipt=str(path), error=str(error)))
            continue
        if expected is not None:
            require(result['sha256'] == expected[path], 'JobManager receipt bytes differ from the pinned audit input')
        rows.append(result)
    return rows


def audit_resources(paths, expected=None):
    from game_process_resources import audit

    rows, seen = [], set()
    for path in paths:
        result = audit(path)
        if result['status'] == 'passed':
            digest = result['sha256']
            if expected is not None:
                require(digest == expected[path], 'Resource receipt bytes differ from the pinned audit input')
            if digest in seen:
                result = dict(status='failed', receipt=str(path), error='Duplicate process resource receipt')
            seen.add(digest)
        rows.append(result)
    return rows


def audit_renderer_accounting(paths, expected=None):
    from inspect_renderer_accounting import report

    rows, seen = [], set()
    for path in paths:
        try:
            result = report(path)
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
            rows.append(dict(status='failed', receipt=str(path), error=str(error)))
            continue
        digest = result['sha256']
        if expected is not None:
            require(digest == expected[path], 'Renderer accounting receipt bytes differ from the pinned audit input')
        if digest in seen:
            result = dict(status='failed', receipt=str(path), error='Duplicate renderer accounting receipt')
        seen.add(digest)
        rows.append(result)
    return rows


def collect(owned, passive, stored, *, required=(), max_failures=8, include_timing=False, required_timing=(), job_manager=(),
            job_manager_pins=None, resources=(), resource_pins=None, renderer_accounting=(), renderer_pins=None):
    if not 1 <= sum(map(len, (owned, passive, stored, job_manager, resources, renderer_accounting))) <= MAX_INPUTS:
        raise ValueError('Select 1 to 64 saved evidence paths')
    if not 0<=max_failures<=MAX_FAILURES:
        raise ValueError('The failure row limit must be 0 to 32')
    requested = tuple(dict.fromkeys(required))
    if any(view not in COVERAGE_VIEWS for view in requested):
        raise ValueError('Unknown required coverage view')
    timing_requested = tuple(dict.fromkeys(required_timing))
    if any(view not in TIMING_VIEWS for view in timing_requested):
        raise ValueError('Unknown required timing coverage view')
    owned_report = audit_owned(owned) if owned else dict(runs=[],matrices=[])
    passive_report = audit_passive(passive) if passive else dict(batches=[])
    stored_report = audit_stored(stored) if stored else dict(receipts=[])
    return summarize(profiles(), owned_report, passive_report, stored_report, required=requested, max_failures=max_failures,
                     include_timing=include_timing, required_timing=timing_requested,
                     job_manager=audit_job_manager(job_manager, job_manager_pins) if job_manager else (),
                     resources=audit_resources(resources, resource_pins) if resources else (),
                     renderer_accounting=audit_renderer_accounting(renderer_accounting, renderer_pins) if renderer_accounting else ())


def pin_receipts(selected):
    require(1 <= sum(len(paths) for paths in selected.values()) <= MAX_INPUTS, 'Select 1 to 64 saved evidence paths')
    pins, seen = {}, set()
    for lane, paths in selected.items():
        rows = []
        for path in paths:
            path = Path(path)
            require(not path.is_symlink(), 'Linked coverage input refused')
            if lane in ('owned', 'passive') and path.is_dir():
                path /= 'result.json'
            digest = file_digest(file_bytes(path))
            absolute = path.resolve()
            require(absolute not in seen, 'Duplicate coverage receipt path')
            require(len(str(absolute)) <= 4096, 'Coverage receipt path exceeds 4096 characters')
            seen.add(absolute)
            rows.append(dict(path=str(absolute), sha256=digest))
        pins[lane] = rows
    return pins


def read_manifest(path):
    value, _ = load(regular(path), limit=MAX_MANIFEST_BYTES)
    fields(value, 'format version inputs options')
    require(value['format'] == MANIFEST_FORMAT and type(value['version']) is int and value['version'] in MANIFEST_LANES,
            'Unsupported coverage manifest format')
    pins, options = value['inputs'], value['options']
    lanes = MANIFEST_LANES[value['version']]
    fields(pins, ' '.join(lanes))
    fields(options, 'required max_failures include_timing required_timing')
    require(type(options['include_timing']) is bool and type(options['max_failures']) is int and
            0 <= options['max_failures'] <= MAX_FAILURES, 'Invalid coverage manifest options')
    legacy_resources = tuple(view for view in RESOURCE_VIEWS if view != RESOURCE_RENDERER_VIEW)
    coverage_views = {1: VIEWS, 2: (*VIEWS, JOB_VIEW), 3: (*VIEWS, JOB_VIEW, *legacy_resources),
                      4: (*VIEWS, JOB_VIEW, *legacy_resources, *RENDERER_VIEWS), 5: COVERAGE_VIEWS}[value['version']]
    for key, choices in (('required', coverage_views), ('required_timing', TIMING_VIEWS)):
        views = options[key]
        require(type(views) is list and len(views) <= len(choices) and all(view in choices for view in views),
                'Invalid coverage manifest requirements')
        require(len(views) == len(set(views)), 'Duplicate coverage manifest requirements')
    for lane in lanes:
        rows = pins[lane]
        require(type(rows) is list and len(rows) <= MAX_INPUTS, 'Invalid coverage manifest receipt count')
        for row in rows:
            fields(row, 'path sha256')
            require(type(row['path']) is str and 0 < len(row['path']) <= 4096 and Path(row['path']).is_absolute() and
                    valid_digest(row['sha256']), 'Invalid coverage manifest receipt pin')
    return value


def audit_selection(selected, options, *, expected=None):
    pins = pin_receipts(selected)
    require(expected is None or pins == expected, 'Selected coverage receipts changed since the manifest was saved')
    paths = {lane: [Path(row['path']) for row in rows] for lane, rows in pins.items()}
    if JOB_LANE in pins:
        options = {**options, 'job_manager_pins': {Path(row['path']): row['sha256'] for row in pins[JOB_LANE]}}
    if RESOURCE_LANE in pins:
        options = {**options, 'resource_pins': {Path(row['path']): row['sha256'] for row in pins[RESOURCE_LANE]}}
    if RENDERER_LANE in pins:
        options = {**options, 'renderer_pins': {Path(row['path']): row['sha256'] for row in pins[RENDERER_LANE]}}
    result = collect(**paths, **options)
    require(pin_receipts(paths) == pins, 'Selected coverage receipts changed during the audit')
    return result, pins


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--owned',type=Path,action='append',default=[],help='Owned matrix.json, result.json or run directory')
    parser.add_argument('--passive',type=Path,action='append',default=[],help='Existing-session batch result.json or directory')
    parser.add_argument('--stored',type=Path,action='append',default=[],help='External stored-state trace JSON')
    parser.add_argument('--job-manager',type=Path,action='append',default=[],help='External JobManager series JSON')
    parser.add_argument('--resources',type=Path,action='append',default=[],help='Process resource receipt JSON')
    parser.add_argument('--renderer-accounting', type=Path, action='append', default=[],
                        help='Renderer accounting snapshot or series JSON')
    parser.add_argument('--require',dest='required',action='append',choices=COVERAGE_VIEWS,default=[],help='Require this view for each pinned game')
    parser.add_argument('--timing-coverage',action='store_true',help='Show audited clock methods for each supported profile')
    parser.add_argument('--require-timing',action='append',choices=TIMING_VIEWS,default=[],help='Require this clock method for each supported profile')
    parser.add_argument('--max-failures',type=int)
    manifests = parser.add_mutually_exclusive_group()
    manifests.add_argument('--save-manifest', type=Path, help='Save this audited selection and options to a new private file')
    manifests.add_argument('--manifest', type=Path, help='Reaudit a saved selection after checking its exact receipt hashes')
    args = parser.parse_args()
    try:
        version = 2 if args.job_manager or JOB_VIEW in args.required else 1
        if args.resources or any(view in RESOURCE_VIEWS for view in args.required):
            version = 3
        if args.renderer_accounting or any(view in RENDERER_VIEWS for view in args.required):
            version = 4
        if RESOURCE_RENDERER_VIEW in args.required:
            version = 5
        selected = {lane: getattr(args, lane) for lane in MANIFEST_LANES[version]}
        options = dict(required=list(dict.fromkeys(args.required)),
                       max_failures=8 if args.max_failures is None else args.max_failures,
                       include_timing=args.timing_coverage, required_timing=list(dict.fromkeys(args.require_timing)))
        if args.manifest:
            require(not any(selected.values()) and not (args.required or args.require_timing or args.timing_coverage) and
                    args.max_failures is None, 'A coverage manifest supplies its own receipts and options')
            manifest = read_manifest(args.manifest)
            paths = {lane: [Path(row['path']) for row in rows] for lane, rows in manifest['inputs'].items()}
            result, _ = audit_selection(paths, manifest['options'], expected=manifest['inputs'])
        elif args.save_manifest:
            destination = output_preflight(args.save_manifest)
            result, pins = audit_selection(selected, options)
            manifest = dict(format=MANIFEST_FORMAT, version=version, inputs=pins, options=options)
            payload = json.dumps(manifest, indent=2, allow_nan=False) + '\n'
            require(len(payload.encode('utf8')) <= MAX_MANIFEST_BYTES, 'Coverage manifest exceeds 512 KiB')
            with destination.open('x', encoding='utf8') as stream:
                stream.write(payload)
        else:
            result = collect(**selected, **options)
    except (OSError,ValueError,TypeError,KeyError,IndexError,OverflowError,RecursionError) as error:
        print(json.dumps(dict(format=FORMAT,version=1,status='refused',error=str(error)[:256])))
        return 2
    print(json.dumps(result,indent=2,allow_nan=False))
    return 0 if result['status']=='passed' else 1


if __name__=='__main__':
    raise SystemExit(main())
