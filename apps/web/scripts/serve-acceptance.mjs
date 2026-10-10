// Manual acceptance UI; connects only to the separately approved loopback test API.
import { createServer } from "vite";
import { fileURLToPath } from "node:url";

const server = await createServer({
  configFile: false,
  root: fileURLToPath(new URL("../", import.meta.url)),
  server: {
    host: "127.0.0.1",
    port: 5175,
    strictPort: true,
    proxy: {
      "/api": { target: "http://127.0.0.1:8002", changeOrigin: false },
      "/__test__": { target: "http://127.0.0.1:8002", changeOrigin: false },
    },
  },
});
await server.listen();
console.log("Acceptance UI: http://127.0.0.1:5175/?start=account");
for (const signal of ["SIGINT", "SIGTERM"])
  process.on(signal, async () => {
    await server.close();
    process.exit(0);
  });
