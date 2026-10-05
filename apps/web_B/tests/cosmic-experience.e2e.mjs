import assert from 'node:assert/strict';
import { mkdir, readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium, expect } from '@playwright/test';

const baseURL = process.env.SKILLSMAP_TEST_URL ?? 'http://127.0.0.1:4173';
const artifacts = fileURLToPath(new URL('../../../artifacts/figures/', import.meta.url));
await mkdir(artifacts, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.SKILLSMAP_CHROME_PATH ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--enable-webgl'],
});
const errors = [];
const complete = [];
const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, reducedMotion: 'no-preference', acceptDownloads: true });
const page = await context.newPage();
page.on('pageerror', error => errors.push(error.message));
page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
async function state() {
  return page.evaluate(() => JSON.parse(localStorage.getItem(`skillsmap:${localStorage.getItem('skillsmap-active-profile')}:skillsmap.galaxy.demo.v1`)));
}
async function search(title) {
  await page.getByRole('button', { name: '搜索技能', exact: true }).click();
  await page.getByPlaceholder('搜索主题、知识点或应用…').fill(title);
  await page.locator('.search-results button').filter({ hasText: title }).click();
  await expect(page.locator('.detail-panel h2')).toHaveText(title);
}
try {
  await page.goto(baseURL, { waitUntil: 'networkidle' });
  await expect(page.locator('.skill-node')).toHaveCount(8);
  await expect(page.locator('.galaxy-canvas canvas').first()).toBeVisible();
  await page.mouse.move(970, 380);
  await page.waitForTimeout(850);
  await page.screenshot({ path: `${artifacts}/web-b-cosmic-black-hole.png` });
  await page.mouse.move(1320, 240);
  await page.waitForTimeout(650);
  await page.locator('[data-node-id="ai-rag"]').click();
  await expect(page.locator('.app-shell')).toHaveClass(/scene-entered/);
  await expect(page.locator('.app-shell')).toHaveClass(/scene-travelling/);
  await expect(page.locator('.detail-panel h2')).toHaveText('检索增强 RAG');
  await expect(page.locator('.app-shell')).not.toHaveClass(/scene-travelling/, { timeout: 4000 });
  await expect(page.locator('.skill-node')).toHaveCount(4);
  await page.mouse.move(1540, 45);
  await page.screenshot({ path: `${artifacts}/web-b-cosmic-detail.png` });
  await page.getByRole('tab', { name: /^知识关系/ }).click();
  await expect(page.locator('.related-skills > section')).toHaveCount(3);
  await page.locator('.related-skills button').filter({ hasText: '提示词设计' }).click();
  await expect(page.locator('.detail-panel h2')).toHaveText('提示词设计');
  complete.push('正常动效：WebGL shader、点击穿入、主题聚焦、三类知识关系导航');

  await page.getByRole('button', { name: '我已学会', exact: true }).click();
  await expect.poll(async () => (await state()).abilities['ability-prompt'].learning).toBe('learned');
  await expect(page.locator('[data-node-id="ai-prompt"]')).toHaveClass(/learned/);
  await page.getByRole('button', { name: '手动补充知识点', exact: true }).click();
  await page.getByRole('textbox', { name: '知识点名称', exact: true }).fill('可验证输出格式');
  await page.getByRole('button', { name: '生成修改预览', exact: true }).click();
  let snapshot = await state();
  const added = snapshot.pendingChange.addedNodes[0];
  assert.equal(snapshot.trees.find(t => t.id === 'tree-ai').nodeIds.includes(added.id), false);
  await page.getByRole('button', { name: '接受修改', exact: true }).click();
  await expect.poll(async () => (await state()).trees.find(t => t.id === 'tree-ai').nodeIds.includes(added.id)).toBe(true);
  snapshot = await state();
  assert.equal(snapshot.abilities[added.abilityId].learning, 'not-started');
  assert.equal(snapshot.abilities[added.abilityId].assessments.length, 0);
  await page.getByRole('button', { name: '学习历史', exact: true }).click();
  await expect(page.locator('.history-list')).toContainText('结构记录 1 · 未记录时间');
  await expect(page.locator('.history-list')).toContainText('提示词设计');
  complete.push('星球点亮、手动补充先预览后接受，新知识点不继承已学状态，历史分别保留');

  await page.getByRole('button', { name: '导出学习地图', exact: true }).click();
  const jsonDownload = page.waitForEvent('download');
  await page.getByRole('button', { name: /地图与记录 JSON/ }).click();
  const json = await jsonDownload;
  assert.equal(json.suggestedFilename(), 'skillsmap-map.json');
  const exported = JSON.parse(await readFile(await json.path(), 'utf8'));
  assert.equal(exported.mode, 'local-demo');
  assert.equal(exported.state.nodes[added.id].title, '可验证输出格式');
  const markdownDownload = page.waitForEvent('download');
  await page.getByRole('button', { name: /学习报告 Markdown/ }).click();
  const markdown = await markdownDownload;
  assert.match(await readFile(await markdown.path(), 'utf8'), /自行标记/);
  await page.keyboard.press('Escape');
  complete.push('JSON 和 Markdown 真实文件下载包含当前本机地图与证据');

  await page.getByRole('button', { name: '返回技能宇宙', exact: true }).click();
  await page.locator('.assistant-launcher').click();
  const separator = page.getByRole('separator', { name: '调整 AI 对话宽度' });
  await expect(separator).toHaveAttribute('aria-valuenow', '50');
  await separator.focus();
  await page.keyboard.press('ArrowLeft');
  await expect(separator).toHaveAttribute('aria-valuenow', '53');
  const handle = await separator.boundingBox();
  await page.mouse.move(handle.x + handle.width / 2, handle.y + 120);
  await page.mouse.down();
  await page.mouse.move(handle.x - 160, handle.y + 120, { steps: 8 });
  await page.mouse.up();
  await expect.poll(() => separator.getAttribute('aria-valuenow')).toBe('63');
  await page.getByRole('button', { name: '恢复 AI 半屏', exact: true }).click();
  await expect(separator).toHaveAttribute('aria-valuenow', '50');
  await page.locator('#explanation-preference').fill('用星球的比喻解释');
  await page.screenshot({ path: `${artifacts}/web-b-cosmic-ai.png` });
  await page.reload({ waitUntil: 'networkidle' });
  await page.locator('.assistant-launcher').click();
  await expect(page.locator('#explanation-preference')).toHaveValue('用星球的比喻解释');
  await page.getByRole('button', { name: '关闭面板', exact: true }).click();
  complete.push('AI 半屏支持键盘/拖动/复位，自定义讲解偏好刷新保留');

  await page.getByRole('button', { name: '星空外观设置', exact: true }).click();
  await page.getByRole('button', { name: /紫色星云/ }).click();
  await expect(page.locator('.app-shell')).toHaveAttribute('data-sky-theme', 'violet');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: '暂停星系动效', exact: true }).click();
  await expect(page.locator('.star-traveller')).toHaveCount(0);
  await page.getByRole('button', { name: '播放星系动效', exact: true }).click();
  await expect(page.locator('.star-traveller').first()).toBeVisible();
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await expect(page.locator('.star-traveller')).toHaveCount(0);
  await page.locator('[data-node-id="ai-llm"]').click();
  await expect(page.locator('.app-shell')).not.toHaveClass(/scene-travelling/);
  await page.getByRole('button', { name: '返回技能宇宙', exact: true }).click();
  await expect(page.locator('.skill-node')).toHaveCount(8);
  await page.getByRole('button', { name: '层级结构', exact: true }).click();
  await expect(page.getByRole('button', { name: '层级结构', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.skill-node')).toHaveCount(8);
  await page.getByRole('button', { name: '探索地图', exact: true }).click();
  await page.getByRole('button', { name: '本机档案：探索者', exact: true }).click();
  await page.getByRole('button', { name: '账号与同步', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('尚未连接服务器账号');
  complete.push('外观切换、暂停/恢复、减少动态效果、层级入口和账号接入说明');
  assert.deepEqual(errors, [], '正常动态场景不得出现运行或 shader 错误');
  complete.forEach(item => console.log(`PASS ${item}`));
  console.log(`PASS ${complete.length} 组星空与工作台流程；浏览器及 shader 错误 0`);
} catch (error) {
  complete.forEach(item => console.log(`PASS ${item}`));
  await page.screenshot({ path: `${artifacts}/web-b-cosmic-failure.png` }).catch(() => {});
  console.error(error);
  console.error(errors);
  process.exitCode = 1;
} finally {
  await browser.close();
}
