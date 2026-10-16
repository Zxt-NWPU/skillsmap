# 工作流

`offline-quality.yml` 安装固定依赖、启动前端并执行 `scripts/release/check_delivery.py --browser`。浏览器测试使用 Chromium 和拦截接口；真实供应商及生产部署由另行授权的验收流程负责。

新增 `cloud-container`：Linux 构建白名单后端镜像，容器禁外网并使用空白 `/data` tmpfs，验证真实云启动、迁移、代理边界、安全 Cookie 和重启后合成账号持久化，不调用模型。
云镜像检查使用仓库根目录的默认 `Dockerfile`，不再以 `-f` 绕过自动发现入口；先检查旧路径 `deploy/containers/api.Dockerfile` 与根入口一致，兼容已有显式路径配置。另以真实 Docker 构建复制根 `Dockerfile` 和 `railway.toml`，防止 `.dockerignore` 再次过滤平台发现所需文件。
Web 组另执行 `verify:cloud-proxy`，验证同源 Cookie/CSRF、SSE、错误和禁止自动重试。
Web 组使用固定版本 Wrangler 编译 Pages Functions；`npm run build` 在构建前后验证代理文件与路由输出，拒绝漏交部署文件。

2026-10-16：已查真实 Actions 日志，最近两版反复失败为合并测试只匹配“显示知识点”，低配自动节能时实际为“显示全部知识点”。测试明确模拟普通/低配两档并接受两种合法文案，保留六节点、一次写入、刷新不重放和四主题断言；不靠删除检查或放宽超时掩盖问题。原连线可见性失败属于产品缺陷，节点测量修复和相应回归继续保留。
