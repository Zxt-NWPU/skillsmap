# Cloudflare Pages Functions

Only `/api` and `/api/*` use the backend proxy. Other requests remain static.
The backend URL and shared proxy secret are server-side bindings, never Vite variables.
See [deployment instructions](../../../docs/部署运维/Cloudflare与Railway部署.md).
