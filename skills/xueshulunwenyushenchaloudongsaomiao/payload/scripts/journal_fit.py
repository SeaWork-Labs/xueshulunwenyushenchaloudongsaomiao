# -*- coding: utf-8 -*-
"""
模块7：🎯 期刊适配检测
检测：领域识别、字数合规、论文类型、级别适配、结构完整性、中英摘要
领域库为通用示例，可按学科在 JOURNAL_CATEGORIES 扩展。依赖 common 模块。
"""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ensure_utf8, get_text, write_result, CFG

ensure_utf8()

# 通用领域示例（关键词驱动，可扩展）
JOURNAL_CATEGORIES = {
    "教育类": {"关键词": ['教育', '教学', '课程', '学生', '教师', '学校', '课堂', '学习', '德育', '管理'],
               "建议字数": (3000, 8000)},
    "科技类": {"关键词": ['技术', '算法', '模型', '实验', '系统', '工程', '数据', '网络', '仿真', '性能'],
               "建议字数": (4000, 8000)},
    "医学类": {"关键词": ['临床', '患者', '疾病', '治疗', '诊断', '药物', '护理', '病例', '疗效', '医学'],
               "建议字数": (4000, 8000)},
    "社科类": {"关键词": ['社会', '文化', '经济', '政策', '治理', '法律', '历史', '心理', '传播', '组织'],
               "建议字数": (5000, 10000)},
    "体育类": {"关键词": ['体育', '运动', '训练', '教学', '比赛', '竞技', '健身', '健康', '排球', '田径'],
               "建议字数": (3000, 8000)},
}


