"""Exercise the Sky1 Orbment flag conversion and compatibility query on copied tables."""
import json
from pathlib import Path
import struct

from pn_framework_shutdown_originals_tests import RETURN, STACK, bounded_run, set_stack
from pn_meshbatch_release_originals_tests import emulator, store
from quartz_loadout import LAYOUTS


class Sky1Compatibility:
    def __init__(self, character, item_bytes, orbment_bytes):
        from unicorn import UC_HOOK_MEM_WRITE
        import unicorn.x86_const as reg

        self.character = character
        layout = LAYOUTS["sky1"]
        functions = {}
        for name in ("orbment_compatibility", "orbment_table_init", "quartz_item_lookup", "quartz"):
            path = Path(__file__).parent / "fixtures" / f"sky1_{name}_originals.json"
            frozen = json.loads(path.read_bytes())
            assert frozen["executable_sha256"] == layout.build
            functions.update({row["entry"]:row["function"] for row in frozen["fixtures"]})
        self.base = frozen["preferred_image_base"]
        resources, manager = 0x310000000, 0x320000000
        item_data, orb_data = 0x330000000, 0x340000000
        words = [(self.base+0x8fba28, struct.pack("<Q",resources)), (self.base+layout.root, struct.pack("<Q",manager))]
        uc = self.uc = emulator(frozen, functions, (0x2c14d0,0x1eba90,0x200050,0x35d530,0x1ffe00), words)
        uc.mem_map(resources, 0x10000)
        self.record = manager+layout.records
        uc.mem_map(self.record & ~4095, 0x12000)
        for i in range(100):
            store(uc,self.record+i*layout.stride,65535,4)
        store(uc,self.record,character,4)
        orb_table = resources+0x4000
        for offset, owner, table, address, data in (
                (0x40,resources+0x1000,resources+0x3000,item_data,item_bytes),
                (0xf0,resources+0x2000,orb_table,orb_data,orbment_bytes)):
            uc.mem_map(address,(len(data)+4095)&~4095)
            uc.mem_write(address,data)
            store(uc,resources+offset,owner)
            store(uc,owner+8,table)
            store(uc,table+0x10,address)
            store(uc,table+0x20,address+8)
            sections = [data[8+i*80:72+i*80].split(b"\0")[0] for i in range(struct.unpack_from("<I",data,4)[0])]
            if table == orb_table:
                store(uc,table+0x28,sections.index(b"OrbmentSlotParam"),4)
                quartz_index = sections.index(b"QuartzParam")
                store(uc,table+0x2c,quartz_index,4)
            else:
                store(uc,table+0x28,sections.index(b"ItemTableData"),4)
        set_stack(uc)
        self.stack = uc.reg_read(reg.UC_X86_REG_RSP)
        # Run the original constructor loop after it has identified its sections.
        for register,value in ((reg.UC_X86_REG_R14,orb_table),(reg.UC_X86_REG_RDI,orb_data+8),
                               (reg.UC_X86_REG_RBX,quartz_index),(reg.UC_X86_REG_RAX,quartz_index),
                               (reg.UC_X86_REG_R9,0)):
            uc.reg_write(register,value)
        bounded_run(uc,self.base+0x1fff3f,self.base+0x1fffca,100000)
        offset,stride,count = struct.unpack_from("<III",orbment_bytes,8+80*quartz_index+0x44)
        self.modes = {}
        for i in range(count):
            raw = uc.mem_read(orb_data+offset+i*stride,12)
            self.modes[struct.unpack_from("<H",raw)[0]] = struct.unpack_from("<I",raw,8)[0]

        self.external_writes = []
        def watch(machine,access,address,size,value,user):
            if not STACK <= address <= STACK+0x2000-size:
                self.external_writes.append((address,size))
                machine.emu_stop()
        uc.hook_add(UC_HOOK_MEM_WRITE,watch)

    def check(self, slot, item, equipped, levels):
        import unicorn.x86_const as reg
        self.uc.mem_write(self.record+0x22c,struct.pack("<6I",*equipped))
        self.uc.mem_write(self.record+0x244,struct.pack("<6I",*levels))
        for register,value in ((reg.UC_X86_REG_RSP,self.stack),(reg.UC_X86_REG_RCX,0),
                               (reg.UC_X86_REG_RDX,self.character),(reg.UC_X86_REG_R8,slot),(reg.UC_X86_REG_R9,item)):
            self.uc.reg_write(register,value)
        bounded_run(self.uc,self.base+0x2c14d0,RETURN,100000)
        assert not self.external_writes
        return self.uc.reg_read(reg.UC_X86_REG_EAX)
