// Read-only UI inspection of the freshly generated handoff account.
// Only authentication writes are allowed. Never sends an Agent message or saves a view.
import assert from "node:assert/strict";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";

const credentials = JSON.parse(
  await readFile(
    new URL(
      "../../../runtime/storage/skillsmap-experience-account.json",
      import.meta.url,
    ),
    "utf8",
  ),
);
assert.equal(credentials.profile, "isolated-offline-experience");
const out = new URL(
  "../../../artifacts/reports/handoff-account-" + Date.now() + "/",
  import.meta.url,
);
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "reduce",
});
page.setDefaultTimeout(20000);
const errors = [],
  writes = [],
  external = [],
  checks = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("request", (r) => {
  const url = new URL(r.url());
  if (url.pathname.startsWith("/api/") && r.method() !== "GET")
    writes.push(url.pathname);
  if (
    ["http:", "https:"].includes(url.protocol) &&
    url.origin !== "http://127.0.0.1:5173"
  )
    external.push(url.origin + url.pathname);
});
const read = (path) =>
  page.evaluate(async (p) => {
    const r = await fetch("/api/v1" + p);
    if (!r.ok) throw new Error("Read failed");
    return r.json();
  }, path);
const empty = async () => {
  assert.deepEqual(await read("/goals"), []);
  assert.deepEqual((await read("/learner-events")).items, []);
  for (const collection of [
    "rule-practices",
    "agent-conversations",
    "goal-conversations",
  ])
    assert.deepEqual(await read("/" + collection), []);
};
try {
  await page.goto("http://127.0.0.1:5173/?start=account");
  assert.equal((await read("/experience/status")).model_calls_allowed, false);
  await page.getByRole("button", { name: "登录 / 注册", exact: true }).click();
  await page.getByLabel("账号", { exact: true }).fill(credentials.username);
  await page.getByLabel("密码", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "登录工作台", exact: true }).click();
  await page
    .getByRole("heading", { name: "从一个学习目标开始", exact: true })
    .waitFor();
  await empty();
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await page.getByLabel("界面主题", { exact: true }).selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    const card = await page.locator(".account-empty").boundingBox();
    const pane = await page
      .getByLabel("AI 学习助手", { exact: true })
      .boundingBox();
    assert(
      card.x + card.width <= pane.x,
      "Blank account actions must remain outside the Agent pane",
    );
    assert.equal(
      await page.getByText("未找到节点", { exact: true }).count(),
      0,
    );
    await page.screenshot({
      path: new URL("blank-" + theme + ".png", out).pathname.replace(
        /^\/([A-Za-z]:)/,
        "$1",
      ),
    });
    checks.push("desktop-" + theme);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await page
    .getByRole("heading", { name: "从一个学习目标开始", exact: true })
    .waitFor();
  const target = page
    .locator(".account-empty")
    .getByRole("button", { name: "创建学习目标", exact: true });
  const box = await target.boundingBox();
  assert(box.x >= 0 && box.x + box.width <= 390);
  await page.screenshot({
    path: new URL("blank-mobile.png", out).pathname.replace(
      /^\/([A-Za-z]:)/,
      "$1",
    ),
  });
  checks.push("mobile-empty-account");
  await empty();
  assert(
    writes.every((p) => p === "/api/v1/auth/login"),
    "No business writes to the handoff account",
  );
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  console.log(
    "PASS handoff account: four themes, mobile, empty collections, auth-only writes, 0 models/search",
  );
} finally {
  await writeFile(
    new URL("report.json", out),
    JSON.stringify(
      { checks, errors, writes, external, model_calls: 0, search_calls: 0 },
      null,
      2,
    ),
  );
  await browser.close();
}
