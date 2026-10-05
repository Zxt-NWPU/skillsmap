import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium, expect } from '@playwright/test';

// Run against an already-started frontend. Each context owns an empty browser
// profile, so this test never reads or edits the user's Chrome profile.
const baseURL = process.env.SKILLSMAP_TEST_URL ?? 'http://127.0.0.1:4173';
const executablePath = process.env.SKILLSMAP_CHROME_PATH ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const artifactDirectory = fileURLToPath(new URL('../../../artifacts/figures/', import.meta.url));
await mkdir(artifactDirectory, { recursive: true });
const browser = await chromium.launch({
  executablePath,
  headless: true,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--enable-webgl'],
});
const errors = [];
const failures = [];
const complete = [];
function monitor(page, label) {
  page.on('pageerror', (error) => errors.push(`${label}: ${error.message}`));
}
async function state(page) {
  return page.evaluate(() => {
    const profileId = localStorage.getItem('skillsmap-active-profile');
    return JSON.parse(localStorage.getItem(`skillsmap:${profileId}:skillsmap.galaxy.demo.v1`) ?? 'null');
  });
}
async function ready(page) {
  await page.goto(baseURL, { waitUntil: 'networkidle' });
  await expect(page.locator('[data-node-id="ai-llm"]')).toBeVisible();
  await expect.poll(async () => (await state(page))?.version).toBe(1);
}
async function searchNode(page, title) {
  await page.getByRole('button', { name: '搜索技能', exact: true }).click();
  await page.getByPlaceholder('搜索主题、知识点或应用…').fill(title);
  await page.locator('.search-results button').filter({ hasText: title }).click();
  await expect(page.locator('.detail-panel h2')).toHaveText(title);
}
async function saveCheck(page, answer) {
  await page.getByRole('button', { name: '开始自查', exact: true }).click();
  await page.getByRole('textbox', { name: '自查回答', exact: true }).fill(answer);
  await page.getByRole('button', { name: '保存自查回答', exact: true }).click();
  await expect(page.locator('.assessment-feedback')).toContainText('已记录');
}
async function noHorizontalOverflow(page, label) {
  const dimensions = await page.evaluate(() => ({
    viewport: innerWidth,
    document: document.documentElement.scrollWidth,
    body: document.body.scrollWidth,
  }));
  assert.ok(dimensions.document <= dimensions.viewport && dimensions.body <= dimensions.viewport,
    `${label} overflow: ${JSON.stringify(dimensions)}`);
}

