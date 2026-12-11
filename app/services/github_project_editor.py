"""Edit full project Markdown, never a cached excerpt or default branch.
A distinct branch and PR are created only after explicit user submission.
"""
import base64
import re
import secrets
from urllib.parse import quote
from .github_connector import GitHubSyncError,validate_repository,choose_project_docs,_scrub_document,MAX_DOC_BYTES

SHA=re.compile(r"[0-9a-fA-F]{40}")
def repo_path(repo,owners):
    return "/repos/"+quote(validate_repository(repo,owners),safe="/")

def doc_path(path):
    if not isinstance(path,str) or len(path)>240 or not choose_project_docs([path]):
        raise GitHubSyncError("Dokument není v povoleném seznamu.")
    return path

def load(reader,repo,owners,path):
    path=doc_path(path)
    root=repo_path(repo,owners)
    info=reader._request("GET",root)
    if not isinstance(info,dict) or str(info.get("full_name","")).casefold()!=repo.casefold():
        raise GitHubSyncError("GitHub nevrátil správný repozitář.")
    branch=info.get("default_branch")
    if not isinstance(branch,str) or not branch or len(branch)>250:
        raise GitHubSyncError("Výchozí větev nelze ověřit.")
    ref=reader._request("GET",root+"/branches/"+quote(branch,safe=""))
    head=((ref or {}).get("commit") or {}).get("sha","")
    if not SHA.fullmatch(str(head)):raise GitHubSyncError("Výchozí commit nelze ověřit.")
    row=reader._request("GET",root+"/contents/"+quote(path,safe="/"),params={"ref":head})
    if not isinstance(row,dict) or row.get("type")!="file" or row.get("encoding")!="base64" or not SHA.fullmatch(str(row.get("sha",""))):
        raise GitHubSyncError("GitHub nevrátil platný dokument.")
    try:
        raw=base64.b64decode("".join(row["content"].split()),validate=True)
        body=raw.decode("utf-8")
    except (ValueError,TypeError,KeyError,AttributeError):raise GitHubSyncError("Dokument není platný UTF-8 text.") from None
    if len(raw)!=row.get("size") or len(raw)>MAX_DOC_BYTES:
        raise GitHubSyncError("Dokument je příliš rozsáhlý. Použij GitHub.")
    if body!=_scrub_document(body):
        raise GitHubSyncError("Dokument obsahuje možné přihlašovací údaje. Uprav jej přímo v GitHubu.")
    return {"path":path,"body":body,"sha":row["sha"],"head":head,"branch":branch}

def propose(reader,repo,owners,path,expected_sha,expected_head,body):
    if not isinstance(body,str) or len(body.encode("utf-8"))>MAX_DOC_BYTES or body!=_scrub_document(body):
        raise GitHubSyncError("Dokument je příliš rozsáhlý nebo obsahuje možné přihlašovací údaje.")
    current=load(reader,repo,owners,path)
    if current["sha"]!=expected_sha or current["head"]!=expected_head:
        raise GitHubSyncError("GitHub se mezitím změnil. Otevři aktuální dokument a porovnej rozepsané změny.")
    if body==current["body"]:return {"changed":False}
    root=repo_path(repo,owners)
    branch="karel/docs-"+secrets.token_hex(8)
    created=reader._request("POST",root+"/git/refs",data={"ref":"refs/heads/"+branch,"sha":current["head"]})
    if not isinstance(created,dict) or created.get("ref")!="refs/heads/"+branch:
        raise GitHubSyncError("GitHub nepotvrdil vytvoření pracovní větve.")
    try:
        change=reader._request("PUT",root+"/contents/"+quote(path,safe="/"),data={
            "message":"Karel: update project documentation","content":base64.b64encode(body.encode()).decode(),
            "sha":current["sha"],"branch":branch})
        if not isinstance(change,dict) or not SHA.fullmatch(str((change.get("commit") or {}).get("sha",""))):
            raise GitHubSyncError("GitHub nepotvrdil commit dokumentu.")
        verify=reader._request("GET",root+"/contents/"+quote(path,safe="/"),params={"ref":branch})
        if not isinstance(verify,dict) or verify.get("encoding")!="base64" or base64.b64decode("".join(verify.get("content","").split()),validate=True)!=body.encode():
            raise GitHubSyncError("GitHub nepotvrdil nový obsah.")
        pr=reader._request("POST",root+"/pulls",data={"title":"Karel: úprava projektové dokumentace","head":branch,"base":current["branch"],
            "body":"Explicitně vyžádaná úprava dokumentu "+path+". Zkontroluj změny před sloučením."})
        if not isinstance(pr,dict) or type(pr.get("number")) is not int or pr["number"]<=0:
            raise GitHubSyncError("GitHub nepotvrdil vytvoření PR.")
        return {"changed":True,"number":pr["number"],"url":"https://github.com/"+repo+"/pull/"+str(pr["number"])}
    except (GitHubSyncError,ValueError,TypeError,AttributeError):
        # Do not silently delete a branch if a request succeeded remotely.
        raise GitHubSyncError("Změnu se nepodařilo kompletně potvrdit. Zkontroluj pracovní větev "+branch+" v GitHubu, než pokus zopakuješ.") from None
