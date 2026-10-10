import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";

const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "reduce",
});
page.setDefaultTimeout(15000);
const errors = [],
  results = [],
  samples = [];
page.on("pageerror", (e) => errors.push(e.message));
const out = "../../artifacts/reports/web-prototype";
await mkdir(out + "/screenshots", { recursive: true });
// No credentials or real account writes: every account response is synthetic.
await page.route("**/api/v1/**", (route) =>
  route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({
      user: null,
      csrf_token: "synthetic-theme-csrf",
      algorithm_mode: "mock",
    }),
  }),
);
const select = async (id) => {
  await page
    .getByRole("combobox", { name: "界面主题", exact: true })
    .selectOption(id);
  await page.waitForFunction(
    () => !document.documentElement.dataset.themeSwitching,
  );
};
const close = () =>
  page.getByRole("button", { name: "关闭弹窗", exact: true }).click();
const closeAgent = async () => {
  const button = page.getByRole("button", {
    name: "关闭 AI 对话",
    exact: true,
  });
  if (await button.isVisible()) await button.click();
};
const read = () =>
  page.evaluate(() => localStorage.getItem("skillsmap.prototype.v1"));
// Check actual nested foreground/background paint colors, compositing alpha.
// Gradients, overlays, opacity and full-screen contrast require visual review too.
async function readable(locator, label) {
  assert(await locator.count(), "Missing contrast target: " + label);
  const values = await locator.evaluateAll((elements) => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d");
    const rgba = (color) => {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, 1, 1);
      return Array.from(ctx.getImageData(0, 0, 1, 1).data);
    };
    const composite = (over, under) =>
      over
        .slice(0, 3)
        .map((x, i) => (x * over[3]) / 255 + under[i] * (1 - over[3] / 255));
    const luminance = (color) =>
      color
        .map((v) => v / 255)
        .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
        .reduce((n, v, i) => n + v * [0.2126, 0.7152, 0.0722][i], 0);
    return elements
      .filter(
        (el) =>
          el.getClientRects().length &&
          getComputedStyle(el).visibility !== "hidden",
      )
      .map((el) => {
        const chain = [];
        for (let p = el; p; p = p.parentElement) chain.unshift(p);
        let bg = rgba(
          getComputedStyle(document.documentElement).getPropertyValue("--bg"),
        ).slice(0, 3);
        for (const p of chain)
          bg = composite(rgba(getComputedStyle(p).backgroundColor), bg);
        const s = getComputedStyle(el),
          fg = composite(rgba(s.color), bg),
          a = luminance(fg),
          b = luminance(bg);
        return {
          text: el.textContent.trim().slice(0, 60),
          fg: s.color,
          bg,
          ratio: (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05),
        };
      });
  });
  assert(values.length, "No visible contrast target: " + label);
  for (const value of values)
    assert(
      value.ratio >= 4.5,
      `${label}: ${value.text} contrast ${value.ratio.toFixed(2)}`,
    );
  samples.push({
    theme: await page.locator("html").getAttribute("data-theme"),
    label,
    values,
  });
}
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173");
  await page.locator(".react-flow__node").first().waitFor();
  for (const id of ["cosmos", "galaxy", "water", "game"]) {
    const before = await read();
    await select(id);
    assert.equal(await read(), before);
    for (const name of ["学习路线", "个人记忆", "对话管理"]) {
      await page.getByRole("button", { name, exact: true }).click();
      await readable(page.locator(".journey-heading p"), name + "说明");
    }
    await page.getByRole("button", { name: "技能地图", exact: true }).click();
    await closeAgent();
    await page
      .getByRole("button", { name: "查看节点 Transformer", exact: true })
      .click();
    await page.getByRole("button", { name: "知识关系", exact: true }).click();
    await readable(page.locator(".relation-group h3"), "关系分组标题");
    await readable(
      page.locator(".relation-group button > span"),
      "关系卡片标题",
    );
    await readable(
      page.locator(".relation-group button small"),
      "关系卡片说明",
    );
    await readable(page.locator(".detail-footer button"), "详情答疑入口");
    if (await page.locator(".relation-group p").count())
      await readable(page.locator(".relation-group p"), "关系空状态说明");
    const relationCard = page.locator(".relation-group button").first();
    await relationCard.hover();
    await readable(relationCard.locator("span"), "关系卡片悬停标题");
    await readable(relationCard.locator("small"), "关系卡片悬停说明");
    await page.keyboard.press("Tab");
    await relationCard.focus();
    assert(await relationCard.evaluate((el) => el.matches(":focus-visible")));
    assert.notEqual(
      await relationCard.evaluate((el) => getComputedStyle(el).outlineStyle),
      "none",
      "关系卡片应有键盘焦点轮廓",
    );
    await readable(relationCard.locator("span"), "关系卡片焦点标题");
    await readable(relationCard.locator("small"), "关系卡片焦点说明");
    await page.screenshot({
      path: out + `/screenshots/theme-surfaces-${id}-relations.png`,
    });
    assert.equal(await read(), before, "查看关系不得修改图和学习记录");
    await page.getByRole("button", { name: "学习与资源", exact: true }).click();
    await page
      .getByRole("button", { name: "让 AI 细分这个节点", exact: true })
      .click();
    await page
      .getByRole("dialog", { name: "先看看，再决定", exact: true })
      .waitFor();
    await readable(page.locator(".patch-list strong"), "候选标题");
    await readable(page.locator(".patch-list small"), "候选说明");
    await page.screenshot({
      path: out + `/screenshots/theme-surfaces-${id}-proposal.png`,
    });
    await close();
    await page.getByRole("button", { name: "简单自查", exact: true }).click();
    await readable(page.locator(".modal .tag.amber"), "模拟题目警告");
    await page.locator(".answer-options button").first().click();
    await readable(page.locator(".answer-options button.chosen"), "已选答案");
    await page.getByRole("button", { name: "提交答案", exact: true }).click();
    await readable(page.locator(".check-result p"), "自查结果说明");
    await page.screenshot({
      path: out + `/screenshots/theme-surfaces-${id}-check.png`,
    });
    await close();
    await page.getByRole("button", { name: "导出", exact: true }).click();
    await readable(page.locator(".export-options span"), "导出说明");
    await close();
    await page.getByRole("button", { name: "学习者设置", exact: true }).click();
    await readable(page.locator(".toggle-label"), "减少动效标签");
    for (const scheme of await page
      .locator(".modal select")
      .evaluateAll((els) =>
        els.map((el) => getComputedStyle(el).colorScheme),
      )) {
      assert.equal(scheme, id === "water" ? "light" : "dark");
    }
    await close();
    await page.getByRole("button", { name: "账号空间", exact: true }).click();
    await readable(page.locator(".modal .filter-chips button"), "登录注册标签");
    await page.screenshot({
      path: out + `/screenshots/theme-surfaces-${id}-account.png`,
    });
    await page
      .getByRole("button", { name: "高级账号管理", exact: true })
      .click();
    await page.locator(".server-auth-card").waitFor();
    await readable(page.locator(".server-auth-card > p"), "高级账号说明");
    assert.equal(
      await page
        .locator(".server-auth-card input")
        .first()
        .evaluate((el) => getComputedStyle(el).colorScheme),
      id === "water" ? "light" : "dark",
    );
    await page.getByRole("button", { name: "返回原型", exact: false }).click();
    results.push(
      id +
        " 三页面、知识关系卡片及悬停/焦点、嵌套候选、自查、导出、设置、账号与原生选择框检查通过",
    );
  }
  await closeAgent();
  await page
    .getByRole("button", { name: "查看节点 Transformer", exact: true })
    .click();
  await page.getByRole("button", { name: "知识关系", exact: true }).click();
  const relationSnapshot = await read();
  for (const id of ["game", "water", "galaxy", "cosmos"]) {
    await select(id);
    await readable(
      page.locator(".relation-group h3"),
      "打开的关系标题跟随切换",
    );
    await readable(
      page.locator(".relation-group button > span"),
      "打开的关系卡片跟随切换",
    );
    await readable(
      page.locator(".relation-group button small"),
      "打开的关系说明跟随切换",
    );
    assert.equal(await read(), relationSnapshot);
  }
  results.push("打开的知识关系面板实时跟随四主题切换，业务数据不变");
  await page.setViewportSize({ width: 390, height: 844 });
  await readable(
    page.locator(".relation-group button > span"),
    "手机关系卡片标题",
  );
  await readable(
    page.locator(".relation-group button small"),
    "手机关系卡片说明",
  );
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({
    path: out + "/screenshots/theme-surfaces-cosmos-relations-mobile.png",
  });
  const destination = await page
    .locator(".relation-group button > span")
    .first()
    .evaluate((el) => el.firstChild.textContent.trim());
  await page.locator(".relation-group button").first().click();
  assert.equal(
    await page.locator(".detail-panel h2").textContent(),
    destination,
  );
  assert.equal(await read(), relationSnapshot);
  results.push("手机知识关系无横向溢出，卡片可导航且不改写学习记录");
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.getByRole("button", { name: "学习者设置", exact: true }).click();
  for (const id of ["water", "galaxy", "cosmos", "game"]) {
    const before = await read();
    await page
      .getByRole("dialog")
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(id);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    assert.equal(await read(), before);
    await readable(page.locator(".toggle-label"), "打开的设置跟随切换");
    for (const scheme of await page
      .locator(".modal select")
      .evaluateAll((els) =>
        els.map((el) => getComputedStyle(el).colorScheme),
      )) {
      assert.equal(scheme, id === "water" ? "light" : "dark");
    }
  }
  await close();
  results.push("打开的弹窗及原生表单实时跟随四主题切换，业务数据不变");
  assert.deepEqual(errors, []);
  await writeFile(
    out + "/theme-surface-results.json",
    JSON.stringify({ results, samples, errors }, null, 2),
  );
  console.log(results.join("\n"));
} finally {
  await browser.close();
}
