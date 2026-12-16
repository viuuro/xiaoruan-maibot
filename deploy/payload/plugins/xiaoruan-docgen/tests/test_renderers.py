"""renderers 和标题/文件名处理的离线测试。

不依赖 MaiBot 主程序，只测纯函数和本地工具链（pandoc / LibreOffice 有就跑，没有就跳过）。
"""

import importlib
import pathlib
import shutil
import sys
import tempfile
import types

PLUGIN_DIR = pathlib.Path(__file__).resolve().parent.parent

pkg = types.ModuleType("docgentest")
pkg.__path__ = [str(PLUGIN_DIR)]
sys.modules["docgentest"] = pkg

renderers = importlib.import_module("docgentest.renderers")
plugin = importlib.import_module("docgentest.plugin")

passed = 0
failed = 0


def check(label, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✓ {label}")
    else:
        failed += 1
        print(f"  ✗ {label}  {detail}")


print("=== 1. 文件名清洗 ===")
check("正常标题原样保留", plugin.sanitize_stem("Python 入门") == "Python 入门")
check("去掉非法字符", "/" not in plugin.sanitize_stem("a/b\\c:d*e?f"))
check("空标题有兜底名", plugin.sanitize_stem("") == "小软文档")
check("超长标题截断", len(plugin.sanitize_stem("字" * 100)) <= 60)

print("\n=== 2. Markdown 标题补全 ===")
composed = renderers.compose_markdown("示例", "正文内容")
check("无标题时补 H1", composed.startswith("# 示例\n\n正文内容"))
check("已有标题时不重复补", renderers.compose_markdown("示例", "# 已有\n\n正文").startswith("# 已有"))

print("\n=== 3. md 渲染 ===")
with tempfile.TemporaryDirectory() as temp:
    output = pathlib.Path(temp)
    path = renderers.render_document("# hi\n\n```python\nprint(1)\n```\n", output, "demo", "md", renderers.Toolchain(), 30)
    check("md 文件已生成", path.is_file() and path.suffix == ".md")
    check("内容写对", "print(1)" in path.read_text(encoding="utf-8"))

print("\n=== 4. 格式与 MIME ===")
check("md MIME", renderers.mime_type_for("md").startswith("text/"))
check("docx MIME 含 wordprocessingml", "wordprocessingml" in renderers.mime_type_for("docx"))
check("pdf MIME", renderers.mime_type_for("pdf") == "application/pdf")
try:
    renderers.render_document("x", pathlib.Path(tempfile.gettempdir()), "x", "rtf", renderers.Toolchain(), 5)
    check("不支持的格式应报错", False, "没有抛异常")
except renderers.RenderError as exc:
    check("不支持的格式应报错", "不支持" in str(exc))

print("\n=== 5. 工具链缺失时报错 ===")
try:
    renderers.render_document(
        "x", pathlib.Path(tempfile.gettempdir()), "x", "docx",
        renderers.Toolchain(pandoc="/nonexistent/pandoc-xyz"), 5,
    )
    check("找不到 pandoc 应报错", False, "没有抛异常")
except renderers.RenderError as exc:
    check("找不到 pandoc 应报错", "pandoc" in str(exc))

print("\n=== 6. docx / pdf（视本机工具链） ===")
if shutil.which("pandoc"):
    with tempfile.TemporaryDirectory() as temp:
        path = renderers.render_document("# t\n\n```python\nprint(1)\n```\n", pathlib.Path(temp), "demo", "docx", renderers.Toolchain(), 60)
        check("docx 已生成", path.is_file() and path.read_bytes()[:2] == b"PK")
else:
    print("  - 跳过 docx（本机没有 pandoc）")

if shutil.which("pandoc") and (shutil.which("soffice") or shutil.which("libreoffice")):
    with tempfile.TemporaryDirectory() as temp:
        path = renderers.render_document("# t\n\n正文\n", pathlib.Path(temp), "demo", "pdf", renderers.Toolchain(), 120)
        check("pdf 已生成", path.is_file() and path.read_bytes()[:4] == b"%PDF")
else:
    print("  - 跳过 pdf（本机缺 pandoc 或 LibreOffice）")

print(f"\n通过 {passed}，失败 {failed}")
sys.exit(1 if failed else 0)
