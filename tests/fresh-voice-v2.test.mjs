import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createFreshVoice,splitSpeech} from '../app/static/library/fresh-voice/v2/voice.mjs';
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function fixture(){
  const requests=[],nodes=[],workers=[];let resumes=0;
  class Worker {constructor(){workers.push(this);} postMessage(data){requests.push(data);} terminate(){} }
  class AudioContext {state='suspended';destination={};resume(){resumes++;this.state='running';return Promise.resolve();}createBuffer(){return {copyToChannel(){}};}createBufferSource(){const node={connect(){},disconnect(){},start(){nodes.push(node);},stop(){node.stopped=true;}};return node;}}
  const voice=createFreshVoice({workerUrl:'/static/worker.js',Worker,AudioContext});
  const answer=(i,extra={})=>workers.at(-1).onmessage({data:{id:requests[i].id,type:'audio',pcm:new Float32Array([0.3,0.2]),sampleRate:22050,...extra}});
  return {voice,requests,nodes,workers,answer,get resumes(){return resumes;}};
}
test('short chunks preserve text and surrogate pairs',()=>{const text='Příliš žluťoučký kůň úpěl ďábelské ódy. '.repeat(30)+'🙂'.repeat(140); const chunks=splitSpeech(text);assert.ok(chunks.every(x=>x.length<=180&&!/[\uD800-\uDBFF]$/u.test(x)));assert.ok(chunks.length>1);});
test('audio context starts in click, requests are local, old results ignored and stop works',async()=>{const f=fixture();f.voice.toggle('a','Pozdrav');assert.equal(f.resumes,1);await tick();assert.equal(f.requests[0].text,'Pozdrav');f.voice.toggle('b','Odpověď');await tick();f.answer(0);await tick();assert.equal(f.nodes.length,0);f.answer(1);await tick();assert.equal(f.nodes.length,1);assert.equal(f.voice.getSnapshot().activeId,'b');f.voice.toggle('b','Odpověď');assert.equal(f.nodes[0].stopped,true);assert.equal(f.voice.getSnapshot().activeId,null);});
test('chunks play in order and finish; prefetch is bounded',async()=>{const f=fixture();const text='Ahoj. '.repeat(70);const chunks=splitSpeech(text);f.voice.toggle('a',text);await tick();assert.equal(f.requests.length,1);for(let i=0;i<chunks.length;i++){f.answer(i);await tick();assert.equal(f.nodes.length,i+1);assert.equal(f.requests.length,Math.min(i+2,chunks.length));f.nodes[i].onended();await tick();}assert.equal(f.voice.getSnapshot().activeId,null);});
test('failure is visible and subsequent click can retry',async()=>{const f=fixture();f.voice.toggle('a','Ahoj');await tick();f.answer(0,{error:'Test error'});await tick();assert.equal(f.voice.getSnapshot().error,'Test error');f.voice.toggle('a','Ahoj');await tick();assert.equal(f.workers.length,2);f.answer(1);await tick();assert.equal(f.nodes.length,1);});
test('missing audio capability fails without generating network activity',()=>{const voice=createFreshVoice({workerUrl:'/static/worker.js'});assert.equal(voice.supported,false);voice.toggle('a','Ahoj');assert.equal(voice.getSnapshot().errorId,'a');});
test('one click unlocks sound before asynchronous article text and cancels stale load',async()=>{
  const f=fixture();let resolve;const pending=new Promise(r=>resolve=r);f.voice.toggle('article',()=>pending);
  assert.equal(f.resumes,1);assert.equal(f.voice.getSnapshot().status,'Načítám článek…');assert.equal(f.requests.length,0);
  resolve('Zpráva z článku');await tick();assert.equal(f.requests[0].text,'Zpráva z článku');f.answer(0);await tick();assert.equal(f.nodes.length,1);
  f.voice.stop();let stale;f.voice.toggle('old',()=>new Promise(r=>stale=r));f.voice.stop();stale('Starý článek');await tick();assert.equal(f.requests.length,1);
});
test('article load error is shown without a second click or a hidden retry',async()=>{
  const f=fixture();f.voice.toggle('article',()=>Promise.reject(Error('Článek nedostupný')));await tick();assert.equal(f.voice.getSnapshot().error,'Článek nedostupný');assert.equal(f.requests.length,0);
});

test('warmup is single, silent, survives stop and ready worker is reused',async()=>{
  const f=fixture();const p=f.voice.prepare();assert.equal(f.voice.prepare(),p);assert.equal(f.voice.getSnapshot().readiness,'preparing');
  assert.equal(f.resumes,0);assert.equal(f.requests.length,1);assert.equal(f.requests[0].type,'prepare');f.voice.stop();
  f.answer(0,{type:'ready'});assert.equal(await p,true);assert.equal(f.nodes.length,0);assert.equal(f.voice.getSnapshot().readiness,'ready');
  assert.equal(await f.voice.prepare(),true);assert.equal(f.requests.length,1);f.voice.toggle('a','Pozdrav');assert.equal(f.resumes,1);await tick();f.answer(1);await tick();assert.equal(f.nodes.length,1);assert.equal(f.workers.length,1);f.voice.stop();
});
test('warmup failure is silent, readiness error and explicit recovery possible',async()=>{
  const f=fixture();const p=f.voice.prepare();f.answer(0,{type:'error',error:'Chybí model'});assert.equal(await p,false);assert.equal(f.voice.getSnapshot().readiness,'error');assert.equal(f.voice.getSnapshot().error,'');
  const retry=f.voice.prepare();f.answer(1,{type:'ready'});assert.equal(await retry,true);assert.equal(f.workers.length,2);
});
test('article load failure preserves a ready worker',async()=>{
  const f=fixture();const p=f.voice.prepare();f.answer(0,{type:'ready'});await p;
  f.voice.toggle('article',()=>Promise.reject(Error('Článek nedostupný')));await tick();assert.equal(f.voice.getSnapshot().readiness,'ready');assert.equal(f.voice.getSnapshot().error,'Článek nedostupný');assert.equal(f.workers.length,1);
});
