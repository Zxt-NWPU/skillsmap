# graph_generation

api.generate_candidate(request, *, provider=None, materials=None,
reviewed_claims=None) returns the shared PatchCandidate. With no provider, it
returns only a deterministic goal node marked source_missing / semantic=pending.
It does not create a generic curriculum.

The optional OpenAI-compatible JSON provider is in provider.py and uses only
the Python standard library. Live calls require explicit environment opt-in:

    SKILLSMAP_MODEL_ENABLED=1
    SKILLSMAP_MODEL_ENDPOINT=https://host/v1/chat/completions
    SKILLSMAP_MODEL_NAME=<model>
    SKILLSMAP_MODEL_API_KEY=<provided outside the repository>

Optional bounded settings are SKILLSMAP_MODEL_TIMEOUT_SECONDS,
SKILLSMAP_MODEL_MAX_RETRIES (0..3), and SKILLSMAP_MODEL_CALL_BUDGET (1..10).
The budget counts HTTP attempts, including retries. The default is six
attempts per provider instance. No endpoint or key values enter reports/log
messages; credential-like strings in task data are redacted before sending.

Example:

    from skillsmap_algorithms.graph_generation.provider import provider_from_environment
    from skillsmap_algorithms.graph_generation.api import generate_candidate

    provider = provider_from_environment()
    candidate = generate_candidate(
        algorithm_request,
        provider=provider,
        materials=[{"source_ref": source_ref, "text": already_read_public_text}],
    )

materials is an internal algorithm argument, not AlgorithmRequest. The provider
gets only the structured goal, boundary, graph and caller-supplied materials.
It cannot fetch URLs or read files. Private-marked materials are rejected.
Returned source metadata must match a supplied SourceRef exactly. Unknown
fields/references, empty graph output, invalid JSON and contract failures are
rejected. Transport failure degrades to the target-only skeleton; malformed
model output does not masquerade as a generated graph.

Provider claim_checks are untrusted self-reports. Independently reviewed
claims must be passed separately by an authorized caller. A review record
marked review_kind=simulated remains pending. is_test_fixture providers always
return mock / pending.

2026-10-05 A integration: provider constructors accept optional `response_schemas` keyed by task. Configured tasks use JSON schema; default tasks retain JSON object. Schemas are copied, never semantic approval. A supplies a small decoding projection for local Ollama and validates the full contract afterward. Cloud compatibility is untested.
