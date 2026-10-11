# Graph generation and revision replay

`api.generate_candidate()` and revision functions are provider-independent
algorithms. With no provider they preserve the source-missing skeleton and do
not create a generated curriculum. Candidate structure passing does not make
semantic review pass.

The only supported live model route is the API's server-injected
`WorkBuddyGraphProvider`: JSON generation and repair use
`provider=workbuddy`, `model=deepseek-v4.1-flash` through the loopback proxy.
The algorithms package itself has no model, search, environment, or URL-fetch
client. `provider.py` contains only pure safety helpers such as response-shape
validation and secret redaction.

Callers supply already-read `materials`; this module does not fetch URLs or
read files. Material references are bound to caller-supplied source snapshots.
Search results are summaries and remain unverified. `reviewed_claims` and
provider self-checks are not trusted semantic approval; candidates stay
pending until an authorized human review or a configured independent source
exists.

The former generic OpenAI-compatible endpoint and its
`SKILLSMAP_MODEL_*` settings are retired. To restore a different model route,
recover its implementation from committed Git history and review it before
adding a supported provider. Historical reports remain readable and are not
rewritten to the current provider identity.
