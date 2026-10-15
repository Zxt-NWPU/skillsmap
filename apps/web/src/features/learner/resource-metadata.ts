/** Plain titles only; relevance still belongs to the Agent and source review. */
export function resourceTitle(value: string): string | null {
  const text = document.createElement("textarea");
  text.innerHTML = value;
  const decoded = text.value.trim();
  if (/<\s*\/?\s*(?:td|tr|table|script|style|iframe)\b|(?:colspan|rowspan)\s*=/i.test(decoded)) return null;
  const clean = decoded.replace(/<\/?(?:h[1-6]|title|b|strong|em|i|span|p|br|code)\b[^>]*>/gi, "").replace(/^#{1,6}\s+/, "").replace(/\s+/g," ").trim();
  if (!clean || /\b(?:align|class|style)\s*=/i.test(clean) || /^(unknown|untitled|网页搜索结果)$/i.test(clean)) return null;
  return clean.slice(0,300);
}

export function resourceDifficulty(value: string) {
  return ({beginner:"入门",basic:"入门",intermediate:"进阶",advanced:"深入"} as Record<string,string>)[value]
    ?? (["入门","基础","进阶","深入"].includes(value) ? value : "");
}
