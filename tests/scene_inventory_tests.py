"""Synthetic tree, descriptor and copy boundaries; no game files or processes."""
import copy
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from scene_inventory import PROFILES,capture_from,compare,validate,MAX_SCENES,MAX_ACTORS,MAX_CAPACITY
from application_state import ObservationTransition
from run_game_tests import select_profile


class Memory:
    def __init__(self,game):
        self.base=0x140000000;self.regions={};self.calls={};self.mutate=None
        self.profile=select_profile(game,'core-lifecycle')
        root,storage,app,main,child,children={
            'ysx':(0xc0fdb8,0xc0ffb0,0xa5a590,0xa65be8,0xa85fb8,0xd8),
            'ysxpn':(0xd2a280,0xd2a4f0,0xb3ebf0,0xb4bcb8,0xb6f768,0x48),
            'daybreak1':(0x90d4b8,0,0x7cca48,0x7cec50,0x7de8b0,0x48),
            'daybreak2':(0xa7e3f0,0,0x9246f8,0x926ea0,0x940778,0x48),
            'horizon':(0xd600b8,0,0xb3aac8,0xb3e3b8,0xb6e658,0x48),
            'kyoto':(0xb6dcb8,0,0xa1bdf0,0xa1da58,0xa3d0b8,0x170)}[game]
        self.root=self.base+root;self.app=self.base+storage if storage else 0x20004000;self.main=0x20000000;self.child=0x20001000;self.children=children
        dynamic=game in ('daybreak1','daybreak2','horizon','kyoto');scope='tx2' if game=='kyoto' else 'ed9'
        self.names={self.base+app:'.?AVManager@fieldmap@'+scope+'@@' if dynamic else '.?AVCApp@ysX@@',self.base+main:'.?AVScene@fieldmap@'+scope+'@@' if dynamic else '.?AVCYsXScene@ysX@@',self.base+child:'.?AVScene@fdk@@'}
        self.add(self.root,8);self.add(self.app,0x500);self.add(self.main,0x300);self.add(self.child,0x300)
        self.link={'daybreak1':0xe8,'daybreak2':0x128,'horizon':0x148,'kyoto':0x198}.get(game,0x480)
        self.primary=0x158 if game=='kyoto' else 0x30
        self.put(self.root,self.app);self.put(self.app,self.base+app);self.put(self.app+self.link,self.main)
        if dynamic:self.put(self.app+8,self.app)
        self.put(self.main,self.base+main);self.put(self.child,self.base+child)
        classes=PROFILES[game]['actor_classes']
        tables={name:self.base+int(table,16) for table,name in classes.items()}
        self.names.update({table:name for name,table in tables.items()})
        self.actors=[0x30000000+i*0x1000 for i in range(3)]
        for at,name in zip(self.actors,['.?AVActor@fdk@@','.?AVBasicActor@fdk@@','.?AVActor@fdk@@']):
            self.add(at,8);self.put(at,tables[name])
        self.array(self.main+self.primary,0x40000000,self.actors[:2],3)
        self.array(self.child+self.primary,0x40001000,self.actors[2:],1)
        self.array(self.main+children,0x40002000,[self.child],1)

    def add(self,at,size):self.regions[at]=bytearray(size)
    def write(self,at,data):
        for start,region in self.regions.items():
            if start<=at and at+len(data)<=start+len(region):region[at-start:at-start+len(data)]=data;return
        raise OSError('synthetic unmapped write')
    def put(self,at,*values):self.write(at,struct.pack('<'+'Q'*len(values),*values))
    def array(self,descriptor,data,values,capacity):
        self.add(data,max(8,capacity*8));self.put(data,*values);self.put(descriptor,data,len(values),capacity)
    def read(self,at,size):
        self.calls[at]=self.calls.get(at,0)+1
        if self.mutate:self.mutate(at,size,self.calls[at])
        for start,region in self.regions.items():
            if start<=at and at+size<=start+len(region):return bytes(region[at-start:at-start+size])
        raise OSError('synthetic unreadable source')
    def pointer(self,at):return struct.unpack('<Q',self.read(at,8))[0]
    def class_name(self,at):return self.names.get(self.pointer(at))


