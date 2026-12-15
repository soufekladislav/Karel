// Build-time only: install npm dependencies from the host lockfile before running.
// This never runs on Exon at request time or in the browser.
import {readFileSync,statSync,copyFileSync,mkdirSync,renameSync,rmSync,existsSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {resolve,dirname,join} from 'node:path';
import {fileURLToPath} from 'node:url';
const here=dirname(fileURLToPath(import.meta.url));
const [nodeModules,output,cacheDir]=process.argv.slice(2).map(p=>resolve(p));
if(!nodeModules||!output||!cacheDir)throw Error('Usage: build-assets.mjs NODE_MODULES OUTPUT CACHE_DIR');
const pin=JSON.parse(readFileSync(join(here,'assets.json'),'utf8'));
const ok=(path,entry)=>existsSync(path)&&statSync(path).size===entry.bytes&&createHash('sha256').update(readFileSync(path)).digest('hex')===entry.sha256;
mkdirSync(cacheDir,{recursive:true});mkdirSync(output,{recursive:true});
for(const [name,entry] of Object.entries(pin.assets)){
  let path;
  if(entry.npm_path){path=join(nodeModules,entry.npm_path);}
  else {
    path=join(cacheDir,name);
    if(!ok(path,entry)){
      const tmp=path+'.part';rmSync(tmp,{force:true});
      try{execFileSync('curl',['--fail','--location','--retry','2','--connect-timeout','20','--max-time','240','--output',tmp,entry.url],{stdio:'inherit'});
        if(!ok(tmp,entry))throw Error('Fresh Voice checksum mismatch: '+name);
        renameSync(tmp,path);
      }finally{rmSync(tmp,{force:true});}
    }
  }
  if(!ok(path,entry))throw Error('Fresh Voice checksum mismatch: '+name);
  copyFileSync(path,join(output,name));
}
for(const name of ['worker.js','assets.json','JIRKA-MODEL-CARD.txt','ONNX-LICENSE.txt','ESPEAK-COPYING.txt','PIPER-WASM-BUILD.md','THIRD-PARTY.md'])copyFileSync(join(here,name),join(output,name));
console.log('Fresh Voice '+pin.version+' verified: '+Object.keys(pin.assets).length+' pinned static assets');
