"""GitHub notifications and review branch for compatibility changes."""
from pathlib import Path
import base64, hashlib, json, os, re, subprocess, sys
from discord import OUT, PIN, github, read, validated

def gh(*args,body=None):
    cmd=["gh",*args]
    if body is not None:
        cmd+=["--input","-"]
    return subprocess.check_output(cmd,input=json.dumps(body).encode() if body is not None else None).decode()

def api(path,body=None):
    return json.loads(gh("api",path,body=body))

def fingerprint(source):
    # Compare the public prefix used by booster.cpp, ignoring Rust documentation.
    text=re.sub(r"//[^\n]*","",source)
    version=re.search(r"pub const ABI_VERSION:\s*u32\s*=\s*(\d+)",text)
    fields=re.search(r"pub struct Api\s*\{(.*?)pub observe_draw\s*:",text,re.S)
    if not version or not fields:
        return "unknown"
    return hashlib.sha256((version[1]+re.sub(r"\s+","",fields[1])).encode()).hexdigest()

def issue(title,message):
    # Check closed issues too. A maintainer can acknowledge a change once.
    titles=gh("issue","list","--state","all","--limit","500","--json","title","--jq",".[].title")
    if title in titles.splitlines():
        print("Already tracked:",title)
        return
    print(gh("issue","create","--title",title,"--body",message))

def sunbird():
    project="repos/sunbird-tools/sunbird"
    tag=api(project+"/releases/latest")["tag_name"]
    if not re.fullmatch(r"v?\d+\.\d+\.\d+",tag):
        raise ValueError("Unexpected Sunbird release tag")
    source=api(project+"/contents/crates/runtime/src/native.rs?ref="+tag)
    actual=fingerprint(base64.b64decode(source["content"]).decode())
    print("Sunbird",tag,"native ABI prefix",actual)
    matches=actual==Path("ci/sunbird-abi.txt").read_text().strip()
    github(tag=tag,abi="known" if matches else "changed")
    if not matches:
        issue("Review native API for Sunbird "+tag,
              f"The native API prefix changed or could not be recognized in [{tag}](https://github.com/sunbird-tools/sunbird/blob/{tag}/crates/runtime/src/native.rs). Check ABI_VERSION, Api through query, and native loading. Review booster.cpp before updating ci/sunbird-abi.txt.")

def discord_ticket(ok):
    new=validated(read(OUT/"latest.json"))
    v=new["version"]
    label=v+"-"+new["sha256"][:12]
    repo=os.environ["GITHUB_REPOSITORY"]
    base="repos/"+repo
    run="https://github.com/"+repo+"/actions/runs/"+os.environ["GITHUB_RUN_ID"]
    if not ok:
        issue("Compatibility check failed for Discord "+label,
              f"[Check the run]({run}). No release was published. Review download, profile matches, calling conventions and tests. A reissued or older build also requires manual review.")
        return
    branch="compat/discord-"+label
    parent=os.environ["GITHUB_SHA"]
    if api(base+"/commits/main")["sha"]!=parent:
        raise RuntimeError("main changed during analysis. Retry the workflow.")
    if not api(base+"/git/matching-refs/heads/"+branch):
        change=[]
        for name in ("profiles.json","volume-booster.js",str(PIN.as_posix())):
            change.append(dict(path=name,mode="100644",type="blob",content=Path(name).read_text(encoding="utf-8")))
        tree=api(base+"/git/trees",dict(base_tree=api(base+"/git/commits/"+parent)["tree"]["sha"],tree=change))
        commit=api(base+"/git/commits",dict(message="Prepare compatibility profile for Discord "+v,
                                             tree=tree["sha"],parents=[parent]))
        api(base+"/git/refs",dict(ref="refs/heads/"+branch,sha=commit["sha"]))
    link=f"https://github.com/{repo}/compare/main...{branch}?expand=1"
    issue("Review Discord "+label,
          f"[Review changes and open a pull request]({link}) · [Windows tests and test build]({run})\n\n"
          "The analyzer found a candidate. Check function identities and calling conventions, then test in a voice call at low output volume. Verify User Volume, unchanged Stream Volume and return below 200%. Merge only after validation. A new plugin version on main triggers a release.")

if __name__=="__main__":
    if sys.argv[1]=="sunbird":
        sunbird()
    elif sys.argv[1]=="pending":
        name=validated(read(OUT/"latest.json"))
        label=name["version"]+"-"+name["sha256"][:12]
        titles=gh("issue","list","--state","open","--limit","500","--json","title","--jq",".[].title")
        github(pending=str("Review Discord "+label in titles.splitlines()).lower())
    elif sys.argv[1]=="report":
        discord_ticket(sys.argv[2]=="success")
    else:
        raise SystemExit(2)
