"""Build, verify and package. Python 3.10+ and Visual Studio C++ x64."""
import argparse, hashlib, json, os, re, subprocess, tempfile, zipfile
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
profiles = json.loads(Path("profiles.json").read_text())
parser = argparse.ArgumentParser()
parser.add_argument("--app", type=Path, default=Path(os.environ["LOCALAPPDATA"])/"DiscordPhoenix/app")
parser.add_argument("--also", type=Path, action="append", default=[], help="Additional test folder")
parser.add_argument("--base-url", help="HTTPS release directory for external.json, JS and DLL")
parser.add_argument("--check", action="store_true", help="Verify installed files without building")
args = parser.parse_args()
if args.base_url:
    url = urlparse(args.base_url)
    if url.scheme!="https" or not url.hostname or url.username or url.query or url.fragment:
        parser.error("Use a plain https://host/directory/ URL")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def checksum(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def verify(folder):
    files = [folder.resolve()/name for name in ("Discord.exe","discord_media_core.dll")]
    hashes = [checksum(f) for f in files]
    for p in profiles:
        if hashes == [p[k]["sha256"] for k in ("app","media")]:
            print("Supported pair:", p["version"], folder, flush=True)
            return files
    raise SystemExit("Unreviewed build. No package generated.\n" + "\n".join(hashes))

def header():
    def site(module, key):
        rva, sig = module["sites"][key]
        raw = bytes.fromhex(sig)
        assert 16<=len(raw)<=64 and 0<int(rva,16)<int(module["size"],16)-len(raw)
        return '{'+rva+',"'+''.join('\\x%02x'%i for i in raw)+'",'+str(len(raw))+'}'
    def engine(module):
        return '{'+','.join(site(module,k) for k in ('add','volume','gain'))+'}'
    rows = []
    for p in profiles:
        a, m = p["app"], p["media"]
        fields = [json.dumps(p["version"]), a["stamp"], a["size"], m["stamp"], m["size"],
                  p["get_return"], p["slider_return"]]
        fields += [site(a,k) for k in ("menu","builder","slider","get","set","convert")]
        rows.append('{'+',\n'.join(fields+[engine(a),engine(m)])+'}')
    return "static constexpr Profile profiles[]={\n"+",\n".join(rows)+"\n};\n"

def compile_and_test(home, pairs):
    vswhere = Path(os.environ["ProgramFiles(x86)"])/"Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.check_output([vswhere, "-latest","-products","*","-requires",
        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64","-property","installationPath","-utf8"],
        encoding="utf-8").strip()
    if not vs:
        raise SystemExit("Install Visual Studio Build Tools with Desktop development with C++")
    init = Path(vs)/"Common7/Tools/VsDevCmd.bat"
    env_lines = subprocess.check_output(f'call "{init}" -no_logo -arch=x64 -host_arch=x64 >nul && set',
                                       shell=True, text=True, errors="replace").splitlines()
    env = dict(s.split("=",1) for s in env_lines if "=" in s and not s.startswith("="))
    (home/"profiles.h").write_text(header())
    for name in ("booster","tests"):
        compiler = Path(env["VCToolsInstallDir"])/"bin/Hostx64/x64/cl.exe"
        cl = [compiler,"/nologo","/utf-8","/std:c++17","/W4","/EHsc","/O2","/MT","/I.",
              str(ROOT/(name+".cpp"))]
        if name=="booster":
            cl += ["/LD","/Fe:volume-booster.dll"]
        subprocess.run(cl+["/link","/Brepro","/INCREMENTAL:NO"],env=env,cwd=home,check=True)
    for i,pair in enumerate(pairs):
        subprocess.run([home/"tests.exe", *pair, home/str(i)], check=True,cwd=home)
    return (home/"volume-booster.dll").read_bytes()

pairs = [verify(f) for f in [args.app,*args.also]]
if args.check:
    raise SystemExit(0)
with tempfile.TemporaryDirectory(prefix="volume-check-") as directory:
    dll = compile_and_test(Path(directory),pairs)
digest = sha(dll)
js = Path("volume-booster.js").read_text(encoding="utf-8")
version = re.search(r"^// @version (\d+\.\d+\.\d+)$",js,re.M)[1]

def bundle(base):
    url = base.rstrip("/")+"/"+digest+".dll"
    return js.replace("__DLL_HASH__",digest).replace('"__DLL_URL__"',json.dumps(url)).encode()

dist = ROOT/"dist"
dist.mkdir(exist_ok=True)
name = "volume-booster.js"
archive = dist/("volume-booster-"+version+"-win64.zip")
with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED) as z:
    z.writestr("plugins/"+name,bundle(args.base_url or "https://local.invalid"))
    z.writestr("native/"+digest+".dll",dll)
    docs=Path("README.txt").read_text(encoding="utf-8").replace("{version}",version)
    z.writestr("README.txt",docs.replace("{builds}",", ".join(p["version"] for p in profiles)))
    z.write("Install.ps1")
    z.writestr("supported.json",json.dumps([dict(version=p["version"], app=p["app"]["sha256"],
        media=p["media"]["sha256"]) for p in profiles],indent=2))
if args.base_url:
    base = args.base_url.rstrip("/")
    out = dist/"release"/version
    out.mkdir(exist_ok=True,parents=True)
    hosted = bundle(base)
    (out/(digest+".dll")).write_bytes(dll)
    (out/name).write_bytes(hosted)
    index=[dict(name="volume-booster",version=version,platform="windows-x86_64",
                description="User Volume up to 1000% for Discord Phoenix. Windows x64.",
                warning="Native DLL. Start at low volume. Requires a supported Discord build.",url=base+"/"+name,
                sha256=sha(hosted))]
    (out/"external.json").write_text(json.dumps(index,indent=2))
    (out/archive.name).write_bytes(archive.read_bytes())
    paths = [out/"external.json",out/name,out/(digest+".dll"),out/archive.name]
    (out/"SHA256SUMS").write_bytes("".join(f"{checksum(f)}  {f.name}\n" for f in paths).encode())
    print("Repository output:",out)
print(archive, "\nNative SHA256:",digest)
