(() => {
  "use strict";
  function mount({board,source,transport,sourceName="Zdroj",itemName="Úkol"}){
  if(!source||source.dataset.freshKanbanMounted==="1")return;
  source.dataset.freshKanbanMounted="1";
  const byId=id=>document.getElementById(id);
  const message=byId("dev-board-message"),filter=byId("dev-milestone-filter"),sync=byId("dev-sync");
  const dialog=byId("dev-issue-dialog"),detailData=byId("dev-dialog-data"),detailMessage=byId("dev-dialog-message");
  const moveForm=byId("dev-dialog-move"),editForm=byId("dev-dialog-edit");
  const editToggle=byId("dev-dialog-edit-toggle"),fullEdit=byId("dev-dialog-full-edit"),github=byId("dev-dialog-github");
  source.querySelectorAll("time[datetime]").forEach(el=>{const d=new Date(el.dateTime);if(!isNaN(d))el.textContent=new Intl.DateTimeFormat("cs-CZ",{dateStyle:"short",timeStyle:"short"}).format(d);});
  const pending=new Set();
  let moving=null,busy=false,activeCard=null,activeIssue=null,detailRequest=null,requestId=0,dirty=false,navigating=false;
  // Do not let an in-flight automatic refresh interrupt a navigation.
  document.addEventListener('click',e=>{const a=e.target.closest('a[href]');if(!e.defaultPrevented&&a&&a.origin===location.origin&&!a.target&&!a.hasAttribute('download')&&a.href.split('#')[0]!==location.href.split('#')[0]&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey&&!e.altKey)navigating=true;});
  document.addEventListener('submit',e=>{if(!e.defaultPrevented)navigating=true;});
  window.addEventListener('pagehide',()=>{navigating=true;detailRequest?.abort();});
  window.addEventListener('pageshow',()=>{navigating=false;});
  function notify(s){message.textContent=s;}
  function dialogNotify(s){if(detailMessage)detailMessage.textContent=s;}
  function lock(value,showBusy=true){
    busy=value;if(board&&showBusy)board.setAttribute("aria-busy",String(value));
    if(sync)sync.disabled=value||pending.size>0;
    dialog?.querySelectorAll("button,input,textarea,select").forEach(s=>s.disabled=value);
  }
  function counts(){
    board.querySelectorAll(".dev-lane").forEach(lane=>{
      const cards=[...lane.querySelectorAll(".dev-issue")],visible=cards.filter(c=>!c.hidden);
      lane.querySelector("h3 small").textContent=String(visible.length);
      lane.querySelector(".dev-empty").hidden=visible.length>0;
    });
  }
  function applyFilter(){
    if(!board)return;
    board.querySelectorAll(".dev-issue").forEach(el=>{el.hidden=!!filter?.value&&el.dataset.milestone!==filter.value;});
    counts();
  }
  const laneFor=key=>[...board.querySelectorAll(".dev-lane")].find(l=>l.dataset.lane===key);
  filter?.addEventListener("change",applyFilter);
  byId("dev-lane-jump")?.addEventListener("change",e=>{
    const lane=laneFor(e.target.value);
    if(lane)board.scrollTo({left:board.scrollLeft+lane.getBoundingClientRect().left-board.getBoundingClientRect().left,behavior:"smooth"});
  });
  function setText(id,value){byId(id).textContent=value||"—";}
  function formatDate(s){const d=new Date(s);return s&&!isNaN(d)?new Intl.DateTimeFormat("cs-CZ",{dateStyle:"short",timeStyle:"short"}).format(d):s||"—";}
  function syncCard(card,issue){
    const title=card.querySelector(".dev-open-issue");
    title.querySelector("strong").textContent=issue.title;title.title=issue.title;
    title.setAttribute("aria-label","Otevřít "+itemName+" #"+issue.number+": "+issue.title);
    const meta=card.querySelector(".dev-card-meta");
    meta.querySelectorAll(".dev-card-warning,.dev-card-closed").forEach(x=>x.remove());
    if(issue.status_conflict||issue.state==="closed"){
      const tag=document.createElement("small");tag.className=issue.status_conflict?"dev-card-warning":"dev-card-closed";
      tag.textContent=issue.status_conflict?"Konflikt":"Uzavřeno";meta.append(tag);
    }
    const assignees=card.querySelector(".dev-card-assignees");
    assignees.textContent=(issue.assignees||[]).join(", ");assignees.hidden=!assignees.textContent;
    card.draggable=issue.can_move&&board.dataset.write==="1";
    card.dataset.milestone=issue.milestone?String(issue.milestone):"__none";
    const lane=laneFor(issue.lane);if(lane&&card.closest(".dev-lane")!==lane)lane.append(card);
    applyFilter();
  }
  const extension=byId("dev-detail-extension");
  function editMode(on){
    if(extension)extension.hidden=on||!extension.childElementCount;
    editForm.hidden=!on;editToggle.hidden=on||!activeIssue?.can_edit;
    moveForm.hidden=on||!activeIssue?.can_move||activeCard.closest(".dev-lane").dataset.lane!==activeIssue.lane;
    dirty=false;
    if(on){
      editForm.elements.title.value=activeIssue.title;
      editForm.elements.body.value=activeIssue.body||"";
      editForm.elements.state.value=activeIssue.state;
      editForm.elements.revision.value=activeIssue.revision;
      editForm.elements.title.focus();
    }else{
      editForm.reset();editForm.elements.revision.value="";
    }
  }
  function renderComments(issue){
    const root=byId("dev-dialog-comments");root.replaceChildren();
    byId("dev-dialog-comment-count").textContent=Number.isInteger(issue.comment_count)?"("+issue.comment_count+")":"";
    if(!Array.isArray(issue.comments)){root.textContent="Komentáře se nepodařilo načíst. Otevři detail ve zdroji.";return;}
    if(!issue.comments.length){root.textContent="Bez komentářů.";return;}
    if(issue.comment_count>issue.comments.length){
      const note=document.createElement("p");note.textContent="Zobrazeno prvních "+issue.comments.length+" komentářů. Celou historii najdeš ve zdroji.";root.append(note);
    }
    for(const c of issue.comments){
      const article=document.createElement("article");article.className="dev-dialog-comment";
      const head=document.createElement("small");head.textContent=(c.author||"Neznámý autor")+" · "+formatDate(c.created_at);
      const body=document.createElement("div");body.className="dev-comment-body";body.textContent=c.body||"";
      article.append(head,body);root.append(article);
    }
  }
  function renderDetail(issue){
    activeIssue=issue;
    setText("dev-dialog-heading","#"+issue.number+" · "+issue.title);
    setText("dev-dialog-repo",issue.repository+" · živá data: "+sourceName);
    setText("dev-dialog-lane",issue.status_conflict?"Konflikt štítků":issue.lane_label);
    setText("dev-dialog-state",issue.state==="closed"?"Uzavřené":"Otevřené");
    setText("dev-dialog-assignees",(issue.assignees||[]).join(", "));
    setText("dev-dialog-milestone",issue.milestone_title||"Bez release");
    setText("dev-dialog-labels",(issue.labels||[]).join(", "));
    setText("dev-dialog-updated",formatDate(issue.updated_at));
    byId("dev-dialog-body").innerHTML=issue.body_html||"<p>Bez popisu.</p>";
    renderComments(issue);
    moveForm.elements.lane.value=issue.lane;
    fullEdit.href=transport.editUrl(issue.number);
    fullEdit.hidden=!issue.can_edit;
    github.href=issue.url;github.hidden=false;
    if(extension){
      extension.replaceChildren();
      transport.detailActions?.(extension,issue,async action=>{
        if(busy||dirty||issue!==activeIssue||!dialog.open||!editForm.hidden)return;
        lock(true);
        let receipt="";
        try{
          const result=await action();
          receipt=result?.message||"";
          if(result?.reload){
            const data=await transport.load(issue.number,board.dataset.repository,detailRequest.signal);
            syncCard(activeCard,data.issue);
            renderDetail(data.issue);
          }
          if(receipt)dialogNotify(receipt);
        }catch(error){
          dialogNotify((receipt?receipt+" Obnov detail. ":"")+error.message);
        }finally{lock(false);}
      });
    }
    detailData.hidden=false;editMode(false);
    if(issue.status_conflict)dialogNotify("Rozporné pracovní štítky. Oprav je ve všech nastaveních Issue.");
    else if(activeCard.closest(".dev-lane").dataset.lane!==issue.lane)dialogNotify(sourceName+" už má jiný pracovní stav. Zavři detail a obnov nástěnku před přesunem.");
  }
  async function loadDetail(card){
    detailRequest?.abort();detailRequest=new AbortController();
    const id=++requestId;
    dialogNotify("Načítám aktuální "+itemName+" ze zdroje…");detailData.hidden=true;
    editToggle.hidden=fullEdit.hidden=github.hidden=true;
    try{
      const data=await transport.load(Number(card.dataset.number),board.dataset.repository,detailRequest.signal);
      if(id!==requestId||!dialog.open)return;
      dialogNotify("");renderDetail(data.issue);
    }catch(error){if(id===requestId&&dialog.open&&error.name!=="AbortError")dialogNotify(error.message+" Detail nebyl načten ze zdroje.");}
  }
  function openDetail(card){
    if(pending.has(card))return;
    if(busy){notify("Probíhá synchronizace, otevři kartu po dokončení.");return;}
    activeCard=card;activeIssue=null;dirty=false;
    setText("dev-dialog-heading",itemName+" #"+card.dataset.number);
    setText("dev-dialog-repo",board.dataset.repository);
    dialogControl.open();loadDetail(card);
  }
  const dialogControl=dialog?window.FreshDialog.bind(dialog,{canClose:()=>!busy&&(!dirty||window.confirm("Zahodit neuložené změny?")),onClose:()=>{
    detailRequest?.abort();++requestId;
    const card=activeCard;activeCard=activeIssue=null;dirty=false;
    extension?.replaceChildren();
    detailData.hidden=true;editForm.reset();editForm.elements.revision.value="";
    byId("dev-dialog-body").replaceChildren();byId("dev-dialog-comments").replaceChildren();
    ["dev-dialog-heading","dev-dialog-repo","dev-dialog-lane","dev-dialog-state","dev-dialog-assignees","dev-dialog-milestone","dev-dialog-labels","dev-dialog-updated","dev-dialog-comment-count"].forEach(id=>byId(id).textContent="");
    fullEdit.removeAttribute("href");github.removeAttribute("href");
    dialogNotify("");card?.querySelector(".dev-open-issue")?.focus({preventScroll:true});
  }}):null;
  board?.addEventListener("click",e=>{const button=e.target.closest(".dev-open-issue");if(button)openDetail(button.closest(".dev-issue"));});
  editToggle?.addEventListener("click",()=>editMode(true));
  byId("dev-dialog-cancel-edit")?.addEventListener("click",()=>{if(!dirty||window.confirm("Zahodit neuložené změny?"))editMode(false);});
  editForm?.addEventListener("input",()=>dirty=true);
  editForm?.addEventListener("change",()=>dirty=true);
  editForm?.addEventListener("submit",async e=>{
    e.preventDefault();if(busy||!activeIssue?.can_edit||!activeCard)return;
    const card=activeCard,issue=activeIssue,body=new FormData(editForm);
    lock(true);dialogNotify("Ukládám obsah do zdroje…");
    try{
      const data=await transport.save(issue.number,board.dataset.repository,body);
      syncCard(card,data.issue);dirty=false;
      renderDetail({...data.issue,comments:issue.comments,comment_count:issue.comment_count});
      dialogNotify(data.message||sourceName+" potvrdil uložení.");
      notify(sourceName+" potvrdil uložení "+itemName+" #"+issue.number+".");
    }catch(error){dialogNotify(error.message+" Rozepsané změny zůstaly ve formuláři.");}
    finally{lock(false);}
  });
  async function move(card,lane){
    if(busy||board.dataset.write!=="1"||!card||card.draggable!==true||!lane||card.closest(".dev-lane")===lane)return false;
    const origin=card.closest(".dev-lane"),next=card.nextSibling;
    const inDialog=dialog?.open&&activeCard===card;
    const id="#"+card.dataset.number;
    const saving="Ukládám "+id+" · "+sourceName+"…";
    const badge=document.createElement("small");
    badge.className="dev-saving";badge.textContent=saving;
    card.querySelector(".dev-move-error")?.remove();
    pending.add(card);card.draggable=false;card.setAttribute("aria-busy","true");
    card.append(badge);(lane.querySelector(".dev-lane-description")||lane.querySelector("h3")).after(card);applyFilter();
    if(sync)sync.disabled=true;
    notify(saving);
    if(inDialog){lock(true);dialogNotify(saving);}
    try{
      const data=await transport.move({number:Number(card.dataset.number),lane:lane.dataset.lane,expected:origin.dataset.lane,repository:board.dataset.repository});
      const msg=data.refresh_required?data.message+" Obnov přehled.":sourceName+" potvrdil přesun "+id+" · "+data.status+(data.message?" · "+data.message:"");
      notify(msg);
      if(inDialog){
        await loadDetail(card);
        if(activeIssue?.lane===lane.dataset.lane)dialogNotify(msg);
      }
      return true;
    }catch(error){
      // A lost response can also mean a partial write. Never retry silently.
      origin.insertBefore(card,next?.parentNode===origin?next:origin.querySelector(".dev-empty"));
      applyFilter();
      const msg="Přesun "+id+" nepotvrzen. "+error.message+" Obnov přehled.";
      const warning=document.createElement("small");
      warning.className="dev-card-warning dev-move-error";
      warning.textContent="Nepotvrzeno · obnov přehled";card.append(warning);
      notify(msg);if(inDialog)dialogNotify(msg);return false;
    }finally{
      pending.delete(card);badge.remove();card.removeAttribute("aria-busy");card.draggable=true;
      if(inDialog)lock(false);
      if(sync)sync.disabled=busy||pending.size>0;
    }
  }
  moveForm?.addEventListener("submit",e=>{e.preventDefault();if(!activeCard||!activeIssue?.can_move||dirty)return;move(activeCard,laneFor(moveForm.elements.lane.value));});
  board?.addEventListener("dragstart",e=>{
    const card=e.target.closest(".dev-issue");
    if(busy||!card||card.draggable!==true||e.target.closest("a,select,input,textarea")){e.preventDefault();return;}
    moving=card;e.dataTransfer.setData("text/plain",card.dataset.number);e.dataTransfer.effectAllowed="move";
  });
  board?.addEventListener("dragover",e=>{const lane=e.target.closest(".dev-lane");if(moving&&!busy&&lane){e.preventDefault();lane.classList.add("dev-drop");e.dataTransfer.dropEffect="move";}});
  board?.addEventListener("dragleave",e=>{const lane=e.target.closest(".dev-lane");if(lane&&!lane.contains(e.relatedTarget))lane.classList.remove("dev-drop");});
  board?.addEventListener("drop",e=>{const lane=e.target.closest(".dev-lane");if(!moving||!lane)return;e.preventDefault();const card=moving;moving=null;board.querySelectorAll(".dev-drop").forEach(el=>el.classList.remove("dev-drop"));move(card,lane);});
  board?.addEventListener("dragend",()=>{moving=null;board.querySelectorAll(".dev-drop").forEach(el=>el.classList.remove("dev-drop"));});
  async function refresh(force=false){
    if(source.dataset.refresh!=="1"||navigating||busy||pending.size||moving||dialog?.open||document.hidden||(!force&&(document.querySelector("main details[open]")||document.activeElement?.matches("input,textarea,select"))))return;
    lock(true,false);if(force||source.dataset.empty==="1")notify("Načítám data ze zdroje…");
    try{const data=await transport.refresh({force});if(data.refreshed){if(!navigating&&!dialog?.open)location.reload();return;}notify(force?(data.message||"Snímek byl nedávno obnoven."):"");}
    catch(error){notify("Synchronizace selhala: "+error.message);}
    finally{lock(false);}
  }
  if(sync)sync.addEventListener("click",()=>refresh(true));
  if(board)applyFilter();
  if(source.dataset.refresh==="1"&&(source.dataset.auto==="1"||source.dataset.empty==="1")){refresh();if(source.dataset.auto==="1")setInterval(()=>refresh(),300000);}
  }
  window.FreshKanban=Object.freeze({mount});
})();
