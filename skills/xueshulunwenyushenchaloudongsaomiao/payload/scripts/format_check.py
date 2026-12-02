# -*- coding: utf-8 -*-
"""
模块1：📐 排版规范检测
检测：标题层级、图表编号连续性、摘要/关键词格式、参考文献 GB/T 7714、字数
依赖 common 模块（配置加载 + 读取）。
"""
import sys, os, re, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ensure_utf8, get_text, write_result, CFG

ensure_utf8()


def detect_format_issues(text):
    issues = []
    score = 100
    details = []

    lines = text.split('\n')

    # 1. 标题层级检测
    heading_patterns = {
        'chinese_num': re.compile(r'^[一二三四五六七八九十]+、'),
        'paren_chinese': re.compile(r'^（[一二三四五六七八九十]+）'),
        'arabic_num': re.compile(r'^\d+\.'),
        'paren_arabic': re.compile(r'^（\d+）'),
        'circled': re.compile(r'^[①②③④⑤⑥⑦⑧⑨⑩]'),
    }
    headings_found = []
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        for htype, pattern in heading_patterns.items():
            if pattern.match(stripped):
                headings_found.append((i, htype, stripped[:30]))
                break

    if headings_found:
        types_order = [h[1] for h in headings_found]
        normal_flow = ['chinese_num', 'paren_chinese', 'arabic_num', 'paren_arabic']
        for idx in range(1, len(types_order)):
            prev = normal_flow.index(types_order[idx-1]) if types_order[idx-1] in normal_flow else 99
            curr = normal_flow.index(types_order[idx]) if types_order[idx] in normal_flow else 99
            if curr < prev - 1 and curr != 99:
                issues.append({"level": "warning",
                                "msg": f"标题层级可能存在跳级：第{headings_found[idx][0]}行「{headings_found[idx][2]}」",
                                "location": f"第{headings_found[idx][0]}行"})
                score -= 5
                break

    # 2. 图表编号连续性
    fig_pattern = re.compile(r'(图|表)\s*(\d+)[\-\.\s]*(\d+)?', re.IGNORECASE)
    figures, tables = [], []
    for i, line in enumerate(lines, 1):
        for m in fig_pattern.finditer(line):
            if m.group(1) == '图':
                figures.append((int(m.group(2)), i))
            else:
                tables.append((int(m.group(2)), i))

    if len(figures) > 1:
        nums = [f[0] for f in figures]
        if nums != sorted(nums) or len(set(nums)) != len(nums):
            issues.append({"level": "warning",
                            "msg": f"图编号不连续或重复，编号：{nums}", "location": "全文"})
            score -= 5
    if len(tables) > 1:
        nums = [t[0] for t in tables]
        if nums != sorted(nums) or len(set(nums)) != len(tables):
            issues.append({"level": "warning",
                            "msg": f"表编号不连续或重复，编号：{nums}", "location": "全文"})
            score -= 5

    # 3. 摘要/关键词格式
    abstract_match = re.search(r'(摘要|Abstract|【摘要】|【提要】)', text, re.IGNORECASE)
    keyword_match = re.search(r'(关键词|关键词：|关键词:|Key\s*words?|【关键词】)', text, re.IGNORECASE)

    if not abstract_match:
        issues.append({"level": "warning", "msg": "未找到摘要部分，学术论文通常需要中英文摘要",
                        "location": "文首"})
        score -= 8
    else:
        abs_pos = abstract_match.start()
        after = text[abs_pos:abs_pos+800]
        kw_search = re.search(r'关键词|Key\s*words?', after, re.IGNORECASE)
        abstract_text = after[:kw_search.start()] if kw_search else after[:300]
        clean_len = len(re.sub(r'\s', '', abstract_text))
        if clean_len < 150:
            issues.append({"level": "warning", "msg": f"摘要过短（约{clean_len}字），一般要求200-300字",
                            "location": "摘要部分"})
            score -= 5
        elif clean_len > 600:
            issues.append({"level": "info", "msg": f"摘要偏长（约{clean_len}字），建议精简到300字以内",
                            "location": "摘要部分"})

    if not keyword_match:
        issues.append({"level": "warning", "msg": "未找到关键词部分，通常需要3-5个关键词",
                        "location": "摘要后"})
        score -= 8
    else:
        kw_pos = keyword_match.start()
        kw_section = text[kw_pos:kw_pos+200]
        kw_count = len(re.split(r'[；;，,\s]+', kw_section.split('：')[-1].split(':')[-1].strip()))
        if kw_count < 2:
            issues.append({"level": "info", "msg": f"关键词数量偏少（约{kw_count}个），建议3-5个",
                            "location": "关键词部分"})
        elif kw_count > 8:
            issues.append({"level": "info", "msg": f"关键词过多（约{kw_count}个），建议精选3-5个",
                            "location": "关键词部分"})

    # 4. 参考文献格式初检
    ref_section = re.search(r'(参考文献|References|资料来源|引用文献)[\s\S]{0,50}', text, re.IGNORECASE)
    if ref_section:
        ref_text = text[ref_section.end():]
        next_h1 = re.search(r'^[一二三四五六七八九十]+、', ref_text, re.MULTILINE)
        if next_h1:
            ref_text = ref_text[:next_h1.start()]
        ref_lines = [l.strip() for l in ref_text.split('\n')
                     if l.strip() and re.match(r'\[\d+\]', l.strip())]
        if not ref_lines:
            ref_lines = [l.strip() for l in ref_text.split('\n') if l.strip()]
        format_errors = 0
        checked = min(len(ref_lines), 10)
        for rl in ref_lines[:checked]:
            if not re.match(r'\[\d+\]', rl):
                format_errors += 1
            if not re.search(r'19\d{2}|20\d{2}', rl):
                format_errors += 1
        if checked > 0 and format_errors > checked * 0.5:
            issues.append({"level": "warning",
                            "msg": f"参考文献格式可能不符合GB/T 7714（前{checked}条中有{format_errors}条疑似问题）",
                            "location": "参考文献部分"})
            score -= 8
    else:
        issues.append({"level": "critical", "msg": "未找到参考文献部分，学术论文必须有参考文献",
                        "location": "全文"})
        score -= 15

    # 5. 段落均匀性（与 AI 检测联动，仅提示）
    para_lengths = [len(re.sub(r'\s', '', p)) for p in lines if len(re.sub(r'\s', '', p)) > 20]
    if len(para_lengths) > 5:
        mean_len = statistics.mean(para_lengths)
        std_len = statistics.stdev(para_lengths) if len(para_lengths) > 1 else 0
        cv = std_len / mean_len if mean_len > 0 else 0
        if cv < 0.25:
            issues.append({"level": "info",
                            "msg": f"段落长度过于均匀（变异系数={cv:.2f}），人工写作通常变化更大",
                            "location": "全文"})

    # 6. 字数统计
    total_chars = len(re.sub(r'\s', '', text))
    details.append("**基本信息**：")
    details.append(f"- 纯文字数：{total_chars}；行数：{len(lines)}；段落数(>20字)：{len(para_lengths)}")
    if total_chars < 2000:
        issues.append({"level": "warning", "msg": f"论文字数偏少（约{total_chars}字），一般期刊要求3000-8000字",
                        "location": "全文"})
        score -= 10
    elif total_chars > 20000:
        issues.append({"level": "info", "msg": f"论文字数较多（约{total_chars}字），确认是否超出目标期刊限制",
                        "location": "全文"})

    score = max(0, min(100, score))
    return {"error": None, "score": score, "issues": issues, "details": '\n'.join(details),
            "stats": {"total_chars": total_chars, "line_count": len(lines), "para_count": len(para_lengths)}}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='排版规范检测')
    parser.add_argument('--input', '-i', required=True)
    parser.add_argument('--output', '-o', required=True)
    args = parser.parse_args()
    text = get_text(args.input, args.output) or ''
    result = detect_format_issues(text)
    write_result(args.output, __file__, result)
    print(f"✅ 排版规范检测完成：{result['score']}分，发现{len(result['issues'])}项问题")


if __name__ == '__main__':
    main()
