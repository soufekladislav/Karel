(() => {
  "use strict";
  const board=document.getElementById("dev-kanban");
  if(!board)return;
  const message=document.getElementById("dev-board-message");
  const filter=document.getElementById("dev-milestone-filter");
  const sync=document.getElementById("dev-sync");
  const base="/projects/"+board.dataset.project+"/github/board/";
  let moving=null,busy=false;
  function notify(s){message.textContent=s;}
  function lock(value){busy=value;board.setAttribute("aria-busy",String(value));if(sync)sync.disabled=value;board.querySelectorAll(".dev-move").forEach(s=>s.disabled=value);}
  function counts(){
    board.querySelectorAll(".dev-lane").forEach(lane=>{
      const cards=lane.querySelectorAll(".dev-issue");
      lane.querySelector("h3 small").textContent=String([...cards].filter(c=>!c.hidden).length);
      let empty=lane.querySelector(".dev-empty");
      if(!empty){empty=document.createElement("p");empty.className="dev-empty";empty.textContent="Bez položek";lane.append(empty);}
      empty.hidden=[...cards].some(c=>!c.hidden);
    });
  }
  function applyFilter(){
    board.querySelectorAll(".dev-issue").forEach(el=>{el.hidden=!!filter.value&&el.dataset.milestone!==filter.value;});
    counts();
  }
  filter.addEventListener("change",applyFilter);
  async function post(path,payload){
    const res=await fetch(base+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload),credentials:"same-origin",cache:"no-store"});
    const data=await res.json().catch(()=>({ok:false,error:"Server nevrátil platnou odpověď."}));
    if(!res.ok||!data.ok)throw Error(data.error||"GitHub operaci nepotvrdil.");
    return data;
  }
  async function move(card,lane){
    if(busy||board.dataset.write!=="1"||!card||card.draggable!==true||!lane||card.closest(".dev-lane")===lane)return;
    lock(true);notify("Zapisuji změnu do GitHubu…");
    try{
      const data=await post("move",{number:Number(card.dataset.number),lane:lane.dataset.lane});
      if(data.refresh_required){notify(data.message);return;}
      lane.append(card);
      const old=card.querySelector("summary .dev-board-state");
      if(old)old.textContent=data.status;
      else {const small=document.createElement("small");small.className="dev-board-state";small.textContent=data.status;card.querySelector("summary").append(small);}
      const select=card.querySelector(".dev-move");
      if(select){
        select.replaceChildren(new Option("Vyber stav",""));
        board.querySelectorAll(".dev-lane").forEach(l=>{if(l!==lane)select.add(new Option(l.querySelector("h3").firstChild.textContent.trim(),l.dataset.lane));});
      }
      applyFilter();notify("GitHub potvrdil změnu: #"+card.dataset.number+" · "+data.status);
    }catch(error){notify(error.message+" Karta zůstala na původním místě.");}
    finally{lock(false);}
  }
  board.addEventListener("dragstart",e=>{
    const card=e.target.closest(".dev-issue");
    if(busy||!card||card.draggable!==true||e.target.closest("a,select,button,input")){e.preventDefault();return;}
    moving=card;e.dataTransfer.setData("text/plain",card.dataset.number);e.dataTransfer.effectAllowed="move";
  });
  board.addEventListener("dragover",e=>{const lane=e.target.closest(".dev-lane");if(moving&&!busy&&lane){e.preventDefault();lane.classList.add("dev-drop");e.dataTransfer.dropEffect="move";}});
  board.addEventListener("dragleave",e=>{const lane=e.target.closest(".dev-lane");if(lane&&!lane.contains(e.relatedTarget))lane.classList.remove("dev-drop");});
  board.addEventListener("drop",e=>{const lane=e.target.closest(".dev-lane");if(!moving||!lane)return;e.preventDefault();const card=moving;moving=null;board.querySelectorAll(".dev-drop").forEach(el=>el.classList.remove("dev-drop"));move(card,lane);});
  board.addEventListener("dragend",()=>{moving=null;board.querySelectorAll(".dev-drop").forEach(el=>el.classList.remove("dev-drop"));});
  board.addEventListener("change",e=>{if(!e.target.matches(".dev-move"))return;const lane=[...board.querySelectorAll(".dev-lane")].find(l=>l.dataset.lane===e.target.value);e.target.value="";move(e.target.closest(".dev-issue"),lane);});
  async function refresh(force=false){
    if(board.dataset.refresh!=="1"||busy||moving||document.hidden||(!force&&board.querySelector("details[open]")))return;
    lock(true);notify("Kontroluji synchronizaci GitHubu…");
    try{const data=await post("refresh",{force});if(data.refreshed){location.reload();return;}notify(data.message||"GitHub snímek je aktuální v rámci pětiminutového intervalu.");}
    catch(error){notify("Synchronizace selhala: "+error.message);}
    finally{lock(false);}
  }
  if(sync)sync.addEventListener("click",()=>refresh(true));
  applyFilter();
  if(board.dataset.refresh==="1"){refresh();setInterval(()=>refresh(),300000);}
})();
