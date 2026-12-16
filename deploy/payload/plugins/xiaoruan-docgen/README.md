# 小软 · 文档生成（xiaoruan-docgen）

把小软在聊天里写的东西（讲解、步骤、代码示例）打包成文档，直接从 QQ 发出来。

## 做什么

当要给出带代码示例的说明时，小软可以调用 `create_doc` 工具：

| 参数 | 说明 |
|---|---|
| `title` | 文档标题，也是文件名 |
| `content` | Markdown 正文，代码块用三个反引号围起来 |
| `format` | `md` / `docx` / `pdf`，默认 `md` |

工具会生成文件，并通过 MaiBot 的文件能力发到当前聊天。

## 依赖

| 格式 | 需要 | 安装 |
|---|---|---|
| md | 无 | 零依赖 |
| docx | pandoc | `apt install pandoc` |
| pdf | pandoc + LibreOffice | `apt install libreoffice-core libreoffice-writer` |

中文 PDF 还需要字体：`apt install fonts-noto-cjk`

MaiBot 主程序需要开启文件能力：

```toml
[capabilities]
files = true
```

## 安装

1. 把本目录放进 `plugins/xiaoruan-docgen/`
2. 复制 `config.toml.example` 为 `config.toml`
3. 重启 MaiBot（或在 WebUI 里重载插件）
4. 在 WebUI 插件页启用

## 配置

常用项（完整见 `config.toml.example`）：

| 字段 | 默认 | 说明 |
|---|---|---|
| `doc.default_format` | `md` | 默认格式 |
| `doc.max_content_chars` | `20000` | 正文字符上限 |
| `doc.timeout_seconds` | `60` | 转换超时（秒） |
| `tooling.pandoc_path` | `pandoc` | pandoc 路径 |
| `tooling.soffice_path` | `soffice` | LibreOffice 路径 |
| `tooling.reference_docx` | 空 | 样式模板 docx 路径 |
| `tooling.highlight_style` | `tango` | 代码高亮主题 |

## 自检

WebUI 插件扩展里有 `check_env`，返回 pandoc / LibreOffice 是否可用。

## 测试

```bash
python tests/test_renderers.py
```

只测纯函数和本地工具链；本机没装 pandoc / LibreOffice 时对应用例会跳过。
