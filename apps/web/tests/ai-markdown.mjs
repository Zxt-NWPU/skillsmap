import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";

// All API replies are synthetic; rendering never calls a provider or search.
const markdown = [
  "# 向量与学习路线",
  "",
  "**向量**可以理解为一组有序数值，使用 `vector = [1, 2]` 表示。",
  "",
  "## 建议步骤",
  "",
  "1. 理解方向与大小",
  "2. 练习矩阵运算",
  "",
  "- [x] 已看示例",
  "- [ ] 待独立练习",
  "",
  "> 学习自述不等于独立测评通过。",
  "",
  "| 知识点 | 示例 |",
  "| --- | --- |",
  "| 向量 | 一组数字 |",
  "| 矩阵 | 多个向量 |",
  "",
  "```python",
  "vector = [1, 2]",
  'print("示例")',
  "# [S10] 保留在代码中",
  "# " + "long-line-".repeat(40),
  "```",
  "",
  "```unknown-synthetic-language",
  "unchanged <div> example",
  "```",
  "",
  "行内公式 $x^2+y^2$。",
  "",
  "实际引用 [S1] 和 [S10]；未知引用 [S99]。行内代码 `[S10]` 保持原文。",
  "",
  "$$",
  "\\begin{bmatrix}1&2\\\\3&4\\end{bmatrix}",
  "$$",
  "",
  "[参考链接](https://github.com/example/reference) [危险链接](javascript:alert(1)) [数据链接](data:text/html,unsafe) [含凭据链接](https://user:password@example.com)",
  "",
  "![合成图片说明](https://example.com/should-not-load.png)",
  "",
  '<img src="https://example.com/raw-html.png" onerror="window.markdownInjected=true">',
  "<script>window.markdownInjected=true</script>",
  "",
  "说明[^note]",
  "",
  "[^note]: 合成脚注",
].join("\n");
const browser = await chromium.launch({
  executablePath:
    process.env.SKILLSMAP_BROWSER_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const context = await browser.newContext({
  viewport: { width: 1600, height: 1000 },
  reducedMotion: "reduce",
});
await context.grantPermissions(["clipboard-read", "clipboard-write"]);
const page = await context.newPage();
page.setDefaultTimeout(15000);
const errors = [],
  external = [],
  results = [],
  requests = [];
page.on("pageerror", (e) => errors.push(e.message));
const url = process.env.SKILLSMAP_WEB_TEST_URL || "http://127.0.0.1:5173/";
const origin = new URL(url).origin;
let answer = markdown;
await page.route("**/*", async (route) => {
  const req = route.request(),
    target = new URL(req.url());
  if (target.origin !== origin) {
    external.push(target.href);
    return route.abort();
  }
  if (!target.pathname.startsWith("/api/v1/")) return route.continue();
  if (target.pathname.endsWith("/auth/session"))
    return route.fulfill({
      json: {
        user: null,
        csrf_token: "synthetic-csrf",
        algorithm_mode: "member_b_live",
      },
    });
  if (target.pathname.endsWith("/ai/status"))
    return route.fulfill({
      json: {
        enabled: true,
        text_ready: true,
        vision_ready: true,
        search_ready: true,
        text_model: "glm-4.7-flash",
        vision_model: "glm-4.6v-flash",
        search_depth: "basic",
      },
    });
  if (target.pathname.endsWith("/ai/chat")) {
    requests.push(req.postDataJSON());
    return route.fulfill({
      json: {
        answer: JSON.stringify({answer}),
        model: "glm-4.7-flash",
        vision_model: null,
        sources: [
          { source_id: "synthetic-chapter-1", citation_id: "S1", title: "具体章节一", url: "https://example.com/guide/chapter-one", publisher: "Example", verification_status: "unverified", checked_at: null },
          { source_id: "synthetic-unused-2", citation_id: "S2", title: "未引用的条目", url: "https://example.com/unused", publisher: "Example", verification_status: "unverified", checked_at: null },
          { source_id: "synthetic-chapter-10", citation_id: "S10", title: "具体章节十", url: "https://example.com/guide/chapter-ten", publisher: "Example", verification_status: "unverified", checked_at: null },
        ],
        warnings: [],
        search_depth: null,
        usage: {
          input_tokens: 1,
          output_tokens: 1,
          model_calls: 1,
          search_calls: 0,
          search_credits: 0,
        },
      },
    });
  }
  return route.fulfill({
    status: 404,
    json: { message: "Unconfigured synthetic API" },
  });
});
const replies = () => page.locator(".chat-bubble.assistant .markdown-answer");
const send = async (text) => {
  await page.getByRole("textbox", { name: "向 AI 提问" }).fill(text);
  await page.getByRole("button", { name: "发送问题", exact: true }).click();
};
const out = new URL(
  "../../../artifacts/reports/ai-markdown-20261007/",
  import.meta.url,
);
try {
  await page.goto(url);
  await page.locator(".react-flow__node").first().waitFor();
  const before = await page.evaluate(() =>
    localStorage.getItem("skillsmap.prototype.v1"),
  );
  if (!(await page.locator(".agent-pane").isVisible()))
    await page
      .getByRole("button", { name: "与 AI 一起规划", exact: true }).first()
      .click();
  assert.equal(await page.getByRole("checkbox", { name: "联网查资料" }).count(),0);
  await send("**这段用户输入保持原文**");
  await replies().first().locator("h1").waitFor();
  const first = replies().first();
  assert.equal(await first.locator("strong").first().innerText(), "向量");
  assert.equal(
    await first.locator("ol > li").first().innerText(),
    "理解方向与大小",
  );
  assert.equal(await first.locator("blockquote").count(), 1);
  assert.equal(await first.locator("table tr").count(), 3);
  assert.equal(
    await first.locator(".task-list-item input:disabled").count(),
    2,
  );
  assert.equal(
    await page.locator(".chat-bubble.user p").innerText(),
    "**这段用户输入保持原文**",
  );
  assert.equal(await page.locator(".chat-bubble.user strong").count(), 0);
  results.push("AI标题/强调/列表/引用/表格/只读任务列表渲染，用户输入保持原文");
  assert(await first.locator(".hljs-string").count());
  assert.equal(await first.locator(".markdown-code").count(), 2);
  await first.getByRole("button", { name: "复制代码块" }).first().click();
  await first
    .getByRole("button", { name: "复制代码块" })
    .first()
    .getByText("已复制")
    .waitFor();
  assert.equal(
    (await page.evaluate(() => navigator.clipboard.readText())).replace(
      /\r\n/g,
      "\n",
    ),
    await first.locator("pre").first().textContent(),
  );
  assert.equal(
    await first.locator("pre").nth(1).innerText(),
    "unchanged <div> example\n",
  );
  results.push("代码高亮/原文复制/未知语言降级，代码中HTML保持文本");
  assert.equal(await first.locator(".katex").count(), 2);
  assert.equal(await first.locator(".katex-display").count(), 1);
  const sizes = await first
    .locator(".katex-html span")
    .evaluateAll((nodes) =>
      nodes.map((n) => parseFloat(getComputedStyle(n).fontSize)),
    );
  assert(Math.max(...sizes) >= 13, "公式不应被发送者10px样式覆盖");
  results.push("行内公式和矩阵排版，嵌套字形继承正常字号");
  const link = first.getByRole("link", { name: "参考链接" });
  assert.equal(
    await link.getAttribute("href"),
    "https://github.com/example/reference",
  );
  assert.equal(await link.getAttribute("target"), "_blank");
  assert((await link.getAttribute("rel")).includes("noopener"));
  for (const [citation, chapter] of [["S1", "one"], ["S10", "ten"]]) {
    const reference = first.getByRole("link", { name: `[${citation}]`, exact: true });
    assert.equal(await reference.count(), 1);
    assert.equal(await reference.getAttribute("href"), `https://example.com/guide/chapter-${chapter}`);
    assert.equal(await reference.getAttribute("target"), "_blank");
    assert((await reference.getAttribute("rel")).includes("noopener"));
  }
  assert.equal(await first.getByRole("link", { name: "[S99]", exact: true }).count(), 0);
  assert.equal(await first.locator("code a").count(), 0);
  assert.match(await first.locator("pre").first().textContent(), /# \[S10\] 保留在代码中/);
  assert.equal(await first.locator("code").filter({ hasText: /^\[S10\]$/ }).innerText(), "[S10]");
  const references = page.locator(".chat-bubble.assistant details").filter({ has: page.locator("summary", { hasText: "参考资料" }) }).first();
  assert.match(await references.locator("summary").innerText(), /参考资料 · 2/);
  assert.equal(await references.locator('a[href="https://example.com/unused"]').count(), 0);
  results.push("真实S1/S10引用可点击，未知引用/代码原文保持；资料折叠只列实际引用项");
  for (const label of ["危险链接", "数据链接", "含凭据链接"])
    assert.equal(await first.getByRole("link", { name: label }).count(), 0);
  assert.equal(await first.locator("img,script,iframe").count(), 0);
  assert.equal(await page.evaluate(() => window.markdownInjected), undefined);
  assert.deepEqual(external, []);
  results.push("HTML/脚本和危险协议不执行，图片地址不自动请求");
  // Same footnote names in distinct answers must not collide.
  await send("第二段合成回复");
  await replies().nth(1).locator("h1").waitFor();
  const ids = await replies()
    .locator("[id]")
    .evaluateAll((nodes) => nodes.map((n) => n.id));
  assert.equal(new Set(ids).size, ids.length);
  for (const href of await replies()
    .locator('a[href^="#"]')
    .evaluateAll((nodes) => nodes.map((n) => n.getAttribute("href"))))
    assert(ids.includes(href.slice(1)), "脚注需定位本条回复");
  results.push("多条回复的脚注拥有独立锚点，不碰撞");
  await mkdir(out, { recursive: true });
  for (const theme of ["game", "water", "galaxy", "cosmos", "lumen"]) {
    await page
      .getByRole("combobox", { name: "界面主题", exact: true })
      .selectOption(theme);
    await page.waitForFunction(
      () => !document.documentElement.dataset.themeSwitching,
    );
    const paint = await first.evaluate((el) => ({
      text: getComputedStyle(el).color,
      paragraph: getComputedStyle(el.querySelector("p")).color,
      code: getComputedStyle(el.querySelector("pre code")).color,
      theme: (getComputedStyle(document.documentElement).getPropertyValue("--agent-copy") ||
        getComputedStyle(document.documentElement).getPropertyValue("--theme-text")).trim(),
      pre: getComputedStyle(el.querySelector("pre")).whiteSpace,
    }));
    const expected = await page.evaluate((value) => {
      const el = document.createElement("span");
      el.style.color = value;
      document.body.append(el);
      const c = getComputedStyle(el).color;
      el.remove();
      return c;
    }, paint.theme);
    assert.equal(paint.text, expected);
    assert.equal(paint.paragraph, expected);
    assert.equal(paint.code, expected);
    assert.equal(paint.pre, "pre");
    await first.locator("h1").scrollIntoViewIfNeeded();
    await page.screenshot({
      path: new URL(`${theme}.png`, out).pathname.replace(/^\/(\w:)/, "$1"),
      fullPage: true,
    });
  }
  results.push("五主题正文/代码/段落颜色同步，代码保留缩进");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(150);
  const dimensions = await first.evaluate((el) => ({
    width: document.documentElement.clientWidth,
    document: document.documentElement.scrollWidth,
    pane: el.closest(".agent-pane").getBoundingClientRect().width,
    content: el.getBoundingClientRect().width,
    code: el.querySelector("pre").clientWidth,
    codeScroll: el.querySelector("pre").scrollWidth,
  }));
  assert(dimensions.document <= dimensions.width + 1);
  assert(dimensions.content < dimensions.pane);
  assert(dimensions.codeScroll > dimensions.code);
  await page.screenshot({
    path: new URL("mobile.png", out).pathname.replace(/^\/(\w:)/, "$1"),
    fullPage: true,
  });
  results.push("手机长代码局部横向滚动，页面不溢出");
  answer = "普通文本仍然清楚。\n\n第二段内容。";
  await send("普通文本");
  await replies().nth(2).locator("p").nth(1).waitFor();
  assert.equal(await replies().nth(2).locator("p").count(), 2);
  const priorOnly = page.getByRole('article',{name:'助手回复'}).nth(2);
  await priorOnly.getByText('可用资料 · 3',{exact:true}).waitFor();
  assert.equal(await priorOnly.getByText('参考资料 · 3',{exact:true}).count(),0,
    'Uncited, reused sources must not appear to be evidence for this answer');
  answer = "```python\nprint(1)";
  await send("未闭合代码块");
  await replies().nth(3).locator("pre").waitFor();
  assert.match(await replies().nth(3).locator("pre").innerText(), /print\(1\)/);
  assert.equal(
    await page.evaluate(() => localStorage.getItem("skillsmap.prototype.v1")),
    before,
  );
  assert(requests.every((r) => r.use_search === true));
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  results.push(
    "普通文本/未闭合代码兼容，图与证据不变，无真实API或外部资源请求",
  );
  await writeFile(
    new URL("results.json", out),
    JSON.stringify(
      { synthetic: true, results, requests: requests.length, errors, external },
      null,
      2,
    ),
  );
  for (const result of results) console.log("PASS " + result);
} catch (error) {
  await mkdir(out, { recursive: true });
  const diagnostic = {
    errors,
    requests: requests.length,
    external,
    failure: error.message,
    body: (await page.locator("body").innerText()).slice(-5000),
  };
  console.log(JSON.stringify(diagnostic));
  await writeFile(
    new URL("failure.json", out),
    JSON.stringify(diagnostic, null, 2),
  );
  throw error;
} finally {
  await browser.close();
}
