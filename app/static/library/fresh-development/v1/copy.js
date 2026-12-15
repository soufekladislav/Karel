/* Reusable copy control for read-only text. */
(() => {
  document.addEventListener("click", async event => {
    const button=event.target.closest("[data-fresh-copy]");
    if(!button)return;
    const target=document.getElementById(button.dataset.freshCopy);
    if(!target)return;
    const value=typeof target.value==="string"?target.value:target.textContent;
    const status=document.getElementById(button.dataset.freshCopyStatus||"");
    try {
      if(!navigator.clipboard?.writeText)throw Error("Clipboard unavailable");
      await navigator.clipboard.writeText(value);
      if(status)status.textContent="Zkopírováno.";
    } catch {
      target.focus();if(typeof target.select==="function")target.select();
      if(status)status.textContent="Text je označený. Zkopíruj jej klávesovou zkratkou.";
    }
  });
})();
