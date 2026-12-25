"""Check Sunbird's supported Windows build, download only from Discord, never execute it."""
from pathlib import Path
import hashlib, json, os, re, shutil, subprocess, sys, tarfile, tempfile, time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
PIN = Path("ci/discord.json")
OUT = Path(".checks")
APP = OUT / "app"
MANIFEST = "https://update.sunbird.tools/discord.json"
VERSION = re.compile(r"\d+\.\d+\.\d+")
DISTRO = "https://stable.dl2.discordapp.net/distro/phoenix/stable/win/x64/{}/full.distro"
HEADERS = {"User-Agent":"Sunbird-Volume-Booster/1.0"}

def validated(data):
    v, h, n = data["version"], data["sha256"], data["size"]
    if not VERSION.fullmatch(v) or not re.fullmatch("[0-9a-f]{64}", h):
        raise ValueError("Invalid version or checksum")
    if type(n) is not int or not 1_000_000 < n <= 1024**3:
        raise ValueError("Invalid package size")
    return dict(version=v,sha256=h,size=n)

def github(**fields):
    for k,v in fields.items():
        print(f"{k}={v}",flush=True)
        if os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as f:
                print(f"{k}={v}",file=f)

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def write(path,obj):
    path.write_bytes((json.dumps(obj,indent=2)+"\n").encode())

def version_key(v):
    return tuple(map(int,v.split(".")))

def check():
    with urlopen(Request(MANIFEST,headers=HEADERS),timeout=45) as response:
        entry=json.loads(response.read(1024**2))["distros"]["windows-x86_64"]
    latest=validated(entry)
    if entry["url"] != DISTRO.format(latest["version"]):
        raise ValueError("Unexpected Discord download host or path")
    current=validated(read(PIN))
    status = "known" if latest==current else "new"
    if status=="new" and version_key(latest["version"])<=version_key(current["version"]):
        status="changed"
    write(OUT/"latest.json",latest)
    github(status=status,discord=latest["version"],fingerprint=latest["sha256"][:12])

def fetch(pin):
    import brotli
    info=validated(pin)
    url=DISTRO.format(info["version"])
    APP.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        package=Path(work)/"full.distro"
        for attempt in range(3):
            try:
                digest=hashlib.sha256()
                with urlopen(Request(url,headers=HEADERS),timeout=120) as r,package.open("wb") as file:
                    if not r.url.startswith("https://"):
                        raise ValueError("Unexpected redirect")
                    while chunk:=r.read(1024**2):
                        if file.tell()+len(chunk)>info["size"]:
                            raise ValueError("Package exceeds expected size")
                        file.write(chunk)
                        digest.update(chunk)
                if package.stat().st_size!=info["size"] or digest.hexdigest()!=info["sha256"]:
                    raise ValueError("Discord package SHA-256 mismatch")
                break
            except OSError:
                if attempt==2:
                    raise
                time.sleep(5)
        archive=Path(work)/"data.tar"
        decoder=brotli.Decompressor()
        with package.open("rb") as src,archive.open("wb") as dst:
            while chunk:=src.read(65536):
                dst.write(decoder.process(chunk))
                if dst.tell()>3*1024**3:
                    raise ValueError("Unexpected decompressed size")
        if not decoder.is_finished():
            raise ValueError("Incomplete Brotli stream")
        names={"files/Discord.exe","files/discord_media_core.dll"}
        with tarfile.open(archive,mode="r:") as tar:
            for member in tar:
                if member.name not in names:
                    continue
                if not member.isfile() or not 0<member.size<1024**3:
                    raise ValueError("Unexpected file type or size")
                with tar.extractfile(member) as f,(APP/Path(member.name).name).open("wb") as out:
                    shutil.copyfileobj(f,out)
                names.remove(member.name)
        if names:
            raise ValueError("Discord files missing")
    print("Verified package",info["version"],flush=True)

def inspect(pin, propose):
    fetch(pin)
    proc=subprocess.run([sys.executable,"inspect_build.py",str(APP)],stdout=subprocess.PIPE)
    if proc.returncode not in (0,2) or not proc.stdout:
        raise RuntimeError("Could not resolve every expected function")
    candidate=json.loads(proc.stdout)
    if not propose:
        if proc.returncode or candidate["version"]!=pin["version"]:
            raise ValueError("The reviewed profile was not reproduced")
        return
    if proc.returncode!=2 or candidate["version"]!="REVIEW_REQUIRED":
        raise ValueError("Unexpected version for a new build")
    profiles=read(Path("profiles.json"))
    if any(p["version"]==pin["version"] for p in profiles):
        raise ValueError("Existing build changed")
    candidate["version"]=pin["version"]
    write(Path("profiles.json"),profiles+[candidate])
    write(PIN,pin)
    js=Path("volume-booster.js")
    text=js.read_text(encoding="utf-8")
    text,n=re.subn(r"(?m)^(// @version \d+\.\d+\.)(\d+)$",
                   lambda m:m[1]+str(int(m[2])+1),text)
    if n!=1:
        raise ValueError("Unexpected JS header")
    js.write_bytes(text.encode())

if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    mode=sys.argv[1]
    if mode=="check":
        check()
    elif mode=="verify":
        inspect(read(PIN), False)
    elif mode=="candidate":
        latest=validated(read(OUT/"latest.json"))
        if version_key(latest["version"])<=version_key(read(PIN)["version"]):
            raise ValueError("Refusing to downgrade or replace an existing build")
        inspect(latest, True)
    else:
        raise SystemExit("Expected check, verify or candidate")
