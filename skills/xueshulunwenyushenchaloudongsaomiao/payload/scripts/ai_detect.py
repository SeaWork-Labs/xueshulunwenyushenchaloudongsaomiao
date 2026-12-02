# -*- coding: utf-8 -*-
"""
模块5：🤖 AI 生成痕迹检测（核心模块）
检测：段落均匀度、空洞语言、公式化过渡、术语不一致、表面华丽内容空泛
阈值从 config.json 的 ai_detection 读取，避免硬编码。依赖 common 模块。
"""
import sys, os, re, statistics
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ensure_utf8, get_text, write_result, CFG

ensure_utf8()

AI_CFG = CFG.get('ai_detection', {})
CV_CRIT = AI_CFG.get('cv_critical', 0.20)
CV_WARN = AI_CFG.get('cv_warning', 0.35)
FILLER_TH = AI_CFG.get('filler_words_threshold', 8)
DETAIL_MIN = AI_CFG.get('concrete_detail_min_ratio', 0.5)
ADJ_MAX = AI_CFG.get('adj_density_max', 1.5)
TRANS_MAX = AI_CFG.get('transition_count_max', 5)
PCT_MAX = AI_CFG.get('precise_pct_max', 3)

# AI 高频"废话词"
AI_FILLER_WORDS = [
    "值得注意的是", "毋庸置疑", "综上所述", "不言而喻", "众所周知", "毫无疑问",
    "显而易见", "不可否认", "在一定程度上", "从某种意义上说", "可以说",
    "具有十分重要的意义", "发挥着重要作用", "提供了有力支撑", "值得关注的是",
    "需要指出的是", "应当看到", "首先...其次...最后...", "第一...第二...第三...",
    "综上所述", "总而言之", "由此可见",
]
AI_ENDINGS = [
    "具有重要意义", "值得进一步研究", "为后续研究提供参考", "具有一定的理论和实践价值",
    "有助于推动...的发展", "为...提供了新的视角和思路", "丰富了...的理论体系",
    "对于...具有重要的启示意义", "展现了广阔的应用前景",
]
AI_TRANSITIONS = [
    r'基于(?:上述|以上|前面)(?:分析|讨论|研究|论述)',
    r'(?:通过|经过)(?:上述|以上|前文)(?:分析|探讨|研究)',
    r'(?:具体)?(?:而言|来说|而论)',
    r'(?:在此基础上)?(?:进一步|进而|随后)',
    r'(?:此外|另外|同时)(?:，?值得?(?:一提|注意|强调)的是?)',
    r'(?:总之|综上|概括)(?:而言|来说)',
]
# 通用近义词组（学科无关，可按需在 scripts 内扩展）
SYNONYM_GROUPS = [
    ["样本", "被试", "受试者", "研究对象", "参与者"],
    ["教师", "研究者", "指导者", "授课者"],
    ["教学", "授课", "课堂教学", "课程教学"],
    ["干预", "处理", "实验操作", "措施"],
    ["学校", "院校", "机构", "单位"],
]