class InventoryTests(unittest.TestCase):
    def test_differing_primary_layout_ignores_other_descriptor(self):
        m=Memory('kyoto');m.put(m.main+0x30,0,1,0);m.put(m.child+0x30,0,1,0)
        self.assertEqual(capture_from(m,m.profile)['actor_count'],3)
        m.put(m.main+m.primary,0,1,0)
        with self.assertRaises(ValueError):capture_from(m,m.profile)

    def test_type_metadata_is_cached_only_within_one_query(self):
        m=Memory('daybreak2');calls=[];original=m.class_name
        def identify(at):calls.append(at);return original(at)
        m.class_name=identify;value=capture_from(m,m.profile)
        # Manager, main/child Scene and two Actor tables: one observation plus
        # its reread each, even though the Actor table is shared by two objects.
        self.assertEqual(len(calls),10);self.assertEqual(value['actor_count'],3)
        first=len(calls);capture_from(m,m.profile);self.assertEqual(len(calls)-first,10)
        table=m.pointer(m.actors[0]);m.names[table]='changed metadata'
        with self.assertRaises(ValueError):capture_from(m,m.profile)

    def test_shared_type_does_not_skip_later_object_vtable_reread(self):
        m=Memory('horizon');target=m.actors[2]
        def mutate(at,size,count):
            if at==target and count==2:m.put(at,0)
        m.mutate=mutate
        with self.assertRaises(ObservationTransition):capture_from(m,m.profile)

    def test_shared_type_name_change_is_still_observed_in_query(self):
        m=Memory('horizon');original=m.class_name;seen=[0]
        def identify(at):
            if at==m.actors[0]:
                seen[0]+=1
                if seen[0]==2:return 'changed RTTI name'
            return original(at)
        m.class_name=identify
        with self.assertRaises(ObservationTransition):capture_from(m,m.profile)
    def test_dynamic_manager_self_link_is_required_and_reread(self):
        m=Memory('daybreak1');self.assertNotIn('storage',PROFILES['daybreak1'])
        self.assertEqual(capture_from(m,m.profile)['actor_count'],3)
        m.put(m.app+8,0)
        with self.assertRaises(ValueError):capture_from(m,m.profile)
        m=Memory('daybreak1')
        def mutate(at,size,count):
            if at==m.app+8 and count==2:m.put(at,0)
        m.mutate=mutate
        with self.assertRaises(ObservationTransition):capture_from(m,m.profile)
    def test_maximum_actor_and_scene_counts_and_depth_refusal(self):
        for game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'):
            m=Memory(game);table=m.pointer(m.actors[0]);dense=0x50000000
            m.add(dense,MAX_ACTORS*8);m.write(dense,struct.pack('<Q',table)*MAX_ACTORS)
            m.array(m.main+m.primary,0x40000000,[dense+i*8 for i in range(MAX_ACTORS)],MAX_ACTORS)
            m.put(m.main+m.children,0,0,0)
            value=capture_from(m,m.profile);self.assertEqual(value['actor_count'],MAX_ACTORS)
            self.assertEqual(value['classes'],[dict(class_name='.?AVActor@fdk@@',count=MAX_ACTORS)])
            m=Memory(game);table=m.pointer(m.child);children=[]
            for n in range(MAX_SCENES-1):
                at=0x21000000+n*0x1000;children.append(at);m.add(at,0x300);m.put(at,table)
            m.array(m.main+m.children,0x40002000,children,len(children))
            self.assertEqual(capture_from(m,m.profile)['scene_count'],MAX_SCENES)
            # A deeper chain is refused even while the total node count is small.
            m=Memory(game);table=m.pointer(m.child);parent=m.main
            for n in range(17):
                at=0x21000000+n*0x1000;m.add(at,0x300);m.put(at,table)
                m.array(parent+m.children,0x41000000+n*0x1000,[at],1);parent=at
            with self.assertRaises(ValueError):capture_from(m,m.profile)

    def test_large_tree_counts_keep_direct_and_full_record_limits(self):
        m=Memory('kyoto')
        dense=0x50000000
        m.add(dense,8192*8)
        m.write(dense,struct.pack('<Q',m.pointer(m.actors[0]))*8192)
        for i,node in enumerate((m.main,m.child)):
            m.array(node+m.primary,0x60000000+i*0x10000,
                    [dense+(i*4096+j)*8 for j in range(4096)],4096)
        result=capture_from(m,m.profile)
        self.assertEqual(validate(result,m.profile)['classes'],[dict(class_name='.?AVActor@fdk@@',count=8192)])
        self.assertEqual([n['actor_count'] for n in capture_from(m,m.profile,include_tree=True)['nodes']],[4096,4096])
        with self.assertRaises(ValueError):validate(dict(result,scene_count=1),m.profile)
        with self.assertRaises(ValueError):validate(dict(result,scene_count=3,actor_count=8193,
            classes=[dict(class_name='.?AVActor@fdk@@',count=8193)]),m.profile)
        with self.assertRaisesRegex(ValueError,'count/capacity'):
            capture_from(m,m.profile,actor_copy=lambda *args:None)
        m.put(0x60010000+4095*8,dense)
        with self.assertRaisesRegex(ValueError,'duplicate'):capture_from(m,m.profile)
        m.put(0x60010000+4095*8,dense+8191*8)
        third=0x21000000
        m.add(third,0x300);m.put(third,m.pointer(m.child))
        m.array(m.child+m.children,0x61000000,[third],1)
        m.array(third+m.primary,0x61001000,m.actors[:1],1)
        with self.assertRaisesRegex(ValueError,'count/capacity'):capture_from(m,m.profile,include_tree=True)

    def test_both_own_child_layouts_and_tree_class_aggregation(self):
        expected=dict(actor_count=3,scene_count=2,classes=[dict(class_name='.?AVActor@fdk@@',count=2),dict(class_name='.?AVBasicActor@fdk@@',count=1)],atomic=False)
        for game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'):
            m=Memory(game);value=capture_from(m,m.profile);self.assertEqual(value,expected)
            self.assertEqual(compare(value,copy.deepcopy(value),value,m.profile),value)
            held=validate(value,m.profile);held['classes'][0]['count']=999
            self.assertEqual(value,expected)

    def test_copy_local_parent_indices_and_direct_counts_on_six_layouts(self):
        for game in PROFILES:
            m=Memory(game)
            # Two siblings and one grandchild. All non-root Scenes have the same class.
            sibling,leaf=0x23000000,0x23001000
            for at in (sibling,leaf):
                m.add(at,0x300);m.put(at,m.pointer(m.child))
            m.array(m.main+m.children,0x42000000,[m.child,sibling],2)
            m.array(m.child+m.children,0x42001000,[leaf],1)
            value=capture_from(m,m.profile,include_tree=True)
            self.assertEqual((value['actor_count'],value['scene_count']),(3,4))
            rows=value['nodes']
            self.assertEqual([r['parent_index'] for r in rows],[None,1,1,2])
            self.assertEqual([r['depth'] for r in rows],[0,1,1,2])
            self.assertEqual([r['actor_count'] for r in rows],[2,1,0,0])
            self.assertEqual([r['class_name'] for r in rows],[m.class_name(m.main)]+[m.class_name(m.child)]*3)
            m.put(m.root,0)
            self.assertIsNone(capture_from(m,m.profile,include_tree=True))

    def test_absence_is_distinct_from_available_empty(self):
        for game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'):
            for which in ('app','scene','empty'):
                m=Memory(game)
                if which=='app':m.put(m.root,0)
                elif which=='scene':m.put(m.app+m.link,0)
                else:m.put(m.main+m.primary,0,0,0);m.put(m.main+m.children,0,0,0)
                value=capture_from(m,m.profile)
                self.assertEqual(value,dict(actor_count=0,scene_count=1,classes=[],atomic=False) if which=='empty' else None)

    def test_malformed_descriptors_unknown_types_and_aliases_refuse(self):
        changes=[lambda m:m.put(m.main+m.primary,0x40000000,4,3),
            lambda m:m.put(m.main+m.primary,0,0,1),lambda m:m.put(m.main+m.primary,0x40000000,0,0),
            lambda m:m.put(m.main+m.primary,0x40000000,MAX_ACTORS+1,MAX_ACTORS+1),
            lambda m:m.put(m.main+m.primary,0x40000000,0,MAX_CAPACITY+1),
            lambda m:m.put(m.main+m.children,0,1,1),
            lambda m:m.put(m.main+m.children,0x40002000,MAX_SCENES,MAX_SCENES),
            lambda m:m.put(0x40002000,m.main),lambda m:m.put(0x40000000,m.actors[0],m.actors[0]),
            lambda m:m.put(m.actors[0],m.base+0x1234),lambda m:m.put(m.main,m.base+0x1234),
            lambda m:m.put(m.app,m.base+0x1234),lambda m:m.put(0x40002000,0),
            lambda m:m.put(0x40000000,0,m.actors[1])]
        for game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'):
            for change in changes:
                m=Memory(game);change(m)
                with self.assertRaises(ValueError):capture_from(m,m.profile)

    def test_parent_descriptor_array_and_actor_changes_are_transitions(self):
        for game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'):
            for target in ('root','descriptor','array','actor'):
                m=Memory(game)
                address={'root':m.root,'descriptor':m.main+m.primary,'array':0x40000000,'actor':m.actors[0]}[target]
                def mutate(at,size,count):
                    if at==address and count==2:
                        if target=='root':m.put(at,0)
                        elif target=='descriptor':m.put(at,0x40000000,1,3)
                        elif target=='array':m.put(at,m.actors[1],m.actors[0])
                        else:m.put(at,0)
                m.mutate=mutate
                with self.assertRaises(ObservationTransition):capture_from(m,m.profile)

    def test_read_failure_is_not_an_empty_inventory(self):
        for game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'):
            m=Memory(game);del m.regions[0x40000000]
            with self.assertRaises(OSError):capture_from(m,m.profile)

    def test_strict_copied_schema_sum_order_and_stable_mismatch(self):
        m=Memory('ysxpn');good=capture_from(m,m.profile)
        changes=[dict(actor_count=True),dict(scene_count=0),dict(atomic=0),dict(actor_count=4),dict(pointer=123)]
        for change in changes:
            with self.assertRaises(ValueError):validate(dict(good,**change),m.profile)
        for rows in ([dict(class_name='unknown',count=3)],list(reversed(good['classes'])),[dict(class_name='.?AVActor@fdk@@',count=True)]):
            with self.assertRaises(ValueError):validate(dict(good,classes=rows),m.profile)
        with self.assertRaises(ObservationTransition):compare(None,good,good,m.profile)
        with self.assertRaises(AssertionError):compare(good,None,good,m.profile)

    def test_unsupported_profiles_refuse_before_memory_access(self):
        for game in ('sky1','sky2'):
            with self.assertRaises(ValueError):capture_from(object(),select_profile(game,'core-lifecycle'))
        profile=dict(select_profile('ysxpn','core-lifecycle'),sha256='0'*64)
        with self.assertRaises(ValueError):capture_from(object(),profile)


if __name__=='__main__':unittest.main()
