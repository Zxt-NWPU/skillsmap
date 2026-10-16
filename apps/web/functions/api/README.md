# API proxy

`[[path]].js` preserves the API path, cookies, CSRF headers and response streams.
It replaces untrusted forwarding headers and never follows backend redirects.
HTML fallback/gateway responses become explicit JSON 503 errors instead of API successes.
Run `npm run verify:cloud-proxy` from `apps/web` for offline regression tests.