def detect_ai_issues(text):
    issues = []
    score = 100
    details = []

    paragraphs = [p.strip() for p in text.split('\n\n') if len(p.strip()) > 20]
    total_chars = len(re.sub(r'\s', '', text))

    STRUCT_W, LANG_W, CONTENT_W, TERM_W = 25, 25, 30, 20
    struct_score = lang_score = content_score = term_score = 100

    # 一、结构层面
    details.append("## 一、结构层面分析")
    if len(paragraphs) >= 6:
        para_lengths = [len(re.sub(r'\s', '', p)) for p in paragraphs]
        mean_len = statistics.mean(para_lengths)
        std_len = statistics.stdev(para_lengths)
        cv = std_len / mean_len if mean_len > 0 else 0
        details.append(f"- 段落数：{len(paragraphs)}；平均长度：{mean_len:.0f}；标准差：{std_len:.1f}；变异系数(CV)：{cv:.3f}")
        if cv < CV_CRIT:
            issues.append({"level": "critical", "msg": f"段落长度极度均匀（CV={cv:.2f}），人工写作CV通常0.4-0.8",
                            "location": "全文"})
            struct_score -= 40
        elif cv < CV_WARN:
            issues.append({"level": "warning", "msg": f"段落长度较均匀（CV={cv:.2f}），略显机械", "location": "全文"})
            struct_score -= 15
        else:
            details.append(f"- ✅ 段落长度变化自然（CV={cv:.2f}）")
    else:
        details.append(f"- 段落数不足（{len(paragraphs)}段），跳过均匀性检测")

    section_patterns = [
        (r'^[一二三四五六七八九十]+、', "中文数字标题"),
        (r'^\d+\.', "阿拉伯数字标题"),
        (r'^（[一二三四五六七八九十]+）', "括号中文标题"),
        (r'^\d+\s+', "空格数字标题"),
    ]
    section_types = []
    for line in text.split('\n'):
        stripped = line.strip()
        for pattern, name in section_patterns:
            if re.match(pattern, stripped):
                section_types.append(name)
                break
    if len(section_types) >= 3:
        cnt = Counter(section_types)
        dom = cnt.most_common(1)[0]
        ratio = dom[1] / len(section_types)
        if ratio > 0.95 and len(section_types) >= 5:
            issues.append({"level": "info", "msg": f"所有{len(section_types)}个小节标题格式完全相同，略显模板化",
                            "location": "全文结构"})
            struct_score -= 5

    fnl = re.findall(r'(?:首先|第一)[^。]{0,30}(?:其次|第二)[^。]{0,30}(?:最后|第三)', text)
    if fnl:
        issues.append({"level": "warning", "msg": f"发现「首先→其次→最后」式枚举（{len(fnl)}处），AI 常见列举模式",
                        "location": "全文"})
        struct_score -= 10

    # 二、语言层面
    details.append("\n## 二、语言层面分析")
    filler_count = 0
    examples = []
    for filler in AI_FILLER_WORDS:
        c = text.count(filler)
        if c > 0:
            filler_count += c
            if len(examples) < 5 and filler in text:
                pos = text.index(filler)
                examples.append(f"「{text[max(0,pos-15):pos+len(filler)+15].replace(chr(10),' ')}」")
    filler_rate = filler_count * sum(len(f) for f in AI_FILLER_WORDS) / max(total_chars, 1) * 100
    details.append(f"- AI填充词命中：{filler_count}次；文本占比：{filler_rate:.2f}%")
    if filler_count >= FILLER_TH:
        issues.append({"level": "critical", "msg": f"AI填充词出现{filler_count}次（过多）：{'; '.join(examples[:4])}",
                        "location": "全文"})
        lang_score -= 30
    elif filler_count >= 4:
        issues.append({"level": "warning", "msg": f"AI填充词出现{filler_count}次，建议替换为更具体表述", "location": "全文"})
        lang_score -= 15
    elif filler_count > 0:
        details.append(f"- ⚠️ 少量填充词（{filler_count}次）")

    adj_pattern = re.compile(r'(?:的|地)\s*(?:重要|关键|核心|显著|明显|有效|积极|深刻|广泛|全面|深入|系统|充分|必要)')
    adj_density = len(list(adj_pattern.finditer(text))) / max(total_chars // 100, 1)
    details.append(f"- 形容词密度：每100字符约{adj_density:.2f}个高阶形容词")
    if adj_density > ADJ_MAX:
        issues.append({"level": "warning", "msg": f"形容词堆砌（密度={adj_density:.2f}），典型的华丽但空泛特征",
                        "location": "全文"})
        lang_score -= 10

    transition_count = sum(len(list(re.finditer(p, text))) for p in AI_TRANSITIONS)
    if transition_count >= TRANS_MAX:
        issues.append({"level": "warning", "msg": f"发现{transition_count}处公式化过渡句", "location": "全文"})
        lang_score -= 10
    elif transition_count > 0:
        details.append(f"- 过渡句：{transition_count}处（正常范围）")

    # 三、内容层面
    details.append("\n## 三、内容层面分析")
    concrete = {
        '具体人名': len(re.findall(r'[\u4e00-\u9fff]{2,4}(?:教授|老师|研究员|学者|先生|女士)', text)),
        '具体地名': len(re.findall(r'[\u4e00-\u9fff]*(?:省|市|县|旗|区|镇|乡|村|学校|中学|小学|大学|学院)', text)),
        '具体日期': len(re.findall(r'(?:19|20)\d{2}[年\-/]\d{1,2}[月\-/]\d{1,2}', text)),
        '具体机构': len(re.findall(r'[\u4e00-\u9fff]*(?:大学|学院|中学|小学|研究院|研究所|中心|教研室)', text)),
        '具体数字+单位': len(re.findall(r'\d+\s*(?:人|名|例|份|所|校|组|班|课时|分钟|平方米|千米|公斤|万元)', text)),
    }
    total_concrete = sum(concrete.values())
    detail_ratio = total_concrete / max(total_chars // 200, 1)
    details.append("**具体细节含量**：")
    for name, c in concrete.items():
        details.append(f"- {name}: {c}处")
    details.append(f"- 合计：{total_concrete}处；密度：{detail_ratio:.1f}/200字")
    if detail_ratio < DETAIL_MIN and total_chars > 1500:
        issues.append({"level": "critical", "msg": f"缺乏具体细节（{total_concrete}处），典型「正确但空洞」特征",
                        "location": "全文"})
        content_score -= 35
    elif detail_ratio < 1.0:
        issues.append({"level": "warning", "msg": f"具体细节偏少（{total_concrete}处），建议补充真实信息", "location": "全文"})
        content_score -= 15

    ending_hits = [(e, text.count(e)) for e in AI_ENDINGS if e in text]
    if ending_hits:
        total_end = sum(c for _, c in ending_hits)
        details.append(f"- 公式化结尾：{total_end}处")
        if total_end >= 3:
            issues.append({"level": "warning", "msg": f"结论使用{total_end}个公式化套话，建议改为具体结论", "location": "结论部分"})
            content_score -= 15

    precise = re.findall(r'\d+\.\d{2,}%', text)
    if precise:
        details.append(f"- 高精度百分比：{precise}")
        if len(precise) > PCT_MAX:
            issues.append({"level": "warning", "msg": f"多个高精度百分比（如{precise[:3]}），AI常编造精确数据",
                            "location": "数据分析部分"})
            content_score -= 10

    # 四、术语一致性
    details.append("\n## 四、术语一致性分析")
    inconsistent = []
    term_groups = {}
    for group in SYNONYM_GROUPS:
        found = [(t, text.count(t)) for t in group if text.count(t) > 0]
        if len(found) >= 2:
            term_groups[group[0]] = found
            inconsistent.append(group[0])
    if inconsistent:
        for key, terms in term_groups.items():
            details.append(f"- [{key}] 混用：{'、'.join(f'{t}({c}次)' for t, c in terms)}")
        issues.append({"level": "warning", "msg": f"术语不一致（{len(inconsistent)}组概念混用），同一概念应统一",
                        "location": "全文"})
        term_score -= 10 * min(len(inconsistent), 3)

    weighted = (struct_score*STRUCT_W + lang_score*LANG_W + content_score*CONTENT_W + term_score*TERM_W) / 100
    final_score = round(max(0, min(100, weighted)), 1)

    details.append("\n## AI检测结果汇总")
    details.append("| 维度 | 得分 | 权重 | 加权 |")
    details.append("|------|------|------|------|")
    details.append(f"| 结构 | {struct_score} | {STRUCT_W}% | {struct_score*STRUCT_W/100:.1f} |")
    details.append(f"| 语言 | {lang_score} | {LANG_W}% | {lang_score*LANG_W/100:.1f} |")
    details.append(f"| 内容 | {content_score} | {CONTENT_W}% | {content_score*CONTENT_W/100:.1f} |")
    details.append(f"| 术语 | {term_score} | {TERM_W}% | {term_score*TERM_W/100:.1f} |")
    details.append(f"| **综合** | **{final_score}** | 100% | **{final_score}** |")

    if final_score >= 80:
        verdict = "✅ 低AI痕迹——文本具有较强人类写作特征"
    elif final_score >= 60:
        verdict = "🟡 中等AI痕迹——部分表达较模式化，建议改写"
    elif final_score >= 40:
        verdict = "🔴 明显AI痕迹——建议大幅改写"
    else:
        verdict = "❌ 高度疑似AI生成——需彻底重写"
    details.append(f"\n> **判定：{verdict}**")

    return {"error": None, "score": final_score, "issues": issues, "details": '\n'.join(details),
            "sub_scores": {"structure": struct_score, "language": lang_score,
                           "content": content_score, "terminology": term_score},
            "verdict": verdict}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='AI痕迹检测')
    parser.add_argument('--input', '-i', required=True)
    parser.add_argument('--output', '-o', required=True)
    args = parser.parse_args()
    text = get_text(args.input, args.output) or ''
    result = detect_ai_issues(text)
    write_result(args.output, __file__, result)
    print(f"✅ AI痕迹检测完成：{result['score']}分 | {result['verdict']}")


if __name__ == '__main__':
    main()
