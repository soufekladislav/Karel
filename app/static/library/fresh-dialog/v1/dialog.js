/* Fresh Dialog v1.0.0: lifecycle, no domain/API logic. */
(() => {
  "use strict";
  window.FreshDialog=Object.freeze({
    bind(dialog,{canClose=()=>true,onClose=()=>{}}={}){
      if(!(dialog instanceof HTMLDialogElement))throw Error("Fresh Dialog requires a native dialog.");
      const close=()=>{if(dialog.open&&canClose())dialog.close();};
      dialog.addEventListener("cancel",e=>{e.preventDefault();close();});
      dialog.querySelectorAll(".fresh-dialog-close").forEach(el=>el.addEventListener("click",close));
      dialog.addEventListener("close",onClose);
      return Object.freeze({open:()=>{if(!dialog.open)dialog.showModal();},close});
    }
  });
})();
