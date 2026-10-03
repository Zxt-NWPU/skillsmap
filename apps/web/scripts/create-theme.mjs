import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
const root = resolve(dirname(fileURLToPath(import.meta.url)), "../src/themes");
const [id, label, base = "game"] = process.argv.slice(2);
if (
  !id ||
  !/^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/.test(id) ||
  ["shared", "templates"].includes(id) ||
  !label?.trim() ||
  !["game", "water", "galaxy"].includes(base)
) {
  console.error(
    '用法：npm run theme:add -- aurora "极光" game（基础：game / water / galaxy）',
  );
  process.exit(1);
}
const directory = resolve(root, id);
if (dirname(directory) !== root)
  throw new Error("Theme must stay inside src/themes");
// mkdir without recursive deliberately rejects an existing theme; no file is overwritten.
await mkdir(directory);
const template = await readFile(
  resolve(root, "templates/theme.ts.example"),
  "utf8",
);
const definition = template
  .replaceAll("__BASE__", base)
  .replaceAll("__ID_JSON__", JSON.stringify(id))
  .replaceAll("__LABEL_JSON__", JSON.stringify(label.trim()));
const tokens = (
  await readFile(resolve(root, base, "tokens.css"), "utf8")
).replace(`data-theme="${base}"`, `data-theme="${id}"`);
await writeFile(resolve(directory, "theme.ts"), definition, { flag: "wx" });
await writeFile(resolve(directory, "tokens.css"), tokens, { flag: "wx" });
await writeFile(
  resolve(directory, "styles.css"),
  `/* Scope every override to :root[data-theme="${id}"]. */\n:root[data-theme="${id}"] .journey-view {\n  /* Add theme-specific decoration here. */\n}\n`,
  { flag: "wx" },
);
await writeFile(
  resolve(directory, "README.md"),
  `# ${label.trim()} (${id})\n\n继承 ${base} 的皮肤、节点与背景，以及基础配置的 atlas 布局。base 与 layout 独立；首版主题统一使用 atlas。theme.ts 是自动注册入口，tokens.css 是配色，styles.css 是专属覆盖。\n\n修改配色后同步 theme.ts 的 relations、edgeLabel 与 minimapMask。素材来源、作者、许可证和修改记录写在此处；当前未新增素材。\n\n接入流程见 [主题规范](../README.md)。新增目录后同步 scripts/dev/bootstrap_structure.py 的目录清单与项目树。\n`,
  { flag: "wx" },
);
console.log(
  `已创建 src/themes/${id}；修改配色后启动/刷新页面即可在主题选择器中使用。`,
);
