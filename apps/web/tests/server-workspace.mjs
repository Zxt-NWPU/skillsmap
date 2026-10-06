import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { forwardTestApi, testApiUrl } from "./test-api.mjs";
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } }),
  errors = [],
  results = [];
await forwardTestApi(page);
page.on("pageerror", (e) => errors.push(e.message));
page.setDefaultTimeout(20000);
const root = "../../artifacts/reports/web-prototype";
await mkdir(root + "/screenshots", { recursive: true });
const name = "e2e_" + Date.now(),
  password = "Synthetic-password-2026";
const passed = (label) => {
  results.push(label);
  console.log("PASS " + label);
};
const button = (name) => page.getByRole("button", { name, exact: true });
const candidate = async () => {
  await page
    .getByRole("button", { name: /^审阅/ })
    .first()
    .waitFor({ timeout: 20000 });
  await page.getByRole("button", { name: /^审阅/ }).first().click();
};
const accept = async () => {
  await page.getByRole("checkbox").check();
  await button("接受变更").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
};
try {
  await page.goto("http://127.0.0.1:5173/");
  await button("账号空间").click();
  await button("高级账号管理").click();
  await page.getByLabel("账号", { exact: true }).fill(name);
  await page.getByLabel("密码", { exact: true }).fill(password);
  await button("创建账号").click();
  await button("新目标").waitFor();
  passed("注册与HttpOnly会话");
  await button("新目标").click();
  await page
    .getByLabel("学习目标", { exact: true })
    .fill("浏览器验收：自定义技能");
  await page.getByLabel("当前水平").fill("会一些编程");
  await page.getByLabel("应用目的").fill("完成个人项目");
  await page.getByLabel("学习范围").fill("基础、核心知识和项目应用");
  await button("保存目标").click();
  await button("确认学习边界").waitFor();
  await button("确认学习边界").click();
  await button("生成候选地图").click();
  await candidate();
  assert.equal(await page.locator(".react-flow__node").count(), 0);
  passed("确认目标后生成候选，接受前不修改地图");
  await accept();
  await page.locator(".react-flow__node").first().waitFor();
  assert((await page.locator(".react-flow__node").count()) >= 9);
  passed("接受初始地图");
  await page
    .getByRole("button", { name: "查看节点 基础概念", exact: true })
    .click();
  await page.getByLabel("学习记录", { exact: true }).fill("已完成基础概念练习");
  let lost = false;
  await page.route("**/api/v1/learner-events", async (route) => {
    if (route.request().method() === "POST" && !lost) {
      lost = true;
      await route.fetch({ url: testApiUrl(route.request().url()) });
      await route.abort("failed");
    } else await route.continue();
  });
  await button("记录已学习").click();
  await button("确认保存自述").click();
  await page.locator(".self-report-dialog [role=alert]").waitFor();
  await page.unroute("**/api/v1/learner-events");
  await button("重试这次保存").click();
  await page.getByText("学习自述已保存", { exact: true }).waitFor();
  passed("学习自述持久化");
  assert.equal(await page.locator(".server-event-list p").count(), 1);
  passed("服务器已写入但响应丢失时重试不重复记录");
  await button("细分节点").click();
  await candidate();
  await button("否决候选").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  assert((await page.locator(".react-flow__node").count()) >= 9);
  passed("否决候选保留地图");
  await button("细分节点").click();
  await candidate();
  await accept();
  await page.getByText("图 v2", { exact: true }).waitFor();
  passed("接受细分增加图版本");
  await button("关闭节点详情").click();
  await button("保存视图").click();
  await page.getByText("视图已保存", { exact: true }).waitFor();
  await page.reload();
  await button("账号空间").click();
  await button("高级账号管理").click();
  await page.getByText("图 v2", { exact: true }).waitFor();
  passed("刷新恢复服务器目标、地图与会话");
  await button("历史").click();
  await page
    .locator(".server-history .server-row")
    .filter({ hasText: "版本 1" })
    .getByRole("button", { name: "提出回退" })
    .click();
  await candidate();
  await accept();
  await page.getByText("图 v3", { exact: true }).waitFor();
  await button("关闭历史").click();
  await page
    .getByRole("button", { name: "查看节点 基础概念", exact: true })
    .click();
  await page
    .locator(".server-event-list")
    .getByText(/已完成基础概念练习/)
    .waitFor();
  passed("历史回退不删除学习记录");
  await button("更正这条自述").click();
  await page
    .getByLabel("学习说明", { exact: true })
    .fill("合成高级管理更正说明");
  await button("保存更正").click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  await page
    .locator(".server-event-list")
    .getByText(/已被更正/)
    .waitFor();
  assert.equal(await page.locator(".server-event-list p").count(), 2);
  assert.equal(await button("更正这条自述").count(), 1);
  passed("高级管理共用确认/更正表单，旧自述保留且只可更正有效记录");
  await button("关闭节点详情").click();
  await page.screenshot({ path: root + "/screenshots/server-desktop.png" });
  await page.setViewportSize({ width: 390, height: 844 });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: root + "/screenshots/server-mobile.png" });
  passed("窄屏布局无页面横向溢出");
  await button("退出").click();
  await button("已有账号，登录").click();
  await page.getByLabel("账号", { exact: true }).fill(name);
  await page.getByLabel("密码", { exact: true }).fill(password);
  await button("登录").click();
  await page.getByText("图 v3", { exact: true }).waitFor();
  passed("退出与重新登录恢复数据");
  await button("返回原型").click();
  await button("账号空间").waitFor();
  assert(
    await page.evaluate(() => !!localStorage.getItem("skillsmap.prototype.v1")),
  );
  passed("保留免登录原型数据");
  assert.deepEqual(errors, []);
  passed("无浏览器运行错误");
  await writeFile(
    root + "/server-workspace.json",
    JSON.stringify({ results, errors }, null, 2),
  );
} catch (error) {
  await page.screenshot({ path: root + "/screenshots/server-failure.png" });
  console.error((await page.locator("body").innerText()).slice(0, 1200));
  throw error;
} finally {
  await browser.close();
}
