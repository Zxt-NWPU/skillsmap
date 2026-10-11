import { learningAdviceFixture } from "./learning-advice-fixture.mjs";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { layoutFixture, accountFixture } from "./map-performance-fixture.mjs";
const label = process.env.SKILLSMAP_PERF_LABEL || "current";
if (!/^[a-z0-9-]+$/.test(label)) throw new Error("Invalid report label");
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const out = "../../artifacts/reports/map-performance-20261006";
await mkdir(out, { recursive: true });
const report = {
  label,
  environment: {
    browser: browser.version(),
    platform: process.platform,
    viewport: "1600x1000",
    reduced_motion: false,
    headless: true,
  },
  layout: [],
  ui: [],
  errors: [],
};
try {
  const page = await browser.newPage({
    viewport: { width: 1600, height: 1000 },
    reducedMotion: "no-preference",
  });
  await page.route("**/api/v1/**", (route) =>
    route.fulfill({
      json: {
        user: null,
        enabled: false,
        text_ready: false,
        vision_ready: false,
        search_ready: false,
      },
    }),
  );
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  for (const shape of ["details", "chain"])
    for (const size of [100, 500, 1000, 3000]) {
      const sample = await page.evaluate(
        async (input) => {
          const { organicLayout } =
            await import("/src/features/skill-map/organic-layout.ts");
          organicLayout(input.nodes, input.edges);
          const times = [];
          for (let i = 0; i < 5; i++) {
            const start = performance.now();
            const result = organicLayout(input.nodes, input.edges);
            times.push(performance.now() - start);
            if (Object.keys(result).length !== input.nodes.length)
              throw new Error("Missing layout nodes");
          }
          times.sort((a, b) => a - b);
          return { samples_ms: times, median_ms: times[2], max_ms: times[4] };
        },
        layoutFixture(size, shape),
      );
      report.layout.push({ shape, size, ...sample });
      await writeFile(
        out + "/" + label + ".json",
        JSON.stringify(report, null, 2),
      );
      console.log(`LAYOUT ${shape} ${size}: ${sample.median_ms.toFixed(2)} ms`);
    }
  await page.close();
  for (const size of [100, 500, 1000]) {
    const { goal, graph } = accountFixture(size);
    const view = {
      view_version: 0,
      layout: "map",
      positions: [],
      viewport: { x: -150, y: -120, zoom: 1.1 },
      focused_node_id: "synthetic-root",
    };
    const p = await browser.newPage({
      viewport: { width: 1600, height: 1000 },
      reducedMotion: "no-preference",
    });
    p.setDefaultTimeout(45000);
    p.on("pageerror", (e) => report.errors.push(e.message));
    await p.addInitScript(() => {
      localStorage.setItem("skillsmap.ui.data-mode.v1", "account");
      localStorage.setItem("skillsmap.ui.theme.v1", "game");
    });
    await p.route("**/api/v1/**", async (route) => {
      const req = route.request(),
        path = new URL(req.url()).pathname.replace("/api/v1", "");
      if (req.method() !== "GET") throw new Error("Unexpected benchmark write");
      const json = (value) => route.fulfill({ json: value });
      if (path === "/auth/session")
        return json({
          user: {
            user_id: "synthetic-scale-user",
            username: "synthetic_scale",
          },
          csrf_token: "synthetic",
          algorithm_mode: "mock",
        });
      if (path === "/ai/status")
        return json({
          enabled: false,
          text_ready: false,
          vision_ready: false,
          search_ready: false,
          text_model: "glm-4.7-flash",
          vision_model: "glm-4.6v-flash",
          search_depth: "basic",
        });
      if (path === "/goals") return json([goal]);
      if (path === "/learner-events")
        return json({ items: [], next_cursor: null });
      if (path.endsWith("/learning-advice")) return json(learningAdviceFixture(goal,graph,[]));
    if (path.endsWith("/graph")) return json(graph);
      if (path.endsWith("/view-state")) return json(view);
      if (
        path.endsWith("/patch-proposals") ||
        path.endsWith("/graph-versions") ||
        path.endsWith("/jobs")
      )
        return json([]);
      throw new Error("Unexpected benchmark read: " + path);
    });
    const start = Date.now();
    await p.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
    await p
      .locator('.app[data-storage="account"] .react-flow__node')
      .first()
      .waitFor();
    await p.waitForTimeout(1000);
    const initial_ms = Date.now() - start;
    const sample = await p.evaluate(
      () =>
        new Promise((resolve) => {
          const times = [];
          let last = performance.now(),
            start = last,
            frame = 0,
            finished = false;
          const finish = () => {
            if (finished) return;
            finished = true;
            cancelAnimationFrame(frame);
            clearTimeout(timer);
            times.sort((a, b) => a - b);
            resolve({
              node_dom: document.querySelectorAll(".react-flow__node").length,
              edge_dom: document.querySelectorAll(".react-flow__edge").length,
              animation_elements: document.getAnimations().length,
              sample_frames: times.length,
              sample_elapsed_ms: performance.now() - start,
              raf_median_ms: times.length
                ? times[Math.floor(times.length * 0.5)]
                : null,
              raf_p95_ms: times.length
                ? times[
                    Math.min(times.length - 1, Math.floor(times.length * 0.95))
                  ]
                : null,
              quality:
                document
                  .querySelector(".app")
                  ?.getAttribute("data-map-quality") ?? null,
            });
          };
          const tick = (now) => {
            times.push(now - last);
            last = now;
            if (times.length >= 30 || now - start >= 3000) finish();
            else frame = requestAnimationFrame(tick);
          };
          const timer = setTimeout(finish, 4000);
          frame = requestAnimationFrame(tick);
        }),
    );
    report.ui.push({ size, initial_ms, ...sample });
    await writeFile(
      out + "/" + label + ".json",
      JSON.stringify(report, null, 2),
    );
    console.log(
      `UI ${size}: ${sample.node_dom} nodes, ${sample.raf_p95_ms?.toFixed(2)} ms RAF p95 (${sample.sample_frames} samples)`,
    );
    if (size === 1000 && process.env.SKILLSMAP_PERF_SCREENSHOT === "1")
      await p.screenshot({ path: out + "/" + label + "-1000.png" });
    await p.close();
  }
  await writeFile(out + "/" + label + ".json", JSON.stringify(report, null, 2));
  if (report.errors.length)
    throw new Error("Browser errors: " + report.errors.join("; "));
} finally {
  await browser.close();
}
