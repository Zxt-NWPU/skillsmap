import assert from 'node:assert/strict';
import { agentRequestRunId } from '../src/features/tutor/agent-request-id.ts';

assert.equal(await agentRequestRunId('synthetic-owner','synthetic-conversation','synthetic-key'),
  '2b59fcf3c8e4827dc8fcab2f5321c1bac3907696b25820ad38fbbbbb11939c3f');
assert.notEqual(await agentRequestRunId('synthetic-owner','synthetic-conversation','another-key'),
  await agentRequestRunId('synthetic-owner','synthetic-conversation','synthetic-key'));
assert.notEqual(await agentRequestRunId('another-owner','synthetic-conversation','synthetic-key'),
  await agentRequestRunId('synthetic-owner','synthetic-conversation','synthetic-key'));
console.log('PASS owner-scoped agent request identity; 0 model/search');
