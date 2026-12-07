"""Run Sky2's pinned equipment compatibility function and its three original lookup routines."""
import json
from pathlib import Path
import struct

from pn_framework_shutdown_originals_tests import RETURN, STACK, bounded_run, set_stack
from pn_meshbatch_release_originals_tests import emulator, store
from quartz_loadout import LAYOUTS


class Sky2Compatibility:
    def __init__(self, character, labels, levels, elements, rules, restrictions):
        from unicorn import UC_HOOK_MEM_WRITE
        import unicorn.x86_const as reg

        self.character = character
        functions = {}
        root = Path(__file__).parent / "fixtures"
        for name in ("quartz_compatibility", "quartz_item_lookup", "orbment_slot_lookup", "quartz"):
            frozen = json.loads((root / f"sky2_{name}_originals.json").read_bytes())
            assert frozen["executable_sha256"] == LAYOUTS["sky2"].build
            functions.update({r["entry"]:r["function"] for r in frozen["fixtures"]})
        self.base = frozen["preferred_image_base"]
        resource, manager = 0x310000000, 0x320000000
        words = [(self.base+address,struct.pack("<Q",pointer))
                 for address,pointer in ((0xc5d778,resource),(0xc60e50,manager))]
        self.uc = uc = emulator(frozen,functions,(0x346cb0,0x23ef20,0x256d10,0x43d3a0),words)
        uc.mem_map(resource,0x50000)
        layout = LAYOUTS["sky2"]
        self.record = manager+layout.records
        uc.mem_map(self.record & ~4095,0x12000)
        for i in range(100):
            store(uc,self.record+layout.stride*i,65535,4)
        store(uc,self.record,character,4)
        # Separate table descriptors and rows. Both section headers are 80 bytes.
        item_table, orbment = resource+0x3000, resource+0x4000
        item_headers, orb_headers = resource+0x5000, resource+0x6000
        item_data, orb_data, list_data = resource+0x8000, resource+0x18000, resource+0x28000
        for offset, owner, table, headers, data in (
                (0x40,resource+0x1000,item_table,item_headers,item_data),
                (0xf8,resource+0x2000,orbment,orb_headers,orb_data)):
            store(uc,resource+offset,owner)
            store(uc,owner+8,table)
            store(uc,table+0x10,data)
            store(uc,table+0x20,headers)
        store(uc,orbment+0x2c,1,4)
        for at,offset,stride,count in ((item_headers,0,64,len(elements)),(orb_headers,0,64,len(labels)),
                                      (orb_headers+80,0x1000,40,len(rules))):
            uc.mem_write(at+0x44,struct.pack("<III",offset,stride,count))
        for i,label in enumerate(labels):
            at=orb_data+i*64
            store(uc,at,character,4)
            store(uc,at+4,label["line_id"]&255,1)
            store(uc,at+6,label["slot_restriction"],1)
        for i,item in enumerate(sorted(elements)):
            at=item_data+i*64
            allowed=restrictions[item]
            store(uc,at,item,4)
            store(uc,at+8,list_data)
            store(uc,at+0x10,len(allowed),4)
            store(uc,at+0x2e,elements[item],1)
            uc.mem_write(list_data,struct.pack("<"+"I"*len(allowed),*allowed))
            list_data+=4*len(allowed)
        for i,(item,(group,scope)) in enumerate(rules.items()):
            at=orb_data+0x1000+i*40
            store(uc,at,item,2)
            store(uc,at+2,group,1)
            store(uc,at+8,{"none":0,"character":1,"line":2}[scope],4)
            store(uc,at+0x10,levels[item],2)
        set_stack(uc)
        self.stack = uc.reg_read(reg.UC_X86_REG_RSP)
        self.external_writes = []
        def check_write(machine,access,address,size,value,user):
            if not STACK <= address <= STACK+0x2000-size:
                self.external_writes.append((address,size))
                machine.emu_stop()
        uc.hook_add(UC_HOOK_MEM_WRITE,check_write)

    def check(self, slot, item, equipped, slot_levels):
        import unicorn.x86_const as reg
        self.uc.mem_write(self.record+0x22c,struct.pack("<7I",*equipped))
        self.uc.mem_write(self.record+0x248,struct.pack("<7I",*slot_levels))
        for register,value in ((reg.UC_X86_REG_RSP,self.stack),(reg.UC_X86_REG_RCX,0),
                               (reg.UC_X86_REG_RDX,self.character),(reg.UC_X86_REG_R8,slot),(reg.UC_X86_REG_R9,item)):
            self.uc.reg_write(register,value)
        bounded_run(self.uc,self.base+0x346cb0,RETURN,100000)
        assert not self.external_writes
        return self.uc.reg_read(reg.UC_X86_REG_EAX)
