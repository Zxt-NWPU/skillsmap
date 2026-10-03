import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";
await mkdir("../../artifacts/reports/web-prototype/screenshots", { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.SKILLSMAP_BROWSER_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const page = await browser.newPage({
  viewport: { width: 1600, height: 1000 },
  deviceScaleFactor: 1,
});
page.on("pageerror", (error) => console.log("PAGE ERROR:", error.message));
await page.goto(process.env.SKILLSMAP_TEST_URL || "http://127.0.0.1:5173");
await page
  .getByRole("heading", { name: "理解并应用大模型", exact: true })
  .waitFor();
await page.waitForTimeout(700);
await page.screenshot({
  path: "../../artifacts/reports/web-prototype/screenshots/desktop.png",
  fullPage: true,
});
console.log(await page.locator(".react-flow__viewport").getAttribute("style"));
console.log("nodes:", await page.locator(".react-flow__node").count());
await browser.close();
