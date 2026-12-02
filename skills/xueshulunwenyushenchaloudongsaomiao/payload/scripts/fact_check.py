# -*- coding: utf-8 -*-
"""
模块4：🧠 内容真伪检测
检测：通用事实交叉验证、统计合理性、逻辑谬误、因果关系滥用、自相矛盾
依赖 common 模块。事实库为学科通用条目，可按需在 FACT_BASE 扩展。
"""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ensure_utf8, get_text, write_result, CFG

ensure_utf8()

# 学科通用事实库（可扩展）
FACT_BASE = {
    "P值含义": {
        "fact": "P<0.05 表示统计显著，P<0.01 表示高度显著；显著性不等于'证明'",
        "keywords": ["P值", "显著性", "p<", "P<"],
        "wrong_patterns": ["证明了", "绝对正确", "完全有效"],
    },
    "相关系数范围": {
        "fact": "皮尔逊相关系数取值应在 [-1, 1] 之间",
        "keywords": ["相关系数", "r=", "r =", "相关分析"],
        "wrong_patterns": [],
    },
    "大样本定律": {
        "fact": "中心极限定理要求 n≥30 才近似正态分布，小样本宜用非参数检验",
        "keywords": ["样本量", "正态分布", "t检验"],
        "wrong_patterns": [],
    },
}


def detect_fact_issues(text):
    issues = []
    score = 100
    details = []

    lines = text.split('\n')

    # 1. 内置事实库核验
    details.append("**内置事实核验**：")
    for fact_name, fact_info in FACT_BASE.items():
        for kw_pattern in fact_info["keywords"]:
            if re.search(kw_pattern, text):
                has_error = False
                error_match = None
                for wrong in fact_info["wrong_patterns"]:
                    cm = re.search(f'.{{0,50}}{re.escape(wrong)}.{{0,50}}', text)
                    if cm:
                        has_error = True
                        error_match = cm
                        break
                if has_error and error_match:
                    line_num = text[:error_match.start()].count('\n') + 1
                    issues.append({"level": "critical",
                                    "msg": f"「{fact_name}」可能表述有误——{fact_info['fact']}",
                                    "location": f"第{line_num}行"})
                    score -= 20
                    details.append(f"- 🔴 [{fact_name}] 发现疑似错误表述")
                else:
                    details.append(f"- ✅ [{fact_name}] 已检查，未发现明显错误")
                break

    # 2. 统计数据合理性
    stats_patterns = [
        (r'相关系数\s*(?:[rR]\s*[=＝])?\s*([+-]?\d+\.?\d*)', "相关系数", -1, 1),
        (r'(?:有效率|成功率|合格率|通过率|达标率)\s*(?:为|达|：)?\s*(\d+\.?\d*)%', "百分比数据", 0, 100),
        (r'提升[了之]?\s*(\d+\.?\d*)%(?!\s*[-—])', "提升幅度", 0, 500),
        (r'均值\s*(?:为|达|：)?\s*(\d+\.?\d*)(?:\s*[±±]\s*\d+\.?\d*)?', "均值", None, None),
        (r'标准差\s*(?:为|：)?\s*(\d+\.?\d*)', "标准差", 0, None),
    ]
    details.append("\n**统计数据合理性**：")
    stat_checks = 0
    for pattern, label, min_val, max_val in stats_patterns:
        for m in re.finditer(pattern, text):
            try:
                val = float(m.group(1))
                stat_checks += 1
                line_num = text[:m.start()].count('\n') + 1
                if min_val is not None and val < min_val:
                    issues.append({"level": "warning", "msg": f"「{label}」值={val}，低于合理下限{min_val}",
                                    "location": f"第{line_num}行"})
                    score -= 5
                if max_val is not None and val > max_val:
                    issues.append({"level": "critical", "msg": f"「{label}」值={val}，超出合理上限{max_val}",
                                    "location": f"第{line_num}行"})
                    score -= 10
                if '%' in m.group(0) and '.' in m.group(1):
                    dec = len(m.group(1).split('.')[-1])
                    if dec >= 2:
                        issues.append({"level": "info", "msg": f"「{label}」精确到小数点后{dec}位（{val}%），原始数据是否支持此精度？",
                                        "location": f"第{line_num}行"})
            except (ValueError, IndexError):
                continue
    details.append(f"- 共检查 {stat_checks} 组统计数据" if stat_checks else "- 未发现明确的统计数据")

    # 3. 逻辑谬误
    fallacy_patterns = [
        (r'因为.*?所以.*?因此.*?所以', "循环推理/重复论证"),
        (r'(?:显然|不言而喻|众所周知|毫无疑问|大家都清楚)', "诉诸常识（缺乏论证）"),
        (r'(?:A组|实验组).*?(?:优于|好于|胜过).*?(?:B|对照)', "结论先行（需看数据支撑）"),
        (r'.{0,30}(?:大幅|显著|急剧|飞速).{0,30}(?:提升|增长|改善).{0,5}$', "形容词堆砌无数据"),
    ]
    for pattern, name in fallacy_patterns:
        for m in list(re.finditer(pattern, text))[:2]:
            line_num = text[:m.start()].count('\n') + 1
            issues.append({"level": "warning", "msg": f"疑似{name}：「{m.group()[:50]}...」",
                            "location": f"第{line_num}行"})
            score -= 5

    # 4. 因果滥用
    causation = re.findall(r'(?:.{10,50})(?:导致|引起|使得|造成|促使)(.{10,50})', text)
    if len(causation) > 3:
        details.append(f"\n**因果声明**：发现{len(causation)}处因果关系表述")
        for ca in causation[:2]:
            if '相关' not in ca and '可能' not in ca and '或许' not in ca:
                pos = text.find(ca)
                line_num = text[:max(0, pos)].count('\n') + 1
                issues.append({"level": "info", "msg": "因果关系断言——横断面研究通常只能说明相关，不能断言因果",
                                "location": f"第{line_num}行附近"})

    # 5. 自相矛盾
    neg = bool(re.search(r'(?:不|未|没有)(?:显著|明显|有效)', text))
    pos = bool(re.search(r'(?:显著|明显|有效)(?:提升|改善|提高|促进)', text))
    if neg and pos:
        sections = re.split(r'[一二三四五六七八九十]、', text)
        if any(re.search(r'(?:不|未|没有)(?:显著|明显|有效)', s) and re.search(r'(?:显著|明显|有效)(?:提升|改善|提高|促进)', s) for s in sections):
            issues.append({"level": "warning", "msg": "同一部分同时出现否定性与肯定性结论，可能自相矛盾",
                            "location": "结果/结论部分"})
            score -= 8

    score = max(0, min(100, score))
    return {"error": None, "score": score, "issues": issues, "details": '\n'.join(details)}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='内容真伪检测')
    parser.add_argument('--input', '-i', required=True)
    parser.add_argument('--output', '-o', required=True)
    args = parser.parse_args()
    text = get_text(args.input, args.output) or ''
    result = detect_fact_issues(text)
    write_result(args.output, __file__, result)
    print(f"✅ 内容真伪检测完成：{result['score']}分，发现{len(result['issues'])}项问题")


if __name__ == '__main__':
    main()
