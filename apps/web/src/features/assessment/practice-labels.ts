const labels: Record<string, string> = {
  "matrix-dimensions": "辨认矩阵行列数",
  "two-dimensional-dot-product": "计算二维向量点积",
  "list-length-with-len": "用 len 获取列表长度",
  "short-shutter-freezes-motion": "用较短快门凝固运动",
  "select-element-by-id": "按 ID 选择元素",
  "select-element-by-class": "按类名选择元素",
  "bind-click-event": "绑定点击事件",
  "prevent-default-form-submit": "阻止表单默认提交",
  "guard-null-element": "处理空元素",
  "detect-empty-input": "检查空白输入",
  "bind-submit-event": "绑定表单提交事件",
  "prevent-default-submit": "阻止默认提交",
  "reject-empty-trimmed-value": "拒绝空白输入",
  "enable-flex-container": "启用 Flex 布局",
  "center-items-with-flex": "用 Flex 居中",
  "define-two-grid-columns": "设置两列等宽 Grid",
  "set-grid-gap": "设置 Grid 间距",
  "write-width-media-query": "编写宽度媒体查询",
};
export const practiceCoverage = (coverage: string[]) =>
  coverage.map((x) => labels[x] ?? x).join("、");
