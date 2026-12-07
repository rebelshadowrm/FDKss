import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

from quartz_loadout import LAYOUTS
from quartz_route import verify_route


ELEMENTS = {4340:1,3960:1,4330:1}


def captured_route():
    def snapshot(items, stock):
        return dict(format='fdkss.quartz-loadout',version=1,game='sky2',build_sha256=LAYOUTS['sky2'].build,
                    char_id=0, map_id='test', atomic=False, process=dict(pid=10,creation_filetime=500),
                    slots=[dict(index=i,item_id=item,level=1) for i,item in enumerate((*items,0,0,0,0,0))],
                    inventory=[dict(item_id=item,count=count) for item,count in zip((4340,3960,4330),(*stock,5))])
    captures = [snapshot((4340,3960),(1,0)),snapshot((0,3960),(2,0)),
                snapshot((0,4340),(1,1)),snapshot((3960,4340),(1,0))]
    steps = [dict(index=0,outgoing=4340,incoming=0,outgoing_inventory_after=2),
             dict(index=1,outgoing=3960,incoming=4340,outgoing_inventory_after=1,incoming_inventory_after=1),
             dict(index=0,outgoing=0,incoming=3960,incoming_inventory_after=0)]
    plan = dict(format='fdkss.quartz-preview',version=1,game='sky2',build_sha256=LAYOUTS['sky2'].build,
                char_id=0, compatible_rearrangement=dict(fits=True,steps=steps))
    return plan,captures


class QuartzRouteTests(unittest.TestCase):
    def test_matches_three_steps_and_preserves_each_observation(self):
        plan,captures=captured_route()
        original=copy.deepcopy(captures)
        report=verify_route(plan,captures,ELEMENTS)
        self.assertEqual(report['state'],'matched')
        self.assertTrue(report['same_process'])
        self.assertEqual([step['index'] for step in report['steps']],[0,1,0])
        self.assertEqual([step['step'] for step in report['steps']],[1,2,3])
        self.assertTrue(all(stack['planned_matches'] for step in report['steps'] for stack in step['inventory']))
        self.assertEqual(captures,original)

    def test_partial_inventory_and_shifted_baseline_remain_visible(self):
        plan,captures=captured_route()
        captures[1]['inventory'].pop(0)
        report=verify_route(plan,captures,ELEMENTS)
        self.assertEqual([step['state'] for step in report['steps']],['incomplete','incomplete','matched'])
        self.assertEqual(report['state'],'incomplete')
        plan,captures=captured_route()
        for capture in captures:
            capture['inventory'][0]['count'] += 1
        shifted=verify_route(plan,captures,ELEMENTS)
        self.assertEqual(shifted['state'],'mismatched')
        self.assertTrue(shifted['steps'][0]['inventory'][0]['matches'])
        self.assertFalse(shifted['steps'][0]['inventory'][0]['planned_matches'])

    def test_different_process_across_missing_identity_is_refused(self):
        plan,captures=captured_route()
        del captures[1]['process']
        del captures[2]['process']
        self.assertIsNone(verify_route(plan,captures,ELEMENTS)['same_process'])
        captures[3]['process']['creation_filetime']=501
        with self.assertRaisesRegex(ValueError,'different game processes'):
            verify_route(plan,captures,ELEMENTS)
        with self.assertRaisesRegex(ValueError,'one capture'):
            verify_route(plan,captures[:-1],ELEMENTS)


if __name__ == '__main__':
    unittest.main()
