import assert from 'node:assert/strict';
import {mergeExecutionTraces} from '../src/features/tutor/execution-display.ts';

// Synthetic returned reasoning only; no model requests or personal data.
const generation={stage:'generation',attempt:1,status:'running',codes:[],reasoning_text:'合成：从目标开始安排先修内容。'};
const second={...generation,attempt:2,status:'passed',reasoning_text:'合成：复查后补充练习内容。'};
const parent={max_model_calls:6,model_calls:2,steps:[generation]};
const child={max_model_calls:6,model_calls:3,steps:[{...generation,status:'passed',codes:['coverage']},second]};
const original=JSON.stringify([parent,child]);
const merged=mergeExecutionTraces(parent,child,child);
assert.equal(merged.steps.length,2,'Copied parent/child traces must render once');
assert.equal(merged.steps[0].status,'passed','Latest job status replaces the copied pending status');
assert.equal(merged.steps[1].reasoning_text,second.reasoning_text,'A different returned round must remain visible');
assert.equal(JSON.stringify([parent,child]),original,'UI merge must not alter stored records');
const independent={...child,steps:[{...generation,reasoning_text:'合成：另一角色正在核对来源。'}]};
assert.equal(mergeExecutionTraces(parent,independent).steps.length,2,'Distinct returned text in the same stage/attempt must survive');
assert.equal(mergeExecutionTraces(null,undefined),undefined);
console.log('PASS execution display: copied traces, actual rounds, status updates and immutable history; 0 model/search');
