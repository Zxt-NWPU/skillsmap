import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";

// Only synthetic browser storage, no account data or real provider calls.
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
const results = [],
  errors = [];
const out = "../../artifacts/reports/web-prototype";
await mkdir(out + "/screenshots", { recursive: true });
page.on("pageerror", (e) => errors.push(e.message));
await page.route("**/api/v1/ai/status", (route) =>
  route.fulfill({
    json: {
      enabled: false,
      text_ready: false,
      vision_ready: false,
      search_ready: false,
      text_model: "glm-4.7-flash",
      vision_model: "glm-4.6v-flash",
      search_depth: "basic",
    },
  }),
);
const button = (name) => page.getByRole("button", { name, exact: true });
const read = () =>
  page.evaluate(() => localStorage.getItem("skillsmap.prototype.v1"));
const openRelations = async () => {
  await button("技能地图").click();
  await button("查看节点 Transformer").click();
  await button("知识关系").click();
};
try {
  await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173/");
  await page.locator(".react-flow__node").first().waitFor();
  await page.evaluate(() => {
    const data = JSON.parse(localStorage.getItem("skillsmap.prototype.v1"));
    const goal = data.goals.find((g) => g.id === data.activeGoalId);
    const target = goal.skills.find((s) => s.title === "Transformer");
    const template = goal.skills.find((s) => s.kind === "foundation");
    const nodes = "ABCDE"
      .split("")
      .map((letter, i) => ({
        ...template,
        id: "synthetic-prior-" + letter,
        title: "合成先修 " + letter,
        subtitle: "仅用于分组回归",
        position: { x: i * 100, y: 0 },
      }));
    goal.skills.push(...nodes);
    goal.links = goal.links.filter(
      (e) => e.relation !== "prerequisite" || e.target !== target.id,
    );
    goal.links.push(
      ...nodes.map((node, i) => ({
        id: "synthetic-edge-" + i,
        source: node.id,
        target: target.id,
        relation: "prerequisite",
        requirement: i === 4 ? "optional" : "required",
        prerequisite_group: {
          group_id: i < 2 ? "g1" : i < 4 ? "g2" : "opt",
          rule: "any",
        },
      })),
    );
    localStorage.setItem("skillsmap.prototype.v1", JSON.stringify(data));
  });
  await page.reload();
  await page.locator(".react-flow__node").first().waitFor();
  const before = await read();
  for (const theme of ["game", "water", "galaxy", "cosmos"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    await openRelations();
    for (const [label, names] of [
      ["任选其一 · 第1组", ["合成先修 A", "合成先修 B"]],
      ["任选其一 · 第2组", ["合成先修 C", "合成先修 D"]],
      ["可选补充", ["合成先修 E"]],
    ]) {
      const group = page.getByRole("group", { name: label, exact: true });
      assert.equal(await group.getByRole("button").count(), names.length);
      for (const name of names)
        assert((await group.innerText()).includes(name));
    }
    assert(
      await page
        .getByText("各必需组分别满足，组内按规则选择。", { exact: true })
        .isVisible(),
    );
    await page.screenshot({
      path: `${out}/screenshots/prerequisite-groups-${theme}.png`,
    });
    await button("学习路线").click();
    const route = page
      .locator(".journey-route-item")
      .filter({
        has: page.locator("strong").filter({ hasText: /^Transformer$/ }),
      });
    assert.equal(await route.locator(".journey-prerequisite-group").count(), 3);
    const text = await route.innerText();
    assert(text.includes("第1组：合成先修 A 或 合成先修 B"));
    assert(text.includes("第2组：合成先修 C 或 合成先修 D"));
    assert(text.includes("可选补充：合成先修 E"));
    assert.equal(await read(), before);
    results.push(
      theme + " 地图关系与路线分组一致，可选项独立，浏览不修改图/事件",
    );
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await openRelations();
  assert(
    await page
      .getByRole("group", { name: "任选其一 · 第2组", exact: true })
      .isVisible(),
  );
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({
    path: out + "/screenshots/prerequisite-groups-mobile.png",
    fullPage: true,
  });
  await button("学习路线").click();
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  assert.equal(await read(), before);
  assert.deepEqual(errors, []);
  results.push("390px关系/路线无横向溢出、学习记录不变且无浏览器运行错误");
  await writeFile(
    out + "/prerequisite-groups-results.json",
    JSON.stringify({ results, errors, synthetic: true }, null, 2),
  );
  for (const result of results) console.log("PASS " + result);
} finally {
  await browser.close();
}
