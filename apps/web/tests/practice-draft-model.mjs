import assert from 'node:assert/strict';
import {draftKey,readDraft,writeDraft} from '../src/features/assessment/practice-draft.ts';
import {completeResponses,responseMessage,responseLabel} from '../src/features/assessment/practice-forms.ts';
const storage=new Map();
globalThis.sessionStorage={getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)};
const key=draftKey('owner','goal','node','conversation');
const draft={question_id:'q',answer:'  原始答案\n  缩进  ',help_used:true};
writeDraft(key,draft);assert.deepEqual(readDraft(key),draft);
const options=[{option_id:'a',text:'甲'},{option_id:'b',text:'乙'}];
const items=[{item_id:'p',kind:'multiple_choice',prompt:'选择',options},{item_id:'t',kind:'text',prompt:'解释'}];
const responses=[{item_id:'t',answer:'  "你好"\n  保留缩进  '},{item_id:'p',answer:['b','a']}];
const complete=completeResponses(items,responses);
assert.deepEqual(complete,[{item_id:'p',answer:['a','b']},responses[0]],'Stable question/option order, original written text');
assert.deepEqual(JSON.parse(responseMessage(complete)),complete);
assert.equal(responseLabel(items[0],['a','b']),'甲；乙');
assert.equal(completeResponses(items,[{item_id:'p',answer:['x']},responses[0]]),undefined);
assert.equal(completeResponses(items,[{item_id:'p',answer:['a','a']},responses[0]]),undefined);
assert.equal(completeResponses(items,[responses[0]]),undefined);
assert.equal(completeResponses([{item_id:'b',kind:'boolean',prompt:'判断'}],[{item_id:'b',answer:false}])[0].answer,false);
assert.equal(completeResponses([{item_id:'b',kind:'boolean',prompt:'判断'}],[{item_id:'b',answer:'false'}]),undefined);
writeDraft(key,{...draft,responses:complete});assert.deepEqual(readDraft(key),{...draft,responses:complete});
storage.set(key,JSON.stringify({...draft,responses:[{item_id:'p',answer:{malformed:true}}]}));assert.equal(readDraft(key),undefined);
writeDraft(key,draft);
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
