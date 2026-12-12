"""Write the selected GitHub Projects v2 status, never a parallel local task.

Caller must enforce local ACL and explicit administrative token scope.
Only live-verified project item/repository/status field IDs reach a mutation.
"""
from .github_connector import GitHubSyncError
from .github_workspace import STATUS

ITEM_QUERY = """
query($id:ID!) {
  node(id:$id) { ... on ProjectV2Item {
    id project { id }
    content { __typename ... on Issue { number repository { nameWithOwner } } }
    fieldValues(first:100) { nodes {
      ... on ProjectV2ItemFieldSingleSelectValue {
        name optionId field { ... on ProjectV2SingleSelectField { id name options { id name } } }
      }
    } }
  } }
}
"""
BOARD_QUERY = """
query($id:ID!) {
  node(id:$id) { ... on ProjectV2 {
    id fields(first:100) { nodes { ... on ProjectV2SingleSelectField { id name options { id name } } } }
  } }
}
"""
UPDATE_QUERY = """
mutation($project:ID!, $item:ID!, $field:ID!, $option:String!) {
  updateProjectV2ItemFieldValue(input:{projectId:$project,itemId:$item,fieldId:$field,value:{singleSelectOptionId:$option}}) {
    projectV2Item { id }
  }
}
"""


def graphql(reader, query, variables):
    result = reader._request("POST", "graphql", data={"query":query,"variables":variables})
    if not isinstance(result,dict) or result.get("errors") or not isinstance(result.get("data"),dict):
        raise GitHubSyncError("GitHub odmítl změnu nebo ověření Projects v2. Zkontroluj oprávnění tokenu.")
    return result["data"]


def membership(snapshot, repo, number):
    found=[]
    selected=snapshot.get("selected_board_id")
    for board in snapshot.get("projects_v2",[]):
        if selected and board.get("id")!=selected:continue
        for item in board.get("items",[]):
            if (item.get("number")==number and str(item.get("repository") or "").casefold()==repo.casefold()
                and board.get("id") and item.get("id")):
                found.append((board["id"],item["id"]))
    return list(dict.fromkeys(found))


def move_issue(reader, snapshot, repo, number, lane):
    if (snapshot.get("partial") or {}).get("projects"):
        raise GitHubSyncError("Neúplný snímek GitHub Projects. Nejdříve obnov synchronizaci.")
    candidates = membership(snapshot, repo, number)
    if len(candidates)!=1:
        raise GitHubSyncError("Issue nemá jednoznačnou kartu v připojeném GitHub Projectu. Přiřaď ji k jednomu boardu v GitHubu.")
    project_id,item_id=candidates[0]
    item=graphql(reader,ITEM_QUERY,{"id":item_id}).get("node") or {}
    content=item.get("content") or {}
    if (item.get("id")!=item_id or (item.get("project") or {}).get("id")!=project_id or
        content.get("__typename")!="Issue" or content.get("number")!=number or
        str((content.get("repository") or {}).get("nameWithOwner") or "").casefold()!=repo.casefold()):
        raise GitHubSyncError("Karta už neodpovídá aktuálnímu repozitáři a Issue. Obnov synchronizaci.")
    board=graphql(reader,BOARD_QUERY,{"id":project_id}).get("node") or {}
    fields=[f for f in (board.get("fields") or {}).get("nodes",[]) if f and str(f.get("name") or "").casefold() in ("status","stav")]
    if board.get("id")!=project_id or len(fields)!=1:
        raise GitHubSyncError("GitHub Project nemá jednoznačné pole Status / Stav.")
    field=fields[0]
    options=[o for o in field.get("options",[]) if STATUS.get(str(o.get("name") or "").strip().casefold())==lane]
    if len(options)!=1:
        raise GitHubSyncError("Tento sloupec nemá jednoznačný odpovídající stav v GitHub Projectu.")
    option=options[0]
    # Compare the live status to the status the user saw in the selected
    # board. Never silently overwrite a change made directly on GitHub.
    cached_item = next(i for b in snapshot.get("projects_v2", [])
                       if b.get("id") == project_id
                       for i in b.get("items", []) if i.get("id") == item_id)
    cached_fields = cached_item.get("fields") or {}
    cached_values = {str(v).strip().casefold() for k,v in cached_fields.items()
                     if str(k).strip().casefold() == field["name"].strip().casefold() and v}
    live_values = [v for v in (item.get("fieldValues") or {}).get("nodes", [])
                   if v and (v.get("field") or {}).get("id") == field["id"]]
    if len(cached_values) > 1 or len(live_values) > 1:
        raise GitHubSyncError("Stav karty není jednoznačný. Obnov synchronizaci.")
    current_option_id = live_values[0].get("optionId") if live_values else None
    current_options = [o for o in field["options"] if o.get("id") == current_option_id] if current_option_id else []
    if current_option_id and len(current_options) != 1:
        raise GitHubSyncError("Aktuální stav GitHubu nelze ověřit. Obnov synchronizaci.")
    live_status = str(current_options[0]["name"]).strip().casefold() if current_options else ""
    if (next(iter(cached_values), "") != live_status):
        raise GitHubSyncError("Stav karty se v GitHubu mezitím změnil. Obnov synchronizaci a přesun potvrď znovu.")
    if current_option_id == option["id"]:
        return {"board_id":project_id,"item_id":item_id,"field":field["name"],"status":option["name"]}
    # No automatic Issue close/reopen: board status and issue state are distinct.
    result=graphql(reader,UPDATE_QUERY,{"project":project_id,"item":item_id,"field":field["id"],"option":option["id"]})
    if ((result.get("updateProjectV2ItemFieldValue") or {}).get("projectV2Item") or {}).get("id")!=item_id:
        raise GitHubSyncError("GitHub nepotvrdil zápis. Obnov data před dalším pokusem.")
    verified=graphql(reader,ITEM_QUERY,{"id":item_id}).get("node") or {}
    values=(verified.get("fieldValues") or {}).get("nodes",[])
    if not any(v and (v.get("field") or {}).get("id")==field["id"] and v.get("optionId")==option["id"] for v in values):
        raise GitHubSyncError("Zápis nelze zpětně ověřit. Obnov data před dalším pokusem.")
    return {"board_id":project_id,"item_id":item_id,"field":field["name"],"status":option["name"]}
