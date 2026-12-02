# -*- coding: utf-8 -*-
"""
模块2：🔎 内容真实性检测
检测：数据前后一致性、引用文献格式/年份合理性、数据来源标注、夸大表述
依赖 common 模块。
"""
import sys, os, re
from collections import defaultdict
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ensure_utf8, get_text, write_result, CFG

ensure_utf8()
CUR_YEAR = datetime.now().year


def detect_authenticity_issues(text):
    issues = []
    score = 100
    details = []

    lines = text.split('\n')

    # 1. 数据索引与交叉验证
    data_patterns = [
        (r'样本[量数]?[为是]?\s*(\d+)\s*(人|名|例|份|个|所|校|组|班)?', "样本量"),
        (r'(\d+)\s*(人|名|例|份|个|所|校|组|班|人次)?(?:参与|参加|受访|调查|测试|实验)', "参与规模"),
        (r'有效率?\s*(?:为|达|：)?\s*(\d+\.?\d*)%', "有效率"),
        (r'提高[了之]?\s*(\d+\.?\d*)%(?!\s*[-—])', "提升幅度"),
        (r'增长[了之]?\s*(\d+\.?\d*)%', "增长率"),
        (r'(\d+\.?\d*)%?(?:的?(?:学生|教师|受访者|被试))', "比例数据"),
        (r'(?:历时|持续|经过)\s*(\d+)\s*(个月?|周|年|天|课时)', "时间跨度"),
        (r'(\d+)\s*(所|个)?(?:学校|单位|机构)', "机构数量"),
        (r'P?[＜<]\s*0\.0(\d)|P?[＞>]\s*0\.0(\d)|(?:显著)(?:相关|差异|影响)', "统计显著性"),
    ]

    data_index = defaultdict(list)
    for i, line in enumerate(lines, 1):
        for pattern, label in data_patterns:
            for m in re.finditer(pattern, line):
                val = m.group(1) if m else ''
                data_index[label].append((val, line.strip()[:40], i))

    details.append(f"**数据索引（共提取{sum(len(v) for v in data_index.values())}条）**：")
    for dtype, entries in sorted(data_index.items()):
        if len(entries) <= 3:
            for val, loc, ln in entries:
                details.append(f"- [{dtype}] {val} → 第{ln}行「{loc}」")
        else:
            details.append(f"- [{dtype}] 共{len(entries)}处，值分布：{[e[0] for e in entries]}")
        if len(entries) > 1:
            unique_vals = set(e[0] for e in entries)
            if len(unique_vals) > 1:
                issues.append({"level": "critical",
                                "msg": f"「{dtype}」前后不一致：同一指标出现不同值 {unique_vals}",
                                "location": f"第{entries[0][2]}-{entries[-1][2]}行"})
                score -= 20

    # 2. 引用文献真实性核验
    ref_section_match = re.search(r'参考文献[\s\S]*$', text)
    refs_found = []
    fake_indicators = 0
    if ref_section_match:
        ref_text = ref_section_match.group()
        ref_pattern = re.compile(
            r'\[(\d+)\]\s*'           # 序号
            r'([^\]]+?)\s*\.'          # 作者
            r'\s*([^.]+?)\s*'          # 题名
            r'\[([JMCDRPABNK])\]\s*'   # 文献类型标识
            r'.*?'
            r'(19\d{2}|20\d{2})',
            re.DOTALL)
        for m in ref_pattern.finditer(ref_text):
            ref_info = {"index": int(m.group(1)), "author": m.group(2).strip()[:30],
                        "title": m.group(3).strip()[:50], "type": m.group(4), "year": m.group(5)}
            refs_found.append(ref_info)
            author = ref_info["author"]
            if re.match(r'^[A-Za-z]{2,15}$', author) and len(author) < 4:
                fake_indicators += 1
            year = int(ref_info["year"])
            if year > CUR_YEAR:
                issues.append({"level": "critical",
                                "msg": f"参考文献[{ref_info['index']}] 年份为{year}年（未来年份），疑似错误",
                                "location": f"参考文献[{ref_info['index']}]"})
                score -= 10

    details.append(f"\n**引用文献核验**：检测到 {len(refs_found)} 条格式化参考文献")
    if fake_indicators > 0:
        details.append(f"- ⚠️ {fake_indicators:.1f} 个虚构嫌疑指标（仅作提示，需人工核实）")

    # 3. 数据来源标注
    has_data_source = bool(re.search(r'(数据来源|资料来源|据.*?统计|根据.*?调查|来自|来源于|出自)', text))
    if not has_data_source and len(data_index) > 5:
        issues.append({"level": "warning", "msg": "文中包含多组数据但未明确标注数据来源", "location": "全文"})
        score -= 8

    # 4. 夸大/绝对化表述
    absolute_patterns = [
        (r'(?:完全|绝对|100%|毫无|从未|所有|全部)(?:都|一致|认同|肯定|有效)', "绝对化表述"),
        (r'(?:首次|首创|开创性|填补空白|国内外领先|世界一流)', "夸大原创性"),
        (r'(?:重大突破|革命性|颠覆性|里程碑式)', "过度夸张"),
    ]
    for pattern, label in absolute_patterns:
        matches = list(re.finditer(pattern, text))
        if matches:
            for m in matches[:3]:
                line_num = text[:m.start()].count('\n') + 1
                issues.append({"level": "warning",
                                "msg": f"发现{label}：「{m.group()}」——编辑部通常要求有充分证据支持",
                                "location": f"第{line_num}行"})
            score -= min(5, len(matches) * 2)

    score = max(0, min(100, score))
    return {"error": None, "score": score, "issues": issues, "details": '\n'.join(details),
            "data_index": {k: v for k, v in data_index.items()}, "ref_count": len(refs_found)}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='内容真实性检测')
    parser.add_argument('--input', '-i', required=True)
    parser.add_argument('--output', '-o', required=True)
    args = parser.parse_args()
    text = get_text(args.input, args.output) or ''
    result = detect_authenticity_issues(text)
    write_result(args.output, __file__, result)
    print(f"✅ 内容真实性检测完成：{result['score']}分，发现{len(result['issues'])}项问题")


if __name__ == '__main__':
    main()
