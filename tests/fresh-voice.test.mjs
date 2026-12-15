import test from "node:test";
import assert from "node:assert/strict";
import {createFreshVoice, splitSpeech} from "../app/static/library/fresh-voice/v1/voice.mjs";
const local = {lang:"cs-CZ",localService:true};
function fixture(voices=[local]) {
  const spoken = [];
  let cancels = 0;
  const synth = {getVoices:()=>voices,speak:u=>spoken.push(u),cancel:()=>cancels++};
  class Utterance { constructor(text){this.text=text;} }
  const voice = createFreshVoice(synth,Utterance);
  return {voice,spoken,cancels:()=>cancels};
}
test("short text uses local Czech voice and completes",()=>{
  const {voice,spoken}=fixture();
  const states=[];const off=voice.subscribe(()=>states.push(voice.getSnapshot()));
  voice.toggle("user","Ahoj.");
  assert.equal(voice.getSnapshot().activeId,"user");
  assert.equal(spoken[0].text,"Ahoj.");assert.equal(spoken[0].voice,local);
  spoken[0].onend();
  assert.equal(voice.getSnapshot().activeId,null);
  assert.equal(states.at(-1).error,"");off();
});
test("switch and stop ignore stale browser events",()=>{
  const {voice,spoken,cancels}=fixture();
  voice.toggle("a","Jedna ".repeat(100));const stale=spoken[0];
  voice.toggle("b","Druhá.");
  stale.onend();stale.onerror();
  assert.equal(spoken.length,2);assert.equal(voice.getSnapshot().activeId,"b");
  voice.stop("a");assert.equal(voice.getSnapshot().activeId,"b");
  voice.toggle("b","Druhá.");assert.equal(voice.getSnapshot().activeId,null);
  assert.equal(cancels(),2);spoken[1].onend();assert.equal(spoken.length,2);
});
test("long text drains sequentially without losing content",()=>{
  const text="Příliš žluťoučký kůň. ".repeat(70).trim();
  const {voice,spoken}=fixture();voice.toggle("a",text);
  for(let i=0;i<spoken.length;i++)spoken[i].onend();
  assert.ok(spoken.length>1);assert.equal(spoken.map(u=>u.text).join(" "),text);
  assert.equal(voice.getSnapshot().activeId,null);
  assert.equal(splitSpeech("😀".repeat(150)).join(""),"😀".repeat(150));
});
test("no cloud fallback, missing support, errors reset",()=>{
  const {voice,spoken}=fixture([{lang:"cs-CZ",localService:false}]);
  voice.toggle("a","Ahoj");assert.equal(spoken.length,0);assert.equal(voice.getSnapshot().errorId,"a");
  const unavailable=createFreshVoice(undefined,undefined);
  assert.equal(unavailable.supported,false);unavailable.toggle("b","Ahoj");assert.equal(unavailable.getSnapshot().errorId,"b");
  const f=fixture();f.voice.toggle("a","Ahoj");f.spoken[0].onerror();assert.equal(f.voice.getSnapshot().activeId,null);assert.equal(f.voice.getSnapshot().errorId,"a");
  f.voice.stop("a");assert.equal(f.voice.getSnapshot().error,"");
});
