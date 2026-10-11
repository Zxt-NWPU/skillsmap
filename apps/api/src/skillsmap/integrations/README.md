# API integrations

## Current network route

`Settings` and `AIRuntime` accept only `ai_provider=workbuddy` and
`search_provider=workbuddy`. Text, JSON, image understanding, and ordinary web
search use the loopback WorkBuddy proxy. Model identity is
`workbuddy/deepseek-v4.1-flash`; search is WorkBuddy ordinary search, not the
official DeepSeek search API. Legacy GLM, direct DeepSeek, Tavily, generic
OpenAI-compatible model settings, and `member_b_model` mode are rejected.
There is no automatic provider fallback or transport retry.

`workbuddy_proxy.py` is the local upstream bridge. `ai_provider.py` keeps
timeouts, process lock, per-operation model/search budgets, cancellation,
redacted WorkBuddy failure categories, and rejects redirects or non-loopback
model endpoints. Ordinary search results remain unverified summaries.

`algorithm_adapter.py` selects explicit `mock`, `member_b_offline`, or
`member_b_live` modes. Offline mode makes no model or network calls. The live
mode creates `WorkBuddyGraphProvider` and `ContractJSONProvider`; it does not
accept a browser-selected model or endpoint. `member_b_model` is retired and
fails explicitly.

## Candidate review

`candidate_reviews.py` preserves the existing candidate-bound review,
signature verification, and authorized human review. The former GLM
independent reviewer has no runtime factory. WorkBuddy self-check is not an
independent reviewer. With no independent source, model candidates stay
pending without a signature or publication authorization; historical reports
and signatures remain readable as their original records.

## Other preserved boundaries

`member_b_algorithm.py` maps authorized business snapshots to proposal-only B
algorithms. `source_urls.py` normalizes and rejects unsafe URLs but does not
fetch them. `process_permit.py` provides same-machine admission locking.
`ContractJSONProvider` performs bounded structural repair and checks
cancellation; it never grants semantic approval.

Historical GLM, official DeepSeek, Tavily, and native-search reports describe
older runs and are not current connection instructions. The active local
setup is documented in [WorkBuddy proxy and search guide](../../../../../docs/部署运维/WorkBuddy反向代理接入与搜索实测.md).
