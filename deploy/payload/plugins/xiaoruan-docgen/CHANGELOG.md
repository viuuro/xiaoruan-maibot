# Changelog

## 0.1.1

### 细节

- 补上 SDK 插件契约：新增 `create_plugin()` 工厂函数和 `on_unload` / `on_config_update` 生命周期方法
  （缺少时加载器会报「缺少 create_plugin 工厂函数且未检测到旧版 BasePlugin」）

## 0.1.0

### 主要功能

- 新增 `create_doc` 工具：接收 Markdown 内容，生成 md / docx / pdf 并发送到当前聊天
- 三种输出：md（零依赖）、docx（pandoc）、pdf（pandoc + LibreOffice headless）
- 新增 `check_env` API，检查本机转换工具链

### 细节

- 文件名由标题清洗得到，非法字符替换为下划线，空标题兜底为「小软文档」
- 正文没有 H1 时自动补一行标题
- 正文超过 `max_content_chars` 时直接拒绝
- 转换放在 `asyncio.to_thread` 里跑，不阻塞事件循环
- 缺少 pandoc / LibreOffice 时返回可读的报错，不做静默降级
