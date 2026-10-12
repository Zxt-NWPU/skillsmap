# Wiki compilation and lifecycle proposals

2026-10-12：编译器0.2.1增加仅服务器授权的私有工作来源分支，要求实际page_excerpt、内容版本及连续原句；状态working_draft/source_excerpt_unverified，领域公开和正式分支仍保留原审核条件。内容变化暂停，不认证知识或能力。A持久化与事务位于API private_wiki服务。

All functions in this package are offline pure functions. They return proposals
and validation results only. They do not authenticate, write, publish, restore,
or grant permissions.

## Internal current snapshot

The lifecycle protocol uses an authorized, minimized snapshot supplied by A:

```json
{
  "wiki_id": "wiki-user-a",
  "owner_id": "user-a",
  "visibility": "private",
  "version": 4,
  "history_cutoff": "2026-10-11T12:00:00Z",
  "items": [],
  "applied_proposal_ids": []
}
```

`version` is a nonnegative integer. Each current item has a stable `item_id`,
positive item `version`, `status`, matching `visibility` and evidence references
split into `learning_event_ids` and `knowledge_source_ids`. Private item owner
must equal the Wiki owner; domain items cannot carry a private owner ID.
Conflicting or duplicate item IDs invalidate the snapshot. A must authenticate
the owner and take this snapshot under its own read/transaction rules.

## `compile_wiki(context)`

The old `existing_wiki` call remains accepted. New callers may pass
`wiki_snapshot`, `base_wiki_version`, and its exact `history_cutoff`, alongside
the existing `events`, `knowledge_sources`, `candidates`, and
`authorization_context`. When a history cutoff is present, events missing valid
`recorded_at`/`occurred_at` timestamps or later than the cutoff are excluded;
candidate references to them are rejected. Future corrections do not leak into
an older cutoff.

Each change is still `{operation: "append_version", item: ...}`. New protocol
items carry `proposal_id`, `candidate_id`, `wiki_id`, `wiki_owner_id`,
`visibility`, `base_wiki_version`, `history_cutoff`, optional
`supersedes_item_id` plus `supersedes_item_version`, and `evidence_bindings`.
The latter records source/event versions when supplied; absent versions remain
`null`/unknown. The event reference namespace and knowledge-source reference
namespace stay separate. Conflicts, corrections, and model error hypotheses
remain pending review; earlier items are never overwritten.

With a full `wiki_snapshot`, its shape, owner, version, and cutoff are checked
before compilation. `base_wiki_version` must equal the snapshot version.
Legacy callers without the new snapshot keep the original entry point, but
their proposals do not have enough identity/version bindings for lifecycle
validation until A supplies the new snapshot.

## Lifecycle functions

* `validate_wiki_snapshot(snapshot)` returns `ok`, `needs_input`, or
  `needs_review`, with stable reason codes for missing fields, invalid versions,
  owner/visibility mismatch, and duplicate/conflicting item identities.
* `validate_wiki_proposal_binding(proposal_item, current_wiki)` returns
  `accepted`, `expired`, `conflict`, `duplicate`, or `needs_input`. `accepted`
  means the exact Wiki identity, owner, visibility, base version, history
  cutoff, correction target and item version are current. It is not a write or
  a review decision.
* `propose_wiki_invalidation_updates(current_wiki, events=...,
  knowledge_sources=..., authorization_context=...)` returns per-item
  `pause_for_review`, `pause_and_recompile`, or `propose_withdrawal` actions.
  It preserves item/version/reference history. A reference missing from the
  supplied snapshot is reported as unknown and never treated as revoked.
  Explicit event/source revocation, event correction, duplicate identity, and
  source content-version drift have distinct reason codes. `unreachable` is an
  access state: it proposes pause/recompile for review and does not assert that
  source content is false or withdrawn.
* `propose_wiki_restore(current_wiki, item_id=...,
  base_wiki_version=..., events=..., knowledge_sources=...,
  authorization_context=...)` returns `proposal_ready`, `blocked`, `conflict`,
  `expired`, `needs_review`, or `needs_input`. It checks current permission,
  evidence status/version, a later correction or conflict, and current consent
  for domain items derived from personal events. A ready result proposes only a
  new pending-review version; it does not reactivate or publish the old row.
  Explicitly revoked/false current consent blocks restoration; absent consent
  data returns `needs_input`.

Every lifecycle result contains `write_performed: false` and a method version.
Snapshots omitting source/event versions do not imply that references are
current; they produce `needs_input`/review results for restore or
invalidation decisions.

## A's transaction and review order

1. Authenticate the owner, resolve Wiki identity/visibility, and fetch current
   items, sources and authorized events at one history cutoff.
2. Call `compile_wiki` for an append proposal. Show conflicts, pending status,
   citations, and basis versions in the review UI; never describe compilation
   as saved or published.
3. Before saving, lock/re-read the Wiki and call
   `validate_wiki_proposal_binding`. Recheck permission, source/event state,
   consent, proposal idempotency, and both base version and correction-target
   item version in the same transaction. Append a new item version and keep the
   prior version.
4. When an event is corrected or a source is revoked/changed, call
   `propose_wiki_invalidation_updates`; A records an append-only pause or
   withdrawal decision only after current authorization/review. Missing source
   data is displayed as “unknown / refresh required,” not deleted evidence.
5. For recovery, call `propose_wiki_restore`, present the reason and new
   citations, then require current human/domain review. Under the write lock,
   repeat permission, consent, current-version and evidence checks before
   appending the pending restore version. A revoked personal-data consent can
   never be resurrected by restoring an old row.

Stale proposals should prompt refresh/recompile. Same-version conflicting
claims should remain visible for human resolution. A failed transaction must
leave both existing items and evidence history unchanged. No artificial
semantic-quality label is produced; domain knowledge review remains a human
responsibility.

The versioned simulated lifecycle examples are in
`data/fixtures/member-b-wiki-lifecycle-v2.json`; all are marked
`pending_expert_review`. They are protocol regression examples, not evidence of
real Wiki accuracy or user learning benefit.

2026-10-11收尾：未知事件当前状态阻止恢复并使既有条目待复核；领域快照公开学习事件ID被拒绝，受限引用的当前同意/脱敏须重新确认。所有输出仍是待审提案，不产生写入。
