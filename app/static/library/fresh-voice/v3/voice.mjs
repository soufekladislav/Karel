/** Fresh Voice 3.0 – browser capture/playback, no provider credentials or voice model. */
export const MAX_SECONDS=60, MAX_TEXT=1000;
export function pcmWav(samples,rate){
  if(!Number.isFinite(rate)||rate<8000||rate>192000||samples.length/rate>MAX_SECONDS+0.1)throw Error('Nahrávka je příliš dlouhá.');
  const n=Math.min(MAX_SECONDS*16000,Math.floor(samples.length*16000/rate));
  if(n<1600)throw Error('Nahrávka je příliš krátká.');
  const b=new ArrayBuffer(44+2*n),d=new DataView(b);const tag=(i,s)=>[...s].forEach((v,j)=>d.setUint8(i+j,v.charCodeAt(0)));
  tag(0,'RIFF');d.setUint32(4,b.byteLength-8,true);tag(8,'WAVE');tag(12,'fmt ');d.setUint32(16,16,true);d.setUint16(20,1,true);d.setUint16(22,1,true);d.setUint32(24,16000,true);d.setUint32(28,32000,true);d.setUint16(32,2,true);d.setUint16(34,16,true);tag(36,'data');d.setUint32(40,n*2,true);
  for(let i=0;i<n;i++){const pos=i*rate/16000,j=Math.floor(pos),f=pos-j;const v=Math.max(-1,Math.min(1,(samples[j]||0)*(1-f)+(samples[Math.min(j+1,samples.length-1)]||0)*f));d.setInt16(44+2*i,Math.round(v*(v<0?32768:32767)),true);}
  return b;
}
export function splitText(value){
  const result=[];let text=String(value||'').trim();if(text.length>12000)throw Error('Text je příliš dlouhý k předčítání.');
  while(text.length>MAX_TEXT){let at=text.lastIndexOf(' ',MAX_TEXT);if(at<MAX_TEXT/2)at=MAX_TEXT;result.push(text.slice(0,at));text=text.slice(at).trim();}if(text)result.push(text);return result;
}
/** Caller must call record/play directly from an explicit user interaction. */
export function createVoice({transcribe,synthesize,onState=()=>{},env=window}){
  let serial=0,stream,rec,ctx,timer,ab,player,url,settlePlayback;let state='idle';
  const publish=(s,detail='')=>{state=s;onState(s,detail);};
  function release(){if(timer)env.clearTimeout(timer);timer=undefined;stream?.getTracks().forEach(t=>t.stop());stream=undefined;if(ctx){void ctx.close().catch(()=>{});ctx=undefined;} }
  function stop(){serial++;ab?.abort();ab=undefined;if(rec&&rec.state!=='inactive'){rec.onstop=null;try{rec.stop();}catch{}}rec=undefined;release();if(settlePlayback){settlePlayback();settlePlayback=undefined;}if(player){player.onended=null;player.onerror=null;player.pause();player.removeAttribute('src');player.load();player=undefined;}if(url){env.URL.revokeObjectURL(url);url=undefined;}publish('idle');}
  const supported=()=>Boolean(env.navigator?.mediaDevices?.getUserMedia&&env.MediaRecorder&&(env.AudioContext||env.webkitAudioContext));
  async function record(done){
    if(state!=='idle'&&state!=='error')return;
    if(!supported()){publish('error','Mikrofon v tomto prohlížeči není dostupný.');return;}
    const id=++serial;publish('permission');let chunks=[];
    try{
      const AC=env.AudioContext||env.webkitAudioContext;ctx=new AC();void ctx.resume().catch(()=>{});
      const mic=await env.navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true},video:false});
      if(id!==serial){mic.getTracks().forEach(t=>t.stop());return;}stream=mic;
      const MIME=['audio/webm;codecs=opus','audio/mp4','audio/webm'].find(t=>env.MediaRecorder.isTypeSupported(t));rec=new env.MediaRecorder(stream,MIME?{mimeType:MIME}:undefined);
      rec.ondataavailable=e=>{if(id===serial&&e.data.size)chunks.push(e.data);};
      rec.onerror=()=>{if(id===serial){stop();publish('error','Nahrávání se nepodařilo.');}};
      rec.onstop=async()=>{
        if(id!==serial)return;const local=ctx;const mime=rec?.mimeType;rec=undefined;if(timer)env.clearTimeout(timer);stream?.getTracks().forEach(t=>t.stop());stream=undefined;
        publish('transcribing');try{
          const bytes=await new Blob(chunks,{type:mime}).arrayBuffer();chunks=[];if(bytes.byteLength>8*1024*1024)throw Error('Nahrávka je příliš velká.');
          const decoded=await local.decodeAudioData(bytes);if(id!==serial)return;const wav=pcmWav(decoded.getChannelData(0),decoded.sampleRate);release();ab=new AbortController();const text=await transcribe(new Blob([wav],{type:'audio/wav'}),ab.signal);if(id!==serial)return;publish('idle');done(text);
        }catch(e){if(id===serial){release();publish('error',e?.message||'Přepis se nepodařil.');}}finally{if(id===serial)ab=undefined;}
      };
      rec.start();publish('recording');timer=env.setTimeout(finish,MAX_SECONDS*1000-250);
    }catch(e){if(id===serial){release();publish('error',e?.message||'Povol mikrofon nebo pokračuj textem.');}}
  }
  function finish(){if(rec?.state==='recording')rec.stop();}
  async function play(text){
    stop();const id=++serial;publish('preparing');try{
      for(const chunk of splitText(text)){
        if(id!==serial)return;ab=new AbortController();const blob=await synthesize(chunk,ab.signal);if(id!==serial)return;
        player=new env.Audio();url=env.URL.createObjectURL(blob);player.src=url;publish('playing');
        await new Promise((resolve,reject)=>{settlePlayback=resolve;player.onended=resolve;player.onerror=()=>reject(Error('Zvuk nelze přehrát.'));player.play().catch(()=>{if(id===serial)publish('blocked','Klepni na Přehrát zvuk.');});});
        if(id!==serial)return;settlePlayback=undefined;player.removeAttribute('src');player=undefined;env.URL.revokeObjectURL(url);url=undefined;
      }publish('idle');
    }catch(e){if(id===serial){stop();publish('error',e?.message||'Hlas není dostupný.');}}finally{if(id===serial)ab=undefined;}
  }
  function resume(){if(player&&state==='blocked'){void player.play().then(()=>publish('playing')).catch(()=>publish('blocked','Přehrávání blokuje prohlížeč.'));}}
  return {supported,record,finish,play,resume,stop};
}
