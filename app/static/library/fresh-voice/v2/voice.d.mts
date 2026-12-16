export type FreshVoiceState = {activeId:string|null;errorId:string|null;error:string;status:string;readiness:"idle"|"preparing"|"ready"|"error"};
export type FreshVoice = {
  supported:boolean;
  prepare():Promise<boolean>;
  toggle(id:string,text:string|(()=>Promise<string>),lang?:string):void;
  stop(id?:string):void;
  getSnapshot():FreshVoiceState;
  subscribe(listener:()=>void):()=>void;
};
export function splitSpeech(text:string,limit?:number):string[];
export function createFreshVoice(options:{workerUrl:string; AudioContext:typeof AudioContext|undefined; Worker:typeof Worker|undefined}):FreshVoice;
