"""Build the catalog bundle and check every release asset against its references."""
from pathlib import Path
import hashlib, json, os, re, subprocess, sys, zipfile

os.chdir(Path(__file__).resolve().parents[1])
repo=os.getenv("GITHUB_REPOSITORY","BasteArima/sunbird-volume-booster")
source=Path("volume-booster.js").read_text(encoding="utf-8")
version=re.search(r"^// @version (\d+\.\d+\.\d+)$",source,re.M)[1]
base=f"https://github.com/{repo}/releases/download/v{version}"
out=Path("dist/release")/version

def require(test):
    if not test:
        raise ValueError("Inconsistent release files")

def verify(folder):
    name="volume-booster.js"
    entry,=json.loads((folder/"external.json").read_bytes())
    require(entry["name"]=="volume-booster" and entry["platform"]=="windows-x86_64")
    require(entry["version"]==version and entry["url"]==base+"/"+name)
    js=(folder/name).read_bytes()
    require(hashlib.sha256(js).hexdigest()==entry["sha256"])
    dll,=folder.glob("*.dll")
    h=hashlib.sha256(dll.read_bytes()).hexdigest()
    require(dll.name==h+".dll")
    require(js==source.replace("__DLL_HASH__",h).replace("__DLL_URL__",base+"/"+dll.name).encode())
    archive=folder/f"volume-booster-{version}-win64.zip"
    with zipfile.ZipFile(archive) as z:
        require(z.testzip() is None and z.read("plugins/"+name)==js)
        require(z.read("native/"+dll.name)==dll.read_bytes())
        require(z.read("Install.ps1")==Path("Install.ps1").read_bytes())
        supported=json.loads(z.read("supported.json"))
        require(supported==[dict(version=p["version"],app=p["app"]["sha256"],media=p["media"]["sha256"])
                            for p in json.loads(Path("profiles.json").read_bytes())])
    expected={"external.json",name,dll.name,archive.name}
    require({f.name for f in folder.iterdir()}==expected|{"SHA256SUMS"})
    checksums=(folder/"SHA256SUMS").read_text().splitlines()
    require(sorted(checksums)==sorted(hashlib.sha256((folder/n).read_bytes()).hexdigest()+"  "+n for n in expected))
    print("Verified",version,dll.name)

if __name__=="__main__":
    if len(sys.argv)>1:
        verify(Path(sys.argv[1]))
    else:
        subprocess.run([sys.executable,"build.py","--app",".checks/app","--base-url",base],check=True)
        subprocess.run(["node","test-js.cjs",out/"volume-booster.js"],check=True)
        verify(out)
        if os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"],"a") as f:
                print("version="+version,file=f)
