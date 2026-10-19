/** Historical assistant projection only. Never interpret tools or user inputs. */
const keys = new Set(["answer", "action", "model", "vision_model", "sources", "warnings",
  "usage", "search_depth", "search_provider", "execution"]);
const incomplete = "这条回复未完整返回，请重新提问。";

export function assistantAnswerText(text: string): string {
  let current = text;
  for (let i = 0; i < 4; i++) {
    const raw = current.trim();
    if (!raw.startsWith("{") && !raw.startsWith('"')) return current;
    let value: unknown;
    try {
      value = JSON.parse(raw);
      for (let j = 0; j < 2 && typeof value === "string" && /^[{"]/.test(value.trimStart()); j++) value = JSON.parse(value);
    } catch {
      return /^\{\s*"answer"\s*:/.test(raw) ? incomplete : current;
    }
    if (!value || typeof value !== "object" || Array.isArray(value) ||
      !("answer" in value) || !Object.keys(value).every(key => keys.has(key))) return current;
    if (typeof value.answer !== "string" || !value.answer.trim()) return incomplete;
    current = value.answer;
  }
  return incomplete;
}
