# -*- coding: utf-8 -*-
"""
共享工具模块（学术稿件审查台）
提供：配置加载、论文内容读取、结果写出。
所有检测模块与主控脚本都依赖本模块，避免重复代码、并让 config.json 真正生效。
跨平台：Windows / Linux / macOS。
"""
import sys, os, json, re

# 路径自定位：本文件位于 <skill>/scripts/common.py
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPTS_DIR)          # <skill> 根目录
CONFIG_PATH = os.path.join(SKILL_DIR, 'config.json')


def normalize_path(p):
    """路径归一化：把 Git-Bash / MSYS / Cygwin 的 Unix 风格路径转成 Windows 原生路径。

    典型场景：在 WorkBuddy 的 Bash（Git Bash）里路径常写成 /c/Users/foo/paper.docx，
    但原生 Windows Python 不认识 /c/ 这种前缀，会当相对路径导致“文件找不到”。
    统一在路径入口转换，用户随手怎么写都能跑：
      /c/Users/foo  -> C:/Users/foo
      /cygdrive/c/foo -> C:/foo
    其他平台或已经是原生路径则原样返回。
    """
    if not p:
        return p
    p = str(p).strip()
    m = re.match(r'^/([a-zA-Z])/(.*)$', p)
    if m:
        return m.group(1).upper() + ':/' + m.group(2)
    m = re.match(r'^/cygdrive/([a-zA-Z])/(.*)$', p)
    if m:
        return m.group(1).upper() + ':/' + m.group(2)
    return p


def write_result(output_dir, module_file, result):
    """将模块结果写回 <module>_result.json。"""
    out = os.path.join(normalize_path(output_dir), os.path.basename(module_file).replace('.py', '') + '_result.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)


def ensure_utf8():
    """Windows 控制台 UTF-8 适配；其他平台默认 UTF-8，无需处理。"""
    if sys.platform == 'win32':
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass


def load_config():
    """加载 skill 根目录的 config.json；缺失或损坏时返回空字典。"""
    try:
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


# 全局配置（脚本启动时加载一次）
CFG = load_config()


def read_paper_content(filepath):
    """按扩展名读取论文纯文本，失败返回 None（不静默吞错，由调用方记录）。"""
    filepath = normalize_path(filepath)
    ext = os.path.splitext(filepath)[1].lower()

    if ext == '.docx':
        try:
            from docx import Document
            doc = Document(filepath)
            paras = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        paras.append(cell.text)
            return '\n'.join(paras)
        except ImportError:
            return None
        except Exception:
            return None

    if ext == '.pdf':
        try:
            import pdfplumber
            with pdfplumber.open(filepath) as pdf:
                pages = [p.extract_text() for p in pdf.pages if p.extract_text()]
            return '\n\n'.join(pages)
        except ImportError:
            return None
        except Exception:
            return None

    if ext in ('.txt', '.md'):
        for enc in ['utf-8', 'gbk', 'gb18030', 'latin-1']:
            try:
                with open(filepath, 'r', encoding=enc) as f:
                    return f.read()
            except (UnicodeDecodeError, UnicodeError):
                continue
        return None

    # 未知扩展名：尝试按文本读
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception:
        return None


def get_text(input_path, output_dir=None):
    """优先读取 output 目录下的内容缓存（由主控写入），否则直接读取输入文件。"""
    input_path = normalize_path(input_path)
    if output_dir:
        cache = os.path.join(normalize_path(output_dir), '_content_cache.txt')
        if os.path.exists(cache):
            try:
                with open(cache, 'r', encoding='utf-8') as f:
                    return f.read()
            except Exception:
                pass
    return read_paper_content(input_path)


def write_result(output_dir, module_file, result):
    """将模块结果写回 <module>_result.json。"""
    name = os.path.basename(module_file).replace('.py', '')
    out = os.path.join(output_dir, name + '_result.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
