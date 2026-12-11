"""Read-only public deployment verification; no credentials, no raw body logs."""
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
import urllib.error
from urllib.parse import urlsplit
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
KAREL="https://ai-coder.freshcrackers.cz"
CHAT="https://chat.freshcrackers.cz"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
opener=urllib.request.build_opener(NoRedirect())
def get(url):
    try:
        req=urllib.request.Request(url,headers={"Cache-Control":"no-cache","User-Agent":"Fresh-deployment-verification/1"})
        with opener.open(req,timeout=12) as res:
            return res.read(2_000_001)
    except Exception as exc:
        category="HTTP "+str(exc.code) if isinstance(exc,urllib.error.HTTPError) else type(exc).__name__
        print(urlsplit(url).hostname+urlsplit(url).path+": unavailable ("+category+")")
        return None
def check_health(origin,path):
    raw=get(origin+path)
    if raw is None:return
    try:
        result=json.loads(raw)
        version=result.get("version")
        safe=version if isinstance(version,str) and re.fullmatch(r"[a-zA-Z0-9.-]{1,80}",version) else "not-reported"
        print(origin+path+": ok="+str(result.get("ok") is True)+" version="+safe)
    except (ValueError,TypeError,AttributeError):print(origin+path+": invalid response")
def check_asset(path,base):
    relative="app/static/"+path
    raw=get(KAREL+"/static/"+path+"?v=deployment-check")
    if raw is None:return
    sha=hashlib.sha256(raw).hexdigest()
    candidate=(ROOT/relative).read_bytes()
    try:previous=subprocess.check_output(["git","show",base+":"+relative],cwd=ROOT,stderr=subprocess.DEVNULL)
    except (subprocess.CalledProcessError,OSError):previous=None
    print(path+": SHA256="+sha+" matches-pr="+str(raw==candidate)+" matches-base="+str(previous is not None and raw==previous))
    if raw!=candidate and raw!=previous:
        # Match only known, recent main-ancestor file contents. A mismatch
        # may be old bytes, proxy transformation, or an HTML error page.
        try:
            commits=subprocess.check_output(["git","log","--first-parent","-n","35","--format=%H",base,"--",relative],cwd=ROOT,text=True).splitlines()
            for commit in commits:
                old=subprocess.check_output(["git","show",commit+":"+relative],cwd=ROOT,stderr=subprocess.DEVNULL)
                if old==raw:
                    print(path+": exact historical match="+commit)
                    break
            else:print(path+": no historical byte match in checked commits")
        except (OSError,subprocess.CalledProcessError):print(path+": historical comparison unavailable")
def main():
    base=sys.argv[1] if len(sys.argv)>1 else "HEAD"
    if not re.fullmatch(r"(?:[a-fA-F0-9]{40}|HEAD)",base):raise ValueError("Invalid base")
    check_health(KAREL,"/healthz")
    check_health(CHAT,"/health")
    for path in ("workspace.css","karel-kanban.js","karel-fresh-chat.js"):
        check_asset(path,base)
    raw=get(CHAT+"/static/fresh-chat-connector.js?v=deployment-check")
    if raw is not None:print("Fresh Chat connector: error callback="+str(b"onError" in raw)+" renewal="+str(b"fresh-chat:renew" in raw))
if __name__=="__main__":main()
