/* Karel adapter: only authorization-aware transport, not Kanban UI. */
(() => {
  "use strict";
  const source=document.getElementById("dev-sync-context");
  if(!source||!window.FreshKanban)return;
  const board=document.getElementById("dev-kanban");
  const project="/projects/"+encodeURIComponent(source.dataset.project)+"/github/";
  const base=project+"board/";
  const editUrl=number=>project+"issues/"+encodeURIComponent(number)+"/edit";
  async function request(url,options={}){
    const res=await fetch(url,{credentials:"same-origin",cache:"no-store",...options});
    const data=await res.json().catch(()=>({ok:false,error:"Server nevrátil platnou odpověď. Ověř přihlášení."}));
    if(!res.ok||!data.ok)throw Error(data.error||data.detail||"Operace nebyla potvrzena.");
    return data;
  }
  const post=(path,payload)=>request(base+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  const work=payload=>post("work",{repository:source.dataset.repository,...payload});
  function show(root,text){
    root.replaceChildren();
    for(const line of text.split(/\n+/)){
      const p=document.createElement("p");
      for(const token of line.split(/(https:\/\/github\.com\/[A-Za-z0-9._/-]+)/g)){
        if(token.startsWith("https://github.com/")){
          const a=document.createElement("a");
          a.href=token;a.target="_blank";a.rel="noopener noreferrer";a.textContent=token;
          p.append(a);
        }else p.append(token);
      }
      root.append(p);
    }
  }
  const controls=document.getElementById("dev-review-actions");
  controls?.addEventListener("click",async event=>{
    const op=event.target.dataset.reviewOp;
    if(!op)return;
    const result=document.getElementById("dev-review-result");
    const output=result.querySelector('[role="status"]');
    result.hidden=false;result.open=true;
    controls.querySelectorAll("button").forEach(b=>b.disabled=true);
    output.textContent="Ověřuji aktuální zdroje…";
    try{show(output,(await work({op})).output);}
    catch(error){output.textContent=error.message;}
    finally{controls.querySelectorAll("button").forEach(b=>b.disabled=false);}
  });
  function detailActions(root,issue,perform){
    if(source.dataset.review!=="1")return;
    const bar=document.createElement("div"),output=document.createElement("div");
    bar.className="dev-dialog-actions";output.className="dev-dialog-body";
    output.setAttribute("role","status");root.append(bar,output);
    const button=(parent,title,action,primary=false)=>{
      const b=document.createElement("button");
      b.type="button";b.className="btn small "+(primary?"primary":"secondary");
      b.textContent=title;b.addEventListener("click",action);parent.append(b);
    };
    function start(op){
      perform(async()=>{
        output.textContent="Ověřuji GitHub…";
        try{
          const result=await work({op,number:issue.number,revision:issue.revision});
          if(!result.work){
            show(output,result.output);
            if(result.suggestion==="testing"&&issue.can_move)
              button(output,"Přesunout do testování",()=>start("testing"));
            return;
          }
          const plan=result.work;
          show(output,[plan.label,...Object.entries(plan.arguments).map(([k,v])=>k+" · "+v)].join("\n"));
          const choices=document.createElement("div");choices.className="dev-dialog-actions";output.append(choices);
          button(choices,"Potvrdit provedení",()=>perform(async()=>{
            output.textContent="Ověřuji výsledek…";
            try{
              const response=await work({op:"confirm",number:issue.number,id:plan.request_id,token:result.approval_token,confirmed:true});
              return {reload:true,message:response.output};
            }finally{output.replaceChildren();}
          }),true);
          button(choices,"Zrušit",()=>output.replaceChildren());
        }catch(error){output.textContent=error.message;}
      });
    }
    button(bar,"Kontrola realizace",()=>start("inspect"));
    if(issue.repository.toLowerCase()==="soufekladislav/karel"&&issue.can_edit){
      if(issue.can_move)button(bar,"Spustit realizaci",()=>start("run"),true);
      button(bar,"Historie operací",()=>start("runs"));
      button(bar,"Zastavit vývoj",()=>start("stop"));
    }
  }
  window.FreshKanban.mount({source,board,sourceName:"GitHub",itemName:"Issue",transport:{
    editUrl,detailActions,
    load:(number,repo,signal)=>request(base+"issue/"+encodeURIComponent(number)+"?repository="+encodeURIComponent(repo),{headers:{"Accept":"application/json"},signal}),
    save:(number,repo,body)=>request(editUrl(number),{method:"POST",headers:{"Accept":"application/json","X-Karel-Repository":repo},body}),
    move:async payload=>{
      const controller=new AbortController();
      const timer=setTimeout(()=>controller.abort(),45000);
      try{
        return await request(base+"move",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload),signal:controller.signal});
      }catch(error){
        if(controller.signal.aborted)throw Error("Vypršel čas čekání na GitHub.");
        if(error instanceof TypeError)throw Error("Spojení se serverem se přerušilo.");
        throw error;
      }finally{clearTimeout(timer);}
    },
    refresh:payload=>post("refresh",payload)
  }});
})();
