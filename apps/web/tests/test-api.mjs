/** Optional real disposable API target; never switch Vite's normal backend. */
export function testApiUrl(requestUrl) {
  const target = process.env.SKILLSMAP_TEST_API;
  if (!target) return requestUrl;
  const base = new URL(target);
  if (base.protocol !== "http:" || !["127.0.0.1", "localhost"].includes(base.hostname))
    throw new Error("SKILLSMAP_TEST_API must point to a local disposable API");
  const request = new URL(requestUrl);
  return new URL(request.pathname + request.search, base).href;
}

export async function forwardTestApi(page) {
  if (!process.env.SKILLSMAP_TEST_API) return;
  await page.route("**/api/v1/**", async (route) => {
    const response = await route.fetch({ url: testApiUrl(route.request().url()) });
    await route.fulfill({ response });
  });
}
