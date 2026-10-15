# 工作流

`offline-quality.yml` 安装固定依赖、启动前端并执行 `scripts/release/check_delivery.py --browser`。浏览器测试使用 Chromium 和拦截接口；真实供应商及生产部署由另行授权的验收流程负责。

新增 `cloud-container`：Linux 构建白名单后端镜像，容器禁外网并使用空白 `/data` tmpfs，验证真实云启动、迁移、代理边界、安全 Cookie 和重启后合成账号持久化，不调用模型。
Web 组另执行 `verify:cloud-proxy`，验证同源 Cookie/CSRF、SSE、错误和禁止自动重试。
Web 组使用固定版本 Wrangler 编译 Pages Functions；`npm run build` 在构建前后验证代理文件与路由输出，拒绝漏交部署文件。
