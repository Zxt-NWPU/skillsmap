import assert from 'node:assert/strict';
import {draftKey,readDraft,writeDraft} from '../src/features/assessment/practice-draft.ts';
const storage=new Map();
globalThis.sessionStorage={getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)};
const key=draftKey('owner','goal','node','conversation');
const draft={question_id:'q',answer:'  原始答案\n  缩进  ',help_used:true};
writeDraft(key,draft);assert.deepEqual(readDraft(key),draft);
for (const dimensions of [['other','goal','node','conversation'],['owner','other','node','conversation'],
                         ['owner','goal','other','conversation'],['owner','goal','node','other']]) {
  assert.equal(readDraft(draftKey(...dimensions)),undefined,'No other account/node/thread draft is restored');
}
writeDraft(key);assert.equal(readDraft(key),undefined);
storage.set(key,'broken');assert.equal(readDraft(key),undefined);
storage.set(key,JSON.stringify({...draft,help_used:'false'}));assert.equal(readDraft(key),undefined);
writeDraft('',draft);assert.equal(storage.has(''),false);
globalThis.sessionStorage={getItem:()=>{throw Error('blocked');},setItem:()=>{throw Error('blocked');},removeItem:()=>{throw Error('blocked');}};
assert.equal(readDraft(key),undefined);writeDraft(key,draft);writeDraft(key);
console.log('PASS: exact draft, account/goal/node/thread scope, deletion, corrupt and unavailable tab storage');