def detect_journal_fit_issues(text):
    issues = []
    score = 80
    details = []

    total_chars = len(re.sub(r'\s', '', text))

    # 1. 领域识别
    field_scores = {}
    for cat, info in JOURNAL_CATEGORIES.items():
        hits = sum(text.count(kw) for kw in info["关键词"])
        if hits > 0:
            field_scores[cat] = hits
    detected = sorted(field_scores.items(), key=lambda x: -x[1])
    details.append("**领域识别**：")
    if detected:
        for f, h in detected[:3]:
            details.append(f"- {f}：{h}次匹配")
        primary = detected[0][0]
        details.append(f"\n> 📌 主要领域：**{primary}**" + (f" | 次要：{detected[1][0]}" if len(detected) > 1 else ""))
    else:
        details.append("- ⚠️ 未匹配到已知领域，可能跨学科或冷门方向")
        primary = "未知"

    # 2. 字数适配
    details.append(f"\n**字数统计**：纯文字约 **{total_chars}** 字")
    if primary in JOURNAL_CATEGORIES:
        min_w, max_w = JOURNAL_CATEGORIES[primary]["建议字数"]
        details.append(f"- {primary}类建议字数：{min_w}-{max_w}")
        if total_chars < min_w:
            issues.append({"level": "warning", "msg": f"字数（{total_chars}）低于{primary}类建议下限（{min_w}）",
                            "location": "全文"})
            score -= 10
        elif total_chars > max_w:
            issues.append({"level": "info", "msg": f"字数（{total_chars}）超过{primary}类建议上限（{max_w}）",
                            "location": "全文"})
        else:
            details.append("- ✅ 字数在合理范围内")
    else:
        if total_chars < 2000:
            issues.append({"level": "warning", "msg": f"字数仅{total_chars}，多数正规期刊要求≥3000", "location": "全文"})
            score -= 10
        elif total_chars > 15000:
            issues.append({"level": "info", "msg": f"字数达{total_chars}，可能需拆分或确认期刊类型", "location": "全文"})

    # 3. 论文类型
    type_indicators = {
        "综述/述评": ['综述', '述评', '进展', '现状', '回顾', '展望'],
        "实证研究": ['实验', '调查', '数据', '样本', '统计', '分析', '测量', '问卷'],
        "理论研究": ['理论', '框架', '模型', '机制', '原理', '建构'],
        "经验总结": ['实践', '经验', '做法', '体会', '探索', '尝试', '案例'],
        "方法学研究": ['方法', '工具', '量表', '信度', '效度', '开发'],
    }
    pt_scores = {t: sum(text.count(k) for k in kws) for t, kws in type_indicators.items() if sum(text.count(k) for k in kws) > 0}
    pt_scores = dict(sorted(pt_scores.items(), key=lambda x: -x[1]))
    details.append("\n**论文类型识别**：")
    if pt_scores:
        for t, s in list(pt_scores.items())[:3]:
            details.append(f"- {t}（匹配度：{s}）")
    else:
        details.append("- ⚠️ 论文类型不明确")

    # 4. 级别适配
    ref_count = len(re.findall(r'\[\d+\]', text))
    has_stats = bool(re.search(r'(?:SPSS|t检验|方差|回归|相关|显著性|P<|p<)', text))
    has_innov = bool(re.search(r'(?:创新|首创|首次|新(?:的?)(?:模式|方法|视角|框架|路径))', text))
    level = {"核心候选": 0, "国家级适合": 0, "省级适合": 0}
    if ref_count >= 15 and has_stats:
        level["核心候选"] += 2
    elif ref_count >= 8:
        level["国家级适合"] += 2
    if has_innov:
        level["核心候选"] += 1
    if total_chars >= 5000:
        level["国家级适合"] += 1
    elif total_chars >= 3000:
        level["省级适合"] += 1
    best = max(level.items(), key=lambda x: x[1])
    details.append("\n**级别适配建议**：")
    details.append(f"- 📌 {('建议投递级别：'+best[0]) if best[1] >= 2 else '当前特征不明显，按目标期刊要求调整'}")

    # 5. 结构完整性
    struct = {
        "标题": bool(text.split('\n')[0].strip() and 5 <= len(text.split('\n')[0].strip()) <= 50),
        "摘要": bool(re.search(r'摘要', text)),
        "关键词": bool(re.search(r'关键词', text)),
        "引言/前言": bool(re.search(r'(?:引言|前言|问题的提出|研究背景)', text)),
        "正文主体": len([l for l in text.split('\n') if len(l.strip()) > 30]) > 10,
        "结论": bool(re.search(r'(?:结论|小结|结语|讨论)', text)),
        "参考文献": bool(re.search(r'参考文献', text)),
    }
    missing = [k for k, v in struct.items() if not v]
    details.append("\n**期刊论文结构检查**：")
    for k, v in struct.items():
        details.append(f"- {k}: {'✅' if v else '❌ 缺失'}")
    if missing:
        issues.append({"level": "warning", "msg": f"结构不完整，缺少：{'、'.join(missing)}", "location": "全文结构"})
        score -= 5 * len(missing)

    # 6. 中英摘要
    has_cn = bool(re.search(r'摘要', text))
    has_en = bool(re.search(r'(?:Abstract|ABSTRACT)', text, re.IGNORECASE))
    details.append(f"\n**中英文摘要**：中文{'✅' if has_cn else '❌'} | 英文{'✅' if has_en else '❌'}")
    if has_cn and not has_en:
        issues.append({"level": "info", "msg": "有中文摘要无英文摘要，部分期刊要求双语", "location": "摘要部分"})

    score = max(0, min(100, score))
    return {"error": None, "score": score, "issues": issues, "details": '\n'.join(details),
            "detected_field": primary, "paper_type": list(pt_scores.keys())[0] if pt_scores else "未明确",
            "word_count": total_chars}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='期刊适配检测')
    parser.add_argument('--input', '-i', required=True)
    parser.add_argument('--output', '-o', required=True)
    args = parser.parse_args()
    text = get_text(args.input, args.output) or ''
    result = detect_journal_fit_issues(text)
    write_result(args.output, __file__, result)
    print(f"✅ 期刊适配检测完成：{result['score']}分，发现{len(result['issues'])}项问题")


if __name__ == '__main__':
    main()
