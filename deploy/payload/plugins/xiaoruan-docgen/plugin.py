"""小软 · 文档生成插件。

给小软一个把对话内容打包成文件的工具：
    create_doc(title, content, format) -> 生成 md / docx / pdf 并发送到当前聊天

设计要点：
  - content 用 Markdown，模型直接输出，不需要额外排版
  - md 零依赖；docx 用 pandoc；pdf 用 pandoc + LibreOffice headless
  - 文件走宿主的 files.upload / files.send 能力，不自己拼发送参数
  - 转换在子进程里做，不阻塞事件循环
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import asyncio
import re
import tempfile

from maibot_sdk import API, Field, MaiBotPlugin, PluginConfigBase, Tool
from maibot_sdk.types import ToolParameterInfo, ToolParamType

from .renderers import (
    RenderError,
    Toolchain,
    compose_markdown,
    describe_toolchain,
    find_executable,
    mime_type_for,
    render_document,
)

SUPPORTED_FORMATS = ("md", "docx", "pdf")
_FILENAME_INVALID = re.compile(r'[\\/:*?"<>|\r\n\t]+')
MAX_STEM_LENGTH = 60


def sanitize_stem(title: str) -> str:
    """把标题变成能当文件名的字符串。"""
    stem = _FILENAME_INVALID.sub("_", str(title or "")).strip().strip(". ")
    stem = stem[:MAX_STEM_LENGTH].strip()
    return stem or "小软文档"


class PluginSectionConfig(PluginConfigBase):
    """插件基础配置。"""

    __ui_label__ = "插件"
    __ui_icon__ = "package"
    __ui_order__ = 0

    enabled: bool = Field(default=False, description="是否启用插件")
    config_version: str = Field(default="0.1.0", description="配置版本")


class DocConfig(PluginConfigBase):
    """文档生成配置。"""

    __ui_label__ = "文档"
    __ui_icon__ = "file-text"
    __ui_order__ = 1

    default_format: str = Field(default="md", description="默认输出格式：md / docx / pdf")
    max_content_chars: int = Field(default=20000, description="正文最大字符数，超过直接拒绝")
    timeout_seconds: float = Field(default=60.0, description="单次转换超时（秒）")


class ToolingConfig(PluginConfigBase):
    """外部转换工具配置。"""

    __ui_label__ = "转换工具"
    __ui_icon__ = "wrench"
    __ui_order__ = 2

    pandoc_path: str = Field(default="pandoc", description="pandoc 的路径或命令名；生成 docx 需要")
    soffice_path: str = Field(default="soffice", description="LibreOffice soffice 的路径或命令名；生成 pdf 需要")
    reference_docx: str = Field(default="", description="可选：pandoc 用的样式模板 docx 绝对路径")
    highlight_style: str = Field(default="tango", description="pandoc 代码高亮主题")


class DocGenConfig(PluginConfigBase):
    """文档生成插件配置。"""

    plugin: PluginSectionConfig = Field(default_factory=PluginSectionConfig)
    doc: DocConfig = Field(default_factory=DocConfig)
    tooling: ToolingConfig = Field(default_factory=ToolingConfig)


class DocGenPlugin(MaiBotPlugin):
    """把 Markdown 内容打包成文件发到聊天。"""

    config_model = DocGenConfig

    def _toolchain(self) -> Toolchain:
        tooling = self.config.tooling
        return Toolchain(
            pandoc=tooling.pandoc_path,
            soffice=tooling.soffice_path,
            reference_docx=tooling.reference_docx,
            highlight_style=tooling.highlight_style,
        )

    async def on_load(self) -> None:
        self.ctx.logger.info(
            "文档生成插件已加载：%s 默认格式=%s",
            describe_toolchain(self._toolchain()),
            self.config.doc.default_format,
        )

    async def on_unload(self) -> None:
        """卸载前的回调，当前没有需要清理的资源。"""

    async def on_config_update(self, scope: str, config_data: Dict[str, Any], version: str) -> None:
        """配置热更新后重新打印工具链状态。"""

        del config_data, version
        if scope == "self":
            self.ctx.logger.info(
                "文档生成插件配置已更新：%s",
                describe_toolchain(self._toolchain()),
            )

    @Tool(
        "create_doc",
        description=(
            "把一段内容打包成文档文件发到当前聊天。"
            "适合在讲解、给步骤、写代码示例时，顺手发一个可下载的 .md / .docx / .pdf。"
            "content 用 Markdown 写，代码块用三个反引号围起来；title 会作为文件名。"
        ),
        parameters=[
            ToolParameterInfo(
                name="title",
                param_type=ToolParamType.STRING,
                description="文档标题，也用作文件名（不需要写扩展名）",
                required=True,
            ),
            ToolParameterInfo(
                name="content",
                param_type=ToolParamType.STRING,
                description="Markdown 正文，可包含 ``` 代码块、列表、表格",
                required=True,
            ),
            ToolParameterInfo(
                name="format",
                param_type=ToolParamType.STRING,
                description="输出格式：md / docx / pdf，留空用默认值",
                required=False,
            ),
        ],
    )
    async def handle_create_doc(
        self, title: str = "", content: str = "", format: str = "", **kwargs: Any
    ) -> Dict[str, Any]:
        """生成文档并通过文件能力发送到当前聊天。"""

        del kwargs
        text = str(content or "").strip()
        if not text:
            return {"name": "create_doc", "content": "没有可生成的内容"}

        max_chars = self.config.doc.max_content_chars
        if len(text) > max_chars:
            return {
                "name": "create_doc",
                "content": f"内容太长（{len(text)} 字符），上限 {max_chars} 字符，删减后再试",
            }

        fmt = str(format or self.config.doc.default_format).strip().lower()
        if fmt not in SUPPORTED_FORMATS:
            return {
                "name": "create_doc",
                "content": f"不支持的格式：{fmt}（可选 {' / '.join(SUPPORTED_FORMATS)}）",
            }

        stem = sanitize_stem(title)
        toolchain = self._toolchain()
        markdown = compose_markdown(stem, text)

        try:
            with tempfile.TemporaryDirectory(prefix="xiaoruan-docgen-") as temp:
                output_dir = Path(temp)
                path = await asyncio.to_thread(
                    render_document,
                    markdown,
                    output_dir,
                    stem,
                    fmt,
                    toolchain,
                    self.config.doc.timeout_seconds,
                )
                uploaded = await self.ctx.files.upload(
                    path, name=path.name, mime_type=mime_type_for(fmt)
                )
                file_ref = str(uploaded["file_ref"])
                await self.ctx.files.send(file_ref)
        except RenderError as exc:
            self.ctx.logger.warning("文档生成失败：%s", exc)
            return {"name": "create_doc", "content": f"文档生成失败：{exc}"}
        except Exception as exc:
            self.ctx.logger.warning("发送文档失败：%s", exc, exc_info=True)
            return {"name": "create_doc", "content": f"文档生成成功，但发送失败：{exc}"}

        filename = path.name
        return {
            "name": "create_doc",
            "content": f"已生成并发送文档：{filename}",
            "data": {"filename": filename, "format": fmt, "file_ref": file_ref},
        }

    @API("check_env", description="检查本机文档转换工具链（pandoc / LibreOffice）是否就绪", version="1")
    async def webui_check_env(self) -> Dict[str, Any]:
        toolchain = self._toolchain()
        return {
            "success": True,
            "toolchain": describe_toolchain(toolchain),
            "pandoc": find_executable(toolchain.pandoc, "pandoc") or "",
            "soffice": find_executable(toolchain.soffice, "soffice")
            or find_executable("", "libreoffice")
            or "",
            "default_format": self.config.doc.default_format,
        }


def create_plugin() -> DocGenPlugin:
    """创建文档生成插件实例。"""

    return DocGenPlugin()
