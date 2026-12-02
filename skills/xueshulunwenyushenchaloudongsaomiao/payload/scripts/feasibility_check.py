# -*- coding: utf-8 -*-
"""
模块3：⚙️ 可行性检测
检测：研究方法合理性、样本量充足性、时间线现实性、资源匹配、逻辑链完整性
依赖 common 模块。
"""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ensure_utf8, get_text, write_result, CFG

ensure_utf8()


def detect_feasibility_issues(text):
    issues = []
    score = 100
    details = []

    # 1. 研究方法识别
    method_keywords = {
        '文献研究法': ['文献', '资料收集', '综述', '梳理'],
        '问卷调查法': ['问卷', '调查', '量表', '李克特'],
        '实验研究法': ['实验组', '对照组', '前测', '后测', '干预'],
        '行动研究法': ['行动研究', '计划-行动-观察-反思', '循环'],
        '案例研究法': ['案例', '个案', '深度访谈'],
        '数理统计法': ['SPSS', '相关分析', '回归分析', 't检验', '方差分析', '显著性'],
        '比较研究法': ['对比', '比较', '差异分析'],
        '观察法': ['观察', '记录表', '行为观察'],
    }
    methods_found = {}
    for method, kws in method_keywords.items():
        count = sum(len(re.findall(kw, text)) for kw in kws)
        if count > 0:
            methods_found[method] = count

    details.append("**研究方法识别**：")
    if methods_found:
        for method, count in sorted(methods_found.items(), key=lambda x: -x[1]):
            details.append(f"- ✅ {method}（提及{count}次）")
    else:
        issues.append({"level": "warning", "msg": "未明确识别到具体研究方法，学术论文应明确说明",
                        "location": "全文"})
        score -= 10

    method_count = len(methods_found)
    if method_count == 1:
        details.append("- ℹ️ 仅使用一种方法，确认是否足够支撑结论")
    elif method_count >= 5:
        issues.append({"level": "warning", "msg": f"同时使用{method_count}种方法，需确认每种都有实质运用",
                        "location": "方法论部分"})
        score -= 5

    # 2. 样本量评估
    sample_matches = re.findall(r'(?:样本|被试|调查对象|研究对象|参与)(?:量|数|为是)?[：:]\s*(\d+)', text)
    if not sample_matches:
        sample_matches = re.findall(r'(\d+)\s*(?:名?学生|名?教师|名?人|个?样本|例?被试)\b', text)
    if sample_matches:
        sample_size = max(int(s) for s in sample_matches)
        details.append(f"\n**样本量评估**：声明最大样本量 = {sample_size}")
        if '问卷调查法' in methods_found or '数理统计法' in methods_found:
            if sample_size < 30:
                issues.append({"level": "critical", "msg": f"样本量仅{sample_size}，统计推断通常要求n≥30",
                                "location": "研究设计部分"})
                score -= 15
            elif sample_size < 100:
                issues.append({"level": "info", "msg": f"样本量{sample_size}，推广性结论建议扩至100+",
                                "location": "研究设计部分"})
        if '实验研究法' in methods_found and sample_size < 20:
            issues.append({"level": "warning", "msg": f"实验研究样本量{sample_size}偏小，每组至少10-15人保证统计效力",
                            "location": "实验设计部分"})
            score -= 8
    else:
        if any(m in methods_found for m in ['问卷调查法', '实验研究法', '数理统计法']):
            issues.append({"level": "warning", "msg": "使用了需样本的方法但未明确声明样本量",
                            "location": "研究方法部分"})
            score -= 10

    # 3. 时间线
    time_patterns = [
        (r'(?:历时|持续|研究周期|项目周期)[为：:]?\s*(\d+)\s*(个月?|周|年)', "总时长"),
        (r'(\d{4})\s*年?\s*(\d{1,2})?\s*月?\s*(?:至|—|-|~|～)\s*(\d{4})\s*年?\s*(\d{1,2})?\s*月?', "起止时间"),
        (r'(?:第[一二三四]阶段|阶段[一二三四]|Phase\s*\d)[^。\n]{0,50}(\d+)\s*(个月?|周)', "阶段时长"),
    ]
    timeline_info = []
    for pattern, label in time_patterns:
        for m in re.finditer(pattern, text):
            timeline_info.append((label, m.group(), m.start()))
    if timeline_info:
        details.append(f"\n**时间线信息**（共{len(timeline_info)}条）：")
        for label, val, _ in timeline_info[:8]:
            details.append(f"- [{label}] {val}")
        for label, val, pos in timeline_info:
            mm = re.search(r'(\d+)\s*(个月?)', val)
            if mm:
                months = int(mm.group(1))
                if months > 36 and '年' not in val:
                    issues.append({"level": "warning", "msg": f"声明周期{months}个月，确认资源是否支撑",
                                    "location": "时间线部分"})
                    score -= 5
                elif months < 2 and '课题' in text:
                    issues.append({"level": "warning", "msg": f"周期仅{months}个月，对课题研究可能过短",
                                    "location": "时间线部分"})
                    score -= 5
    else:
        if '课题' in text or '研究计划' in text:
            issues.append({"level": "info", "msg": "未找到明确时间规划/研究周期说明", "location": "全文"})

    # 4. 资源匹配
    resource_indicators = {
        '经费': bool(re.search(r'(经费|预算|资金|资助|基金|项目经费)[^。]{0,30}', text)),
        '人员': bool(re.search(r'(课题组|团队|成员|分工|负责人)[^。]{0,30}', text)),
        '设备/场地': bool(re.search(r'(场地|实验室|器材|设备|仪器|教室|场馆)[^。]{0,30}', text)),
        '理论支持': bool(re.search(r'(理论依据|理论基础|理论框架|文献基础)[^。]{0,30}', text)),
    }
    has_resources = sum(resource_indicators.values())
    details.append("\n**资源保障检查**：")
    for name, present in resource_indicators.items():
        details.append(f"- {name}: {'✅' if present else '⚠️ 未提及'}")
    if has_resources <= 1 and len(text) > 2000:
        issues.append({"level": "info", "msg": "资源保障条件描述不足，审稿人通常会关注可行性支撑",
                        "location": "保障条件/可行性分析部分"})

    # 5. 逻辑链完整性
    chain_keywords = {
        '问题提出': ['问题', '背景', '现状', '不足', '亟待'],
        '研究目的': ['目的', '目标', '旨在', '为了'],
        '研究方法': list(set(kw for kws in method_keywords.values() for kw in kws)),
        '研究结果': ['结果', '表明', '发现', '显示', '数据'],
        '结论': ['结论', '启示', '建议', '对策', '展望'],
    }
    missing_links = [name for name, kws in chain_keywords.items() if not any(re.search(kw, text) for kw in kws)]
    if missing_links:
        issues.append({"level": "warning", "msg": f"论文逻辑链可能不完整，缺少：{'、'.join(missing_links)}",
                        "location": "全文结构"})
        score -= 5 * len(missing_links)

    score = max(0, min(100, score))
    return {"error": None, "score": score, "issues": issues, "details": '\n'.join(details),
            "methods_found": methods_found, "resource_check": resource_indicators}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='可行性检测')
    parser.add_argument('--input', '-i', required=True)
    parser.add_argument('--output', '-o', required=True)
    args = parser.parse_args()
    text = get_text(args.input, args.output) or ''
    result = detect_feasibility_issues(text)
    write_result(args.output, __file__, result)
    print(f"✅ 可行性检测完成：{result['score']}分，发现{len(result['issues'])}项问题")


if __name__ == '__main__':
    main()
