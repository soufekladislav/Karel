export const MAX_SECONDS:number, MAX_TEXT:number;
export function pcmWav(samples:Float32Array,rate:number):ArrayBuffer;
export function splitText(value:string):string[];
export type VoiceState='idle'|'permission'|'recording'|'transcribing'|'preparing'|'playing'|'blocked'|'error';
export function createVoice(options:{transcribe:(blob:Blob,signal:AbortSignal)=>Promise<string>;synthesize:(text:string,signal:AbortSignal)=>Promise<Blob>;onState?:(state:VoiceState,detail?:string)=>void;env?:Window}):{supported:()=>boolean;record:(done:(text:string)=>void)=>Promise<void>;finish:()=>void;play:(text:string)=>Promise<void>;resume:()=>void;stop:()=>void};
