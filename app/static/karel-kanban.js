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
  window.FreshKanban.mount({source,board,sourceName:"GitHub",itemName:"Issue",transport:{
    editUrl,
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
