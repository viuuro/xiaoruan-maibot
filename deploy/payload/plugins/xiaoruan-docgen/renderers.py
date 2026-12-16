"""把 Markdown 内容渲染成可发送的文档文件。

三种输出：
  md   直接落盘，零外部依赖
  docx 调 pandoc 转换，支持 reference.docx 套样式和代码高亮
  pdf  先出 docx，再用 LibreOffice headless 转 PDF

外部工具缺失时抛 RenderError，消息里带上可读的原因。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import shutil
import subprocess

MIME_TYPES = {
    "md": "text/markdown",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}


class RenderError(RuntimeError):
    """渲染失败，异常消息面向用户可读。"""


@dataclass(frozen=True)
class Toolchain:
    """外部转换工具的配置。"""

    pandoc: str = "pandoc"
    soffice: str = "soffice"
    reference_docx: str = ""
    highlight_style: str = "tango"


def find_executable(configured: str, fallback_name: str = "") -> str | None:
    """按「配置的路径 -> PATH 查找」的顺序找可执行文件。"""
    for candidate in (configured.strip(), fallback_name):
        if not candidate:
            continue
        path = Path(candidate)
        if path.is_file():
            return str(path)
        found = shutil.which(candidate)
        if found:
            return found
    return None


def describe_toolchain(toolchain: Toolchain) -> str:
    """返回一行工具链状态，给日志和自检接口用。"""
    pandoc = find_executable(toolchain.pandoc, "pandoc")
    soffice = find_executable(toolchain.soffice, "soffice") or find_executable("", "libreoffice")
    return f"pandoc={'可用' if pandoc else '缺失'} soffice={'可用' if soffice else '缺失'}"


def compose_markdown(title: str, content: str) -> str:
    """正文没有标题时补一行 H1，方便生成的 Word / PDF 有个开头。"""
    body = content.strip()
    if body.lstrip().startswith("#"):
        return body + "\n"
    return f"# {title}\n\n{body}\n"


def render_document(
    markdown_text: str,
    output_dir: Path,
    stem: str,
    fmt: str,
    toolchain: Toolchain,
    timeout: float,
) -> Path:
    """把 Markdown 渲染成指定格式的文件，返回生成的文件路径。"""
    normalized = fmt.strip().lower()
    if normalized == "md":
        return _write_markdown(markdown_text, output_dir, stem)
    if normalized == "docx":
        return _write_docx(markdown_text, output_dir, stem, toolchain, timeout)
    if normalized == "pdf":
        docx_path = _write_docx(markdown_text, output_dir, stem, toolchain, timeout)
        return _convert_docx_to_pdf(docx_path, output_dir, toolchain, timeout)
    raise RenderError(f"不支持的格式：{fmt}（可选 md / docx / pdf）")


def mime_type_for(fmt: str) -> str:
    """按格式取 MIME 类型，未知格式回落到八位字节流。"""
    return MIME_TYPES.get(fmt.strip().lower(), "application/octet-stream")


def _run(command: list[str], timeout: float, action: str) -> str:
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise RenderError(f"{action}超时（{timeout:.0f} 秒）") from exc
    except OSError as exc:
        raise RenderError(f"{action}无法启动：{exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-300:]
        raise RenderError(f"{action}失败（退出码 {proc.returncode}）：{detail}")
    return proc.stdout


def _write_markdown(markdown_text: str, output_dir: Path, stem: str) -> Path:
    path = output_dir / f"{stem}.md"
    path.write_text(markdown_text, encoding="utf-8")
    return path


def _write_docx(
    markdown_text: str,
    output_dir: Path,
    stem: str,
    toolchain: Toolchain,
    timeout: float,
) -> Path:
    pandoc = find_executable(toolchain.pandoc, "pandoc")
    if not pandoc:
        raise RenderError("没有找到 pandoc，无法生成 docx。请先安装 pandoc，或在配置里指定 tooling.pandoc_path")

    source = output_dir / f"{stem}.source.md"
    source.write_text(markdown_text, encoding="utf-8")
    target = output_dir / f"{stem}.docx"

    command = [
        pandoc,
        str(source),
        "-f",
        "markdown",
        "-t",
        "docx",
        "-o",
        str(target),
        "--highlight-style",
        toolchain.highlight_style,
    ]
    if toolchain.reference_docx:
        reference = Path(toolchain.reference_docx)
        if not reference.is_file():
            raise RenderError(f"reference_docx 不存在：{reference}")
        command.extend(["--reference-doc", str(reference)])

    _run(command, timeout, "pandoc 转换 docx")
    if not target.is_file():
        raise RenderError("pandoc 没有产出 docx 文件")
    return target


def _convert_docx_to_pdf(
    docx_path: Path,
    output_dir: Path,
    toolchain: Toolchain,
    timeout: float,
) -> Path:
    soffice = find_executable(toolchain.soffice, "soffice") or find_executable("", "libreoffice")
    if not soffice:
        raise RenderError("没有找到 LibreOffice（soffice），无法生成 pdf。请先安装 libreoffice，或在配置里指定 tooling.soffice_path")

    profile = (output_dir / ".lo_profile").resolve()
    command = [
        soffice,
        "--headless",
        "--norestore",
        f"-env:UserInstallation={profile.as_uri()}",
        "--convert-to",
        "pdf",
        "--outdir",
        str(output_dir),
        str(docx_path),
    ]

    _run(command, timeout, "LibreOffice 转换 pdf")
    target = docx_path.with_suffix(".pdf")
    if not target.is_file():
        raise RenderError("LibreOffice 没有产出 pdf 文件")
    return target
