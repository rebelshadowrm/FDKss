"""Opt-in synthetic boundary logs through actual Details bridge/replay/meter sources.

Set FDKSS_DETAILS_ROOT to the separate Details checkout and optionally set a new
FDKSS_DETAILS_METER_WORKSPACE to preserve all inputs, source hashes and outputs.
No game, capture source, native code or input automation is used.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from details_battle_replay import stage_projector, write_battle_replay


def hit(name, **values):
    return dict(kind='hit', name=name, at='2026-12-02T00:00:00+00:00', tid=1, **values)


def enemy(index):
    row = dict(name=('Synthetic Wolf', 'Synthetic Moth')[index], unitId=f'mon-synthetic-{index}',
               level=54+index, expBase=301+index, expGrowth=0.0, ep=1000,
               defBase=361, defGrowth=0.0, adfBase=321, adfGrowth=0.0, movBase=6, movGrowth=0.0)
    raw = bytearray(0x2a0)
    for offset, value in ((0,60050+index),(4,54+index),(8,301+index),(0x18,1000),
                          (0x28,361),(0x30,321),(0x40,6)):
        struct.pack_into('<I', raw, offset, value)
    return row, raw.hex()


def damage(amount, index=0, incoming=False):
    _, status = enemy(index)
    pointer, actor_id = hex(0x22+index), 60050+index
    source, target = (pointer, '0x11') if incoming else ('0x11', pointer)
    source_id, target_id = (actor_id,5) if incoming else (5,actor_id)
    return [hit('AttackEffectCall', source_status_ptr=source, target_status_ptr=target,
                source_actor_id=source_id, target_actor_id=target_id, candidate_resolved_amount=amount,
                candidate_result_flags=0x42000,
                identity_snapshots=[dict(role='source' if incoming else 'target',status_ptr=pointer,status_2a0=status)]),
            hit('HpSet', status_ptr=target, status_actor_id=target_id,
                hp_before=100, hp_max=100, requested_hp=100-amount)]


def healing(amount):
    return hit('HpSet', status_ptr='0x11', status_actor_id=5, hp_before=50, hp_max=100, requested_hp=50+amount)


class DetailsMeterResetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        peer = os.environ.get('FDKSS_DETAILS_ROOT')
        if not peer:
            raise unittest.SkipTest('Explicit FDKSS_DETAILS_ROOT required for external consumer integration')
        supplied = os.environ.get('FDKSS_DETAILS_METER_WORKSPACE')
        if supplied:
            cls.work = Path(supplied).resolve()
            cls.work.mkdir(parents=True, exist_ok=False)
        else:
            cls.temporary = tempfile.TemporaryDirectory()
            cls.addClassCleanup(cls.temporary.cleanup)
            cls.work = Path(cls.temporary.name)
        peer = Path(peer)
        cls.programs = cls.work / 'projector'
        pins = stage_projector(peer, cls.programs)
        core = cls.work / 'consumer'
        core.mkdir()
        hashes = {}
        for name in ('CombatModels.cs', 'EncounterReplay.cs', 'EncounterProjection.cs'):
            raw = (peer / 'src/Sora2.Details.Core' / name).read_bytes()
            (core / name).write_bytes(raw)
            hashes[name] = hashlib.sha256(raw).hexdigest()
        shutil.copyfile(peer / 'LICENSE', core / 'LICENSE')
        shutil.copyfile(ROOT / 'tests/details_meter_reset/Program.cs', core / 'Program.cs')
        (core / 'MeterChecks.csproj').write_text('''<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
<OutputType>Exe</OutputType><TargetFramework>net9.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings>
<Nullable>enable</Nullable></PropertyGroup></Project>''', encoding='utf-8')
        (cls.work / 'sources.json').write_text(json.dumps(dict(synthetic_only=True, peer=str(peer),
            projector_lf_sha256=pins, consumer_sha256=hashes), indent=2), encoding='utf-8')
        result = subprocess.run(['dotnet','build',str(core/'MeterChecks.csproj'),'-c','Release','--nologo',
                                 '--ignore-failed-sources','-v:q'], capture_output=True, text=True, timeout=120)
        (cls.work / 'build.log').write_text(result.stdout+result.stderr, encoding='utf-8')
        if result.returncode:
            raise AssertionError(result.stdout+result.stderr)
        cls.consumer = core / 'bin/Release/net9.0/MeterChecks.dll'

    def replay(self, name, records):
        case = self.work / name
        case.mkdir()
        trace = case / ('synthetic-' + name + '.jsonl')
        trace.write_text(''.join(json.dumps(row)+'\n' for row in records), encoding='utf-8')
        table = case / 'synthetic-enemy-annotations.json'
        table.write_text(json.dumps([enemy(index)[0] for index in range(2)]), encoding='utf-8')
        store, starts = case / 'encounters', case / 'starts.json'
        subprocess.run([sys.executable,'-I','-S','-B',str(ROOT/'tests/details_meter_reset/project_trace.py'),
                        str(self.programs),str(trace),str(table),str(store),str(starts)], check=True, timeout=30)
        replay = case / 'replay.json'
        write_battle_replay(store, trace.name, replay)
        def totals(path):
            result = subprocess.run(['dotnet',str(self.consumer),str(path)], check=True,
                                     capture_output=True, text=True, timeout=30)
            output = path.with_name(path.stem+'-totals.json')
            output.write_text(result.stdout, encoding='utf-8')
            return json.loads(result.stdout)
        return totals(replay), totals(starts)

    def assert_totals(self, row, outgoing, incoming, healing_value):
        actual = {mode:sum(value['Value'] for value in values) for mode,values in row['meters'].items()}
        expected = dict(PlayerDamage=outgoing,EnemyDamage=incoming,PlayerTaken=incoming,
                        EnemyTaken=outgoing,Healing=healing_value,Deaths=0)
        self.assertEqual(actual, expected)

    def test_consecutive_identical_enemy_names_reset_at_each_boundary(self):
        records = [hit('BattleInit'), *damage(11), *damage(7), *damage(4,incoming=True), healing(3),
                   hit('BattleEnd'), hit('BattleInit'), *damage(23), *damage(5),
                   *damage(9,incoming=True), healing(2), hit('BattleEnd')]
        final, starts = self.replay('same-enemy-two-fights', records)
        self.assertEqual(len(final),2)
        self.assertNotEqual(final[0]['id'],final[1]['id'])
        self.assertEqual([row['enemies'] for row in final], [['Synthetic Wolf'],['Synthetic Wolf']])
        self.assertEqual(len(starts),2)
        for row in starts:self.assert_totals(row,0,0,0)
        self.assert_totals(final[0],18,4,3)
        self.assert_totals(final[1],28,9,2)

    def test_one_mixed_enemy_fight_keeps_one_meter_window(self):
        final, starts = self.replay('mixed-enemies-one-fight', [hit('BattleInit'),
            *damage(13), *damage(17,index=1), *damage(6), *damage(4,incoming=True),
            *damage(8,index=1,incoming=True), healing(5), hit('BattleEnd')])
        self.assertEqual(len(final),1)
        self.assertEqual(len(starts),1)
        self.assertEqual(set(final[0]['enemies']), {'Synthetic Wolf','Synthetic Moth'})
        self.assert_totals(starts[0],0,0,0)
        self.assert_totals(final[0],36,12,5)
        self.assertEqual({row['Name']:row['Value'] for row in final[0]['meters']['EnemyTaken']},
                         {'Synthetic Wolf':19,'Synthetic Moth':17})

    def test_field_only_effects_do_not_invent_command_battle(self):
        final, starts = self.replay('field-only', [*damage(99), healing(7), dict(kind='detached')])
        self.assertEqual(final,[])
        self.assertEqual(starts,[])

    def test_interrupted_capture_does_not_carry_pending_attack_into_next_fight(self):
        # A candidate call without its HP write is deliberately left pending.
        pending = damage(99)[0]
        orphan_write = hit('HpSet', status_ptr='0x22', status_actor_id=60050,
                           hp_before=100, hp_max=100, requested_hp=91)
        final, starts = self.replay('interrupted-pending-next-fight', [
            hit('BattleInit'), *damage(11), pending, dict(kind='detached'),
            hit('BattleInit'), orphan_write, *damage(7), hit('BattleEnd')])
        self.assertEqual(len(final),2)
        self.assertEqual(len(starts),2)
        for row in starts:self.assert_totals(row,0,0,0)
        self.assert_totals(final[0],11,0,0)
        self.assert_totals(final[1],7,0,0)
        raw = json.loads((self.work/'interrupted-pending-next-fight/replay.json').read_bytes())
        self.assertEqual([row['outcome'] for row in raw],['Interrupted','Unknown'])
        self.assertTrue(all(row['isComplete'] is False for row in raw))
        self.assertTrue(any('before a verified encounter end' in issue for issue in raw[0]['issues']))
        effects = [row for row in raw[1]['events'] if row['kind']=='HpLoss']
        self.assertEqual([row['effectiveAmount'] for row in effects],[9])
        self.assertTrue(all(row.get('sourceId') is None for row in effects))


if __name__ == '__main__': unittest.main()
