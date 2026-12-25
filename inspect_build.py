"""Offline compatibility report. Prints a candidate for human review, never activates it.
Dependencies: pefile, capstone 5. No Discord account or running process needed."""
import argparse, bisect, hashlib, json, os, re, struct, sys
from pathlib import Path
import capstone
import pefile

dis = capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64)
dis.detail = True

def require(cond, msg):
    if not cond:
        raise SystemExit("Unverified build: "+msg)

def one(values, msg):
    values = list(values)
    require(len(values)==1, f"{msg} ({len(values)} candidates)")
    return values[0]

class Image:
    def __init__(self,path):
        self.pe = pefile.PE(str(path),fast_load=True)
        require(self.pe.FILE_HEADER.Machine==0x8664,"expected x64")
        self.base = self.pe.OPTIONAL_HEADER.ImageBase
        self.read = self.pe.get_data
        exc = self.pe.OPTIONAL_HEADER.DATA_DIRECTORY[3]
        self.pdata = self.read(exc.VirtualAddress, exc.Size)
        self.starts = memoryview(self.pdata).cast("I")[::3]
        self.digest = hashlib.sha256(self.pe.__data__).hexdigest()

    def bounds(self,r):
        i = bisect.bisect_right(self.starts,r)-1
        require(i>=0,"missing function")
        a,end,_ = struct.unpack_from("<III",self.pdata,i*12)
        require(a<=r<end and end-a<65536,"no bounded function")
        return a,end

    def functions(self,pattern):
        sec = next(s for s in self.pe.sections if s.Name.startswith(b".text"))
        start = sec.PointerToRawData
        for match in re.compile(pattern,re.S).finditer(self.pe.__data__,start,start+sec.SizeOfRawData):
            yield self.bounds(match.start()-start+sec.VirtualAddress)[0]

    def code(self,a):
        start,end = self.bounds(a)
        require(a==start,f"{a:x} is not a function start")
        return list(dis.disasm(self.read(a,end-a),a))

    def search(self,seq):
        sec = next(s for s in self.pe.sections if s.Name.startswith(b".rdata"))
        start = sec.PointerToRawData
        return one((m.start()-start+sec.VirtualAddress for m in
                    re.compile(re.escape(seq)).finditer(self.pe.__data__,start,start+sec.SizeOfRawData)),
                   "data reference")

    def slot(self,a):
        return struct.unpack("<Q",self.read(a,8))[0]-self.base

    def report(self,sites):
        return dict(sha256=self.digest, size=hex(self.pe.OPTIONAL_HEADER.SizeOfImage),
                    stamp=hex(self.pe.FILE_HEADER.TimeDateStamp),
                    sites={k:[hex(r),self.read(r,16 if k=="gain" else 24).hex()] for k,r in sites.items()})

def direct(code):
    return [(i.address+i.size,i.operands[0].imm) for i in code if i.mnemonic=="call" and i.bytes[0]==0xe8]

def targets(code):
    return [i.address+i.size+i.disp for i in code if "rip" in i.op_str]

def ui(f):
    menu = one(f.functions(rb"\x44\x89\xce\x45\x89\xc6\x48\x89\xd7\x48\x89\x8d....\x4c\x8b\xbd"),"menu")
    code = f.code(menu)
    labels = [f.read(x,13) for x in targets(code)]
    require(all(any(s.startswith(k) for s in labels) for k in (b"User Volume",b"Stream Volume")),"menu labels")
    calls = direct(code)
    get_ret,get = calls[5]
    convert,builder = calls[6][1],calls[7][1]
    require(b"\x48\x89\xd7\x48\x8b\x01" in f.read(get,52),"getter")
    require(struct.pack("<d",200) in (f.read(x,8) for x in targets(f.code(convert))),"conversion limit")
    slider = one(f.functions(re.escape(bytes.fromhex("4883ec480f28c1f30fc2c1030f28e00f"))),"slider")
    builder_code = f.code(builder)
    slider_ret = one((r for r,t in direct(builder_code) if t==slider),"slider call")
    require(struct.pack("<f",200) in (f.read(x,4) for x in targets(builder_code)),"slider limit")
    setter = one(f.functions(re.escape(bytes.fromhex("0f28f34c89c64189d74889cf4c8985"))),"setter")
    require(any(i.mnemonic=="movss" and "rip" in i.op_str and
                f.read(i.address+i.size+i.disp,4)==struct.pack("<f",200)
                for i in f.code(setter)),"setter limit")
    return dict(menu=menu,builder=builder,slider=slider,get=get,set=setter,convert=convert),get_ret,slider_ret

def remote(f):
    # This table follows the media-process error labels. Require all three
    # IPC variants at their expected virtual method distances.
    anchor = f.search(b"media_process_unavailable")
    tags = (14,20,25)
    for off in range((anchor+31)&~7,anchor+0x300,8):
        add,vol,gain = [f.slot(off+8*i) for i in (0,6,11)]
        if not all(0x1000<=x<f.pe.OPTIONAL_HEADER.SizeOfImage for x in (add,vol,gain)):
            continue
        if not all(struct.pack("<Q",2**63+tag) in f.read(x,512) for x,tag in zip((add,vol,gain),tags)):
            continue
        try:
            if all(any(i.mnemonic=="movabs" and i.operands[1].imm%(2**64)==2**63+tag
                       for i in f.code(x)) for x,tag in zip((add,vol,gain),tags)):
                yield dict(add=add,volume=vol,gain=gain)
        except SystemExit:
            continue

def local(f):
    volume = one(f.functions(re.escape(bytes.fromhex("5657534883ec200f28c34c89c64889d7"))),"media volume")
    slot = f.search(struct.pack("<Q",f.base+volume))
    add,gain = f.slot(slot-48),f.slot(slot+40)
    require(any(i.mnemonic=="movss" and "xmm6, dword ptr [rbp +" in i.op_str for i in f.code(add)),"media add")
    tail = list(dis.disasm(f.read(gain,16),gain))
    require(len(tail)>=3 and [i.mnemonic for i in tail[:3]]==["mov","add","jmp"],"media gain")
    dest = tail[2].operands[0].imm
    require(b"\x0f\x28\xf3" in f.read(dest,60),"media gain float argument")
    return dict(add=add,volume=volume,gain=gain)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",nargs="?",type=Path,default=Path(os.environ["LOCALAPPDATA"])/"DiscordPhoenix/app")
    args=parser.parse_args()
    app=Image(args.folder/"Discord.exe")
    media=Image(args.folder/"discord_media_core.dll")
    sites,g,s=ui(app)
    sites.update(one(remote(app),"IPC table"))
    candidate=dict(version="REVIEW_REQUIRED",app=app.report(sites),media=media.report(local(media)),
                   get_return=hex(g),slider_return=hex(s))
    for p in json.loads(Path(__file__).with_name("profiles.json").read_text()):
        if dict(p,version="REVIEW_REQUIRED")==candidate:
            print("Reproduced profile for "+p["version"]+" (12 sites + 2 calls)",file=sys.stderr)
            candidate=p
            break
    print(json.dumps(candidate,indent=2))
    if candidate["version"]=="REVIEW_REQUIRED":
        sys.exit(2)
