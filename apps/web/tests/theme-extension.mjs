import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import {
  access,
  mkdir,
  readFile,
  rmdir,
  unlink,
  writeFile,
} from "node:fs/promises";
import { chromium } from "playwright";
const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const id = "theme-fixture",
  directory = resolve(web, "src/themes", id);
const files = ["theme.ts", "tokens.css", "styles.css", "README.md"];
try {
  await access(directory);
  throw new Error("Refusing to replace an existing theme-fixture directory");
} catch (e) {
  if (e.code !== "ENOENT") throw e;
}
const create = (...args) =>
  spawnSync(process.execPath, ["scripts/create-theme.mjs", ...args], {
    cwd: web,
    encoding: "utf8",
  });
assert.notEqual(create("../outside", "非法路径").status, 0);
assert.notEqual(create("invalid", "测试", "unknown").status, 0);
assert.equal(create(id, "验证主题", "game").status, 0);
let browser;
try {
  const original = await readFile(resolve(directory, "tokens.css"), "utf8");
  assert.notEqual(create(id, "禁止覆盖", "game").status, 0);
  assert.equal(
    await readFile(resolve(directory, "tokens.css"), "utf8"),
    original,
  );
  await writeFile(
    resolve(directory, "tokens.css"),
    original.replace("--theme-accent: #d7b976", "--theme-accent: #87d6ca"),
  );
  browser = await chromium.launch({
    executablePath:
      process.env.SKILLSMAP_BROWSER_PATH ||
      "C:/Program Files/Google/Chrome/Application/chrome.exe",
    headless: true,
  });
  const page = await browser.newPage({
    viewport: { width: 1500, height: 950 },
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const url = process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173";
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  const read = () =>
    page.evaluate(() =>
      JSON.parse(localStorage.getItem("skillsmap.prototype.v1")),
    );
  const before = await read();
  const switcher = page.getByRole("combobox", {
    name: "界面主题",
    exact: true,
  });
  await switcher.selectOption(id);
  await page.waitForFunction(
    () => !document.documentElement.dataset.themeSwitching,
  );
  await page.waitForFunction(
    () => document.documentElement.dataset.theme === "theme-fixture",
  );
  assert.equal(
    await page.locator("html").getAttribute("data-theme-base"),
    "game",
  );
  assert.equal(await page.locator(".game-header").count(), 1);
  assert.equal(
    await page.evaluate(() =>
      getComputedStyle(document.documentElement)
        .getPropertyValue("--theme-accent")
        .trim(),
    ),
    "#87d6ca",
  );
  assert.equal(await page.getByRole("button", { name: "学习路线", exact: true }).count(), 0);
  for (const name of ["个人记忆", "对话管理"]) {
    await page.getByRole("button", { name, exact: true }).click();
    await page.locator(".journey-view").waitFor();
  }
  assert.deepEqual(await read(), before);
  await page.reload();
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal(await page.locator("html").getAttribute("data-theme"), id);
  await page.getByRole("button", { name: "账号空间", exact: true }).click();
  await page.getByRole("button", { name: "高级账号管理", exact: true }).click();
  await page.locator(".server-workspace.game-theme").waitFor();
  assert.equal(await page.locator("html").getAttribute("data-theme"), id);
  await page.getByRole("button", { name: "返回原型", exact: false }).click();
  // Remove only the four known files created in the checked fixture directory.
  assert.equal(dirname(directory), resolve(web, "src/themes"));
  for (const file of files) await unlink(resolve(directory, file));
  await rmdir(directory);
  await page.reload();
  await page.locator(".react-flow__node").first().waitFor();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "game");
  assert.deepEqual(await read(), before);
  assert.deepEqual(errors, []);
  const results = [
    "非法路径和基础主题参数被拒绝",
    "生成器不会覆盖已有主题",
    "仅新增目录即可自动注册并使用专属配色",
    "继承游戏布局且三个页面与账号入口正常",
    "主题偏好刷新保留，移除主题后安全回落默认主题",
    "业务数据不被迁移且无运行错误",
  ];
  const out = "../../artifacts/reports/web-prototype";
  await mkdir(out, { recursive: true });
  await writeFile(
    `${out}/theme-extension-results.json`,
    JSON.stringify({ results, errors }, null, 2),
  );
  console.log(results.join("\n"));
} finally {
  if (browser) await browser.close();
  for (const file of files) {
    try {
      await unlink(resolve(directory, file));
    } catch (e) {
      if (e.code !== "ENOENT") throw e;
    }
  }
  try {
    await rmdir(directory);
  } catch (e) {
    if (e.code !== "ENOENT") throw e;
  }
}
