export type FreshVoiceState = {activeId:string|null; errorId:string|null; error:string};
export type FreshVoice = {
  supported:boolean;
  toggle(id:string,text:string,lang?:string):void;
  stop(id?:string):void;
  getSnapshot():FreshVoiceState;
  subscribe(listener:()=>void):()=>void;
};
export function splitSpeech(text:string,limit?:number):string[];
export function createFreshVoice(synthesis:SpeechSynthesis|undefined,Utterance:typeof SpeechSynthesisUtterance|undefined,defaultLang?:string):FreshVoice;