try {
  const desktop = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  const page = await desktop.newPage();
  monitor(page, 'desktop');
  await ready(page);
  await expect(page.locator('.skill-node')).toHaveCount(8);
  await page.screenshot({ path: `${artifactDirectory}/skillsmap-desktop-e2e.png` });
  await page.locator('[data-node-id="ai-prompt"]').click();
  await expect(page.locator('.detail-panel h2')).toHaveText('提示词设计');
  await expect(page.locator('.resource-card')).toHaveAttribute('href', 'https://github.com/langchain-ai/langchain');
  await page.getByRole('button', { name: '我已学会', exact: true }).click();
  await saveCheck(page, '提示词由具体任务、上下文和输出限制组成。例如要求根据给定资料输出带引用的 JSON。');
  await expect.poll(async () => (await state(page)).abilities['ability-prompt'].assessments.length).toBe(1);
  let snapshot = await state(page);
  assert.equal(snapshot.abilities['ability-prompt'].learning, 'learned');
  assert.equal(snapshot.abilities['ability-prompt'].assessments[0].passed, false);
  const parentEvidence = structuredClone(snapshot.abilities['ability-prompt']);
  complete.push('节点资源、手动状态与自查证据独立');

  await page.getByRole('button', { name: '细分这个技能', exact: true }).click();
  await expect(page.locator('.change-item')).toHaveCount(3);
  await expect.poll(async () => (await state(page)).pendingChange?.addedNodes.length).toBe(3);
  snapshot = await state(page);
  assert.equal(snapshot.trees.find((tree) => tree.id === 'tree-ai').nodeIds.includes('ai-prompt-detail-1'), false);
  await page.getByRole('button', { name: '否决建议', exact: true }).click();
  await expect.poll(async () => (await state(page)).pendingChange).toBeNull();
  await page.locator('.panel-tabs').getByRole('button', { name: '节点详情', exact: true }).click();
  await page.getByRole('button', { name: '细分这个技能', exact: true }).click();
  await page.getByRole('button', { name: '接受修改', exact: true }).click();
  await expect.poll(async () => (await state(page)).trees.find((tree) => tree.id === 'tree-ai').nodeIds.includes('ai-prompt-detail-1')).toBe(true);
  await searchNode(page, '任务与约束');
  await page.getByRole('button', { name: '我已学会', exact: true }).click();
  await saveCheck(page, '约束应明确资料范围和输出格式。例如只引用给定文档，找不到依据时明确说明未知。');
  await expect.poll(async () => (await state(page)).abilities['ability-prompt-detail-1'].assessments.length).toBe(1);
  const childEvidence = structuredClone((await state(page)).abilities['ability-prompt-detail-1']);
  await page.locator('.panel-tabs').getByRole('button', { name: '修改预览', exact: true }).click();
  await page.getByRole('button', { name: '退回上个版本', exact: true }).click();
  await expect(page.getByRole('dialog', { name: '退回结构预览' })).toBeVisible();
  assert.equal((await state(page)).history.length, 1, '预览阶段不得撤回地图');
  await page.getByRole('button', { name: '确认退回结构', exact: true }).click();
  await expect.poll(async () => (await state(page)).history.length).toBe(0);
  snapshot = await state(page);
  assert.equal(snapshot.trees.find((tree) => tree.id === 'tree-ai').nodeIds.includes('ai-prompt-detail-1'), false);
  assert.deepEqual(snapshot.abilities['ability-prompt'], parentEvidence);
  assert.deepEqual(snapshot.abilities['ability-prompt-detail-1'], childEvidence);
  await page.getByRole('button', { name: '搜索技能', exact: true }).click();
  await page.getByPlaceholder('搜索主题、知识点或应用…').fill('任务与约束');
  await expect(page.locator('.search-results button')).toHaveCount(0);
  await expect(page.locator('.search-results')).toContainText('尚未找到');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: '我的能力', exact: true }).click();
  await page.locator('.ability-list button').filter({ hasText: '任务与约束' }).click();
  await expect(page.locator('.detail-panel')).toContainText('此节点已从地图撤回');
  await expect(page.getByRole('button', { name: '细分这个技能', exact: true })).toBeDisabled();
  await expect(page.locator('.assessment-feedback')).toContainText('已记录');
  complete.push('扩展预览、否决、接受、撤回；历史证据与搜索安全');

  await page.getByRole('button', { name: '关闭面板', exact: true }).click();
  await page.getByRole('button', { name: '探索新目标', exact: true }).click();
  await page.getByRole('textbox', { name: '新的学习目标', exact: true }).fill('学习常见植物分类');
  await page.getByRole('button', { name: '一起规划下一步', exact: true }).click();
  await page.getByRole('button', { name: '刚刚开始', exact: true }).click();
  await page.locator('#goal-boundary').fill('只学习常见树木，暂时不学习分子生物学。');
  await page.getByRole('button', { name: '创建演示地图', exact: true }).click();
  await expect(page.locator('.goal-title')).toHaveText('学习常见植物分类');
  await expect(page.locator('.skill-node')).toHaveCount(4);
  snapshot = await state(page);
  const newGoalId = snapshot.activeGoalId;
  const newTreeId = snapshot.activeTreeId;
  const newNodeIds = [...snapshot.trees.find((tree) => tree.id === newTreeId).nodeIds];
  await page.locator('.goal-title').click();
  await page.getByRole('textbox', { name: '新的学习目标', exact: true }).fill('辨认公园里的常见树木');
  await page.getByRole('button', { name: '一起规划下一步', exact: true }).click();
  await page.locator('#goal-boundary').fill('用叶片和树皮辨认；暂不学习花卉和分子分类。');
  await page.getByRole('button', { name: '保存目标与边界', exact: true }).click();
  await expect(page.locator('.goal-title')).toHaveText('辨认公园里的常见树木');
  snapshot = await state(page);
  assert.equal(snapshot.activeGoalId, newGoalId);
  assert.equal(snapshot.activeTreeId, newTreeId);
  assert.deepEqual(snapshot.trees.find((tree) => tree.id === newTreeId).nodeIds, newNodeIds);
  assert.match(snapshot.goals.find((goal) => goal.id === newGoalId).boundary, /叶片和树皮/);
  complete.push('自由目标与边界创建、修改时保留地图');

  await page.getByRole('button', { name: '本机档案：探索者', exact: true }).click();
  await page.getByRole('textbox', { name: '新档案名称', exact: true }).fill('浏览器验收');
  await page.getByRole('button', { name: '新建档案', exact: true }).click();
  await expect(page.locator('.goal-title')).toHaveText('构建我的第一个 AI 应用');
  await expect.poll(async () => (await state(page)).abilities['ability-prompt'].assessments.length).toBe(0);
  assert.equal((await state(page)).goals.some((goal) => goal.id === newGoalId), false);
  await page.locator('[data-node-id="ai-llm"]').click();
  await page.getByRole('button', { name: '我已学会', exact: true }).click();
  await expect.poll(async () => (await state(page)).abilities['ability-llm'].learning).toBe('learned');
  await page.reload({ waitUntil: 'networkidle' });
  assert.equal((await state(page)).abilities['ability-llm'].learning, 'learned');
  await page.getByRole('button', { name: '本机档案：浏览器验收', exact: true }).click();
  await page.locator('.profile-list button').filter({ hasText: '探索者' }).click();
  await expect(page.locator('.goal-title')).toHaveText('辨认公园里的常见树木');
  assert.deepEqual((await state(page)).abilities['ability-prompt-detail-1'], childEvidence);
  await page.reload({ waitUntil: 'networkidle' });
  await expect(page.locator('.goal-title')).toHaveText('辨认公园里的常见树木');
  complete.push('本机档案隔离与刷新持久化');

  await page.getByRole('button', { name: '学习路线', exact: true }).click();
  await page.locator('#route-goal').selectOption('goal-ai');
  await expect(page.locator('.route-list button')).toHaveCount(5);
  await expect(page.locator('.workspace-note')).toContainText('发展与应用分支可选');
  await page.locator('.route-list button').filter({ hasText: '提示词设计' }).click();
  await expect(page.locator('.detail-panel h2')).toHaveText('提示词设计');
  await searchNode(page, '检索增强 RAG');
  await page.getByRole('button', { name: '进入主题', exact: true }).click();
  await expect(page.locator('.skill-node')).toHaveCount(4);
  assert.deepEqual(new Set(await page.locator('.skill-node').evaluateAll((buttons) => buttons.map((button) => button.dataset.nodeId))),
    new Set(['ai-rag', 'ai-embedding', 'ai-index', 'ai-citation']));
  await page.screenshot({ path: `${artifactDirectory}/skillsmap-node-detail-e2e.png` });
  complete.push('进入 RAG 主题仅显示父主题与三个直接知识点');
  await page.getByRole('combobox', { name: '筛选资源类型', exact: true }).selectOption('video');
  await expect(page.locator('.resource-card')).toHaveCount(1);
  await expect(page.locator('.resource-card')).toContainText('搜索入口');
  await page.getByRole('combobox', { name: '筛选资源类型', exact: true }).selectOption('documentation');
  await expect(page.locator('.resource-card')).toHaveCount(0);
  await expect(page.locator('.panel-scroll')).toContainText('当前筛选没有资源');
  await page.locator('.panel-tabs').getByRole('button', { name: 'AI 答疑', exact: true }).click();
  await page.getByRole('textbox', { name: '向演示助手提问', exact: true }).fill('我已经学会了检索增强 RAG');
  await page.getByRole('button', { name: '发送消息', exact: true }).click();
  await expect(page.locator('.chat-messages')).toContainText('已将「检索增强 RAG」记为自行标记');
  await expect.poll(async () => (await state(page)).abilities['ability-rag'].learning).toBe('learned');
  assert.equal((await state(page)).abilities['ability-rag'].assessments.length, 0);
  complete.push('本地演示助手记录自然语言自述并区分自查');
  await page.getByRole('button', { name: '关闭面板', exact: true }).click();
  await page.getByRole('button', { name: '搜索技能', exact: true }).click();
  await expect(page.getByPlaceholder('搜索主题、知识点或应用…')).toBeFocused();
  const dialog = page.getByRole('dialog');
  const buttons = dialog.locator('button');
  await buttons.last().focus();
  await page.keyboard.press('Tab');
  await expect(buttons.first()).toBeFocused();
  await page.keyboard.press('Escape');
  try {
    await expect(page.getByRole('button', { name: '搜索技能', exact: true })).toBeFocused();
    complete.push('对话框键盘焦点限制与关闭后返回');
  } catch (error) {
    failures.push('搜索弹窗 ESC 关闭后焦点未返回触发按钮');
    console.error(`FAIL ${failures.at(-1)}`);
  }
  complete.push('学习路线与资源过滤');
  await desktop.close();

  const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 1, reducedMotion: 'reduce' });
  const mobilePage = await mobile.newPage();
  monitor(mobilePage, 'mobile');
  await ready(mobilePage);
  await noHorizontalOverflow(mobilePage, 'mobile overview');
  await mobilePage.screenshot({ path: `${artifactDirectory}/skillsmap-mobile-e2e.png` });
  await mobilePage.locator('[data-node-id="ai-llm"]').click();
  await expect(mobilePage.locator('.detail-panel h2')).toHaveText('大语言模型');
  await noHorizontalOverflow(mobilePage, 'mobile detail');
  await mobilePage.screenshot({ path: `${artifactDirectory}/skillsmap-mobile-detail-e2e.png` });
  await mobilePage.getByRole('button', { name: '关闭面板', exact: true }).click();
  await searchNode(mobilePage, '检索增强 RAG');
  await mobilePage.getByRole('button', { name: '进入主题', exact: true }).click();
  await expect(mobilePage.locator('.skill-node')).toHaveCount(4);
  await mobilePage.getByRole('button', { name: '关闭面板', exact: true }).click();
  await noHorizontalOverflow(mobilePage, 'mobile focused topic');
  await mobilePage.screenshot({ path: `${artifactDirectory}/skillsmap-mobile-topic-e2e.png` });
  await mobilePage.getByRole('button', { name: '学习路线', exact: true }).click();
  await expect(mobilePage.locator('.route-list button')).toHaveCount(5);
  await noHorizontalOverflow(mobilePage, 'mobile route');
  await mobilePage.getByRole('button', { name: '技能宇宙', exact: true }).click();
  await mobilePage.getByRole('button', { name: '探索新目标', exact: true }).click();
  await expect(mobilePage.getByRole('dialog')).toBeVisible();
  await noHorizontalOverflow(mobilePage, 'mobile goal dialog');
  complete.push('390×844 手机地图、详情、路线、目标弹窗无横向溢出');
  await mobile.close();

  const fallback = await browser.newContext({ viewport: { width: 1280, height: 800 }, reducedMotion: 'reduce' });
  await fallback.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type, ...args) {
      if (/webgl|experimental-webgl/.test(type)) return null;
      return original.call(this, type, ...args);
    };
  });
  const fallbackPage = await fallback.newPage();
  monitor(fallbackPage, 'fallback');
  await ready(fallbackPage);
  assert.deepEqual(await fallbackPage.locator('.galaxy-canvas canvas').evaluateAll((canvases) => canvases.map((canvas) => canvas.style.display)), ['none', 'block']);
  await fallbackPage.locator('[data-node-id="ai-llm"]').click();
  await expect(fallbackPage.locator('.detail-panel h2')).toHaveText('大语言模型');
  await fallbackPage.getByRole('button', { name: '我已学会', exact: true }).click();
  await expect.poll(async () => (await state(fallbackPage)).abilities['ability-llm'].learning).toBe('learned');
  await fallbackPage.screenshot({ path: `${artifactDirectory}/skillsmap-fallback-e2e.png` });
  complete.push('WebGL 不可用时 Canvas 2D 降级与语义节点操作');
  await fallback.close();
  assert.deepEqual(errors, [], '浏览器不得出现未捕获运行错误');
  assert.deepEqual(failures, [], '关键路径检查不得失败');
  for (const item of complete) console.log(`PASS ${item}`);
  console.log(`PASS ${complete.length} 个关键路径检查；浏览器运行错误 0；截图 ${artifactDirectory}`);
} catch (error) {
  for (const item of complete) console.log(`PASS ${item}`);
  console.error(error);
  console.error('浏览器运行错误：', errors);
  process.exitCode = 1;
} finally {
  await browser.close();
}
