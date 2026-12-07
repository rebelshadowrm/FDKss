"""Opt-in Horizon name-copy oracle in isolated emulator memory, never a game.

The original pinned helper executes; strnlen/strncpy imports and the normal
security-cookie return are modeled. This does not execute original CRT code or
establish the scene loader's receiver lifetime, success paths or live acceptance.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import struct
from scene_loads import horizon_name as expected_name

SHA256='d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b'
ENTRY=0x69b930
SIZE=831
BODY_SHA256='21876669f8b276c8405950b1f26920f16718739bea472fe8505ff8ba9778b562'


def cases():
    result=['scene/d6010.json','d6010.json','dir\\d6010.json','a/b\\c.json',
            '.hidden','a.b.c','..','dir/','dir\\','no_extension','a'*31+'.json',
            'a'*32+'.json','b'*63+'.json','c'*255,'long/'+'dir/'*40+'d6010.json']
    rng=random.Random(61115)
    for _ in range(128):
        stem=''.join(rng.choice('abcXYZ019_- .') for _ in range(rng.randrange(1,61)))
        result.append(rng.choice(('scene/','dir\\','mixed/a\\',''))+stem+rng.choice(('.json','.bin','.','.a.b','')))
    return result


class NameOracle:
    def __init__(self,path,fixture):
        path=Path(path)
        if not 0<path.stat().st_size<=0x8000000:raise ValueError('Bounded executable file required')
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=SHA256:raise ValueError('Unknown Horizon executable')
        if fixture.get('executable_sha256')!=SHA256:raise ValueError('Fixture build differs')
        rows=[r['function'] for r in fixture['fixtures'] if r['entry']==ENTRY]
        if len(rows)!=1:raise ValueError('Exact name-copy fixture required')
        code=bytes.fromhex(rows[0]['code_hex'])
        if len(code)!=SIZE or hashlib.sha256(code).hexdigest()!=BODY_SHA256 or not rows[0]['walk']['complete_static_walk']:
            raise ValueError('Name-copy body differs or is incomplete')
        import pefile,unicorn
        from unicorn import Uc,UC_ARCH_X86,UC_MODE_64,UC_HOOK_CODE,UC_HOOK_MEM_WRITE,UC_HOOK_MEM_READ
        from unicorn.x86_const import UC_X86_REG_RCX,UC_X86_REG_RDX,UC_X86_REG_R8,UC_X86_REG_RAX,UC_X86_REG_RSP,UC_X86_REG_RIP
        if unicorn.__version__!='2.1.4' or pefile.__version__!='2024.8.26':raise ValueError('Use pinned model-verification requirements')
        pe=pefile.PE(data=data);image=pe.get_memory_mapped_image();self.base=pe.OPTIONAL_HEADER.ImageBase
        if pe.FILE_HEADER.Machine!=0x8664 or pe.OPTIONAL_HEADER.Magic!=0x20b or len(image)>0x8000000 or image[ENTRY:ENTRY+SIZE]!=code:
            raise ValueError('Pinned AMD64 image/body required')
        imports={i.address-self.base:i.name for d in pe.DIRECTORY_ENTRY_IMPORT for i in d.imports}
        if imports.get(0xb18230)!=b'strncpy' or imports.get(0xb18268)!=b'strnlen':raise ValueError('Modeled import slots differ')
        self.vm=Uc(UC_ARCH_X86,UC_MODE_64);vm=self.vm
        self.image_end=self.base+((len(image)+4095)&~4095)
        vm.mem_map(self.base,self.image_end-self.base);vm.mem_write(self.base,image)
        vm.mem_map(0x2000000,0x20000);vm.mem_map(0x3000000,0x1000)
        vm.mem_write(self.base+0xb18268,struct.pack('<Q',0x3000100));vm.mem_write(self.base+0xb18230,struct.pack('<Q',0x3000120))
        self.instructions={int(i['rva'],16):bytes.fromhex(i['code_hex']) for i in rows[0]['instructions']}
        self.cookie=struct.unpack_from('<Q',image,0xd2e680)[0]
        self.calls={};self.steps=0;self.writes=0
        def allowed(at,size,write=False):
            regions=[(0x2000000,0x2000024),(0x201e000,0x2020000)]
            if not write:regions.extend(((0x2001000,0x2001200),(self.base,self.image_end)))
            return size>0 and any(a<=at<at+size<=b for a,b in regions)
        def read(at,size):
            if not allowed(at,size):raise ValueError('Modeled import read escaped pinned/private memory')
            return bytes(vm.mem_read(at,size))
        def memory(vm,access,at,size,value,user):
            write=access==unicorn.UC_MEM_WRITE
            if not allowed(at,size,write):raise ValueError('Original name helper memory access escaped bounds')
            if write:self.writes+=1
        def returned(result=None):
            stack=vm.reg_read(UC_X86_REG_RSP);target=struct.unpack('<Q',read(stack,8))[0]
            if result is not None:vm.reg_write(UC_X86_REG_RAX,result)
            vm.reg_write(UC_X86_REG_RSP,stack+8);vm.reg_write(UC_X86_REG_RIP,target)
        def on_code(vm,at,size,user):
            self.steps+=1
            if at==0x3000100:
                pointer,limit=vm.reg_read(UC_X86_REG_RCX),vm.reg_read(UC_X86_REG_RDX)
                if not 0<=limit<=511:raise ValueError('strnlen bound differs')
                length=0
                while length<limit and read(pointer+length,1)!=b'\0':length+=1
                self.calls['modeled_strnlen']=self.calls.get('modeled_strnlen',0)+1;returned(length);return
            if at==0x3000120:
                destination,source,count=vm.reg_read(UC_X86_REG_RCX),vm.reg_read(UC_X86_REG_RDX),vm.reg_read(UC_X86_REG_R8)
                if not 0<=count<=511 or (count and not allowed(destination,count,True)):raise ValueError('strncpy write escaped bounds')
                copied=bytearray();ended=False
                for index in range(count):
                    value=b'\0' if ended else read(source+index,1);ended=ended or value==b'\0';copied.extend(value)
                if count:vm.mem_write(destination,bytes(copied))
                self.calls['modeled_strncpy']=self.calls.get('modeled_strncpy',0)+1;returned(destination);return
            if at==self.base+0xab3720:
                if vm.reg_read(UC_X86_REG_RCX)!=self.cookie:raise ValueError('Modeled normal cookie check differs')
                self.calls['modeled_cookie_return']=self.calls.get('modeled_cookie_return',0)+1;returned();return
            rva=at-self.base;raw=self.instructions.get(rva)
            if raw is None or len(raw)!=size or bytes(vm.mem_read(at,size))!=raw:raise ValueError('Execution escaped original helper instruction set')
        vm.hook_add(UC_HOOK_CODE,on_code);vm.hook_add(UC_HOOK_MEM_WRITE|UC_HOOK_MEM_READ,memory)

    def copy(self,path):
        from unicorn import UcError
        from unicorn.x86_const import UC_X86_REG_RCX,UC_X86_REG_RDX,UC_X86_REG_RSP,UC_X86_REG_RIP
        expected=expected_name(path);vm=self.vm
        vm.mem_write(0x2000000,b'\xa5'*64);vm.mem_write(0x2001000,path.encode('ascii')+b'\0')
        vm.mem_write(0x201e000,b'\0'*8192);stack=0x201f008;vm.mem_write(stack,struct.pack('<Q',0x3000000))
        for reg,value in ((UC_X86_REG_RCX,0x2000000),(UC_X86_REG_RDX,0x2001000),(UC_X86_REG_RSP,stack)):vm.reg_write(reg,value)
        self.calls={};self.steps=0;self.writes=0
        try:vm.emu_start(self.base+ENTRY,0x3000000,count=20000,timeout=1000000)
        except UcError as error:raise ValueError('Original name-helper emulation failed: '+str(error)) from error
        if vm.reg_read(UC_X86_REG_RIP)!=0x3000000 or vm.reg_read(UC_X86_REG_RSP)!=stack+8:raise ValueError('Original helper exceeded budget or failed to return')
        raw=bytes(vm.mem_read(0x2000000,64));length=struct.unpack_from('<I',raw,32)[0]
        if length>31 or raw[length]!=0 or raw[36:]!=b'\xa5'*28:raise ValueError('Original fixed string or write guard differs')
        actual=raw[:length].decode('ascii')
        if actual!=expected:raise AssertionError('Original name copy differs: '+repr((path,expected,actual)))
        return dict(path=path,name=actual,instructions=self.steps,original_writes=self.writes,modeled_calls=dict(self.calls))


def verify(path,fixture):
    oracle=NameOracle(path,fixture);results=[oracle.copy(path) for path in cases()]
    return dict(format='fdkss.scene-name-original-check',version=1,status='passed',executable_sha256=SHA256,
                entry_rva=hex(ENTRY),body_sha256=BODY_SHA256,cases=results,
                scope='Original Horizon name helper only; modeled strnlen/strncpy and normal cookie return; no original CRT, loader or live game acceptance')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('executable',type=Path)
    parser.add_argument('--fixture',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    try:
        if args.output.exists():raise ValueError('Output must be new')
        value=verify(args.executable,json.loads(args.fixture.read_text(encoding='utf8')))
        with args.output.open('x',encoding='utf8') as stream:stream.write(json.dumps(value,indent=2)+'\n')
        print(json.dumps(dict(status='passed',cases=len(value['cases']),output=str(args.output))));return 0
    except (OSError,ValueError,KeyError,TypeError,AssertionError,ImportError) as error:
        print(json.dumps(dict(status='failed',error=str(error))));return 2


if __name__=='__main__':raise SystemExit(main())
