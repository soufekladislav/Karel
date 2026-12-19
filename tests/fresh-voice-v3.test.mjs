import {test} from 'node:test';import assert from 'node:assert/strict';
import {pcmWav,splitText} from '../app/static/library/fresh-voice/v3/voice.mjs';
test('PCM output is bounded and mono 16 kHz',()=>{const out=pcmWav(new Float32Array(48000).fill(.25),48000);const d=new DataView(out);assert.equal(out.byteLength,32044);assert.equal(d.getUint32(24,true),16000);assert.equal(d.getUint16(22,true),1);assert.throws(()=>pcmWav(new Float32Array(48000*61),48000));});
test('chunk boundaries cover text without truncating',()=>{const input='česká řeč '.repeat(350).trim();const chunks=splitText(input);assert.ok(chunks.every(x=>x.length<=1000));assert.equal(chunks.join(' '),input);assert.throws(()=>splitText('a'.repeat(12001)));});
