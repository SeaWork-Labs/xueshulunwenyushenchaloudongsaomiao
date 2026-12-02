# -*- coding: utf-8 -*-
"""
模块6：📋 学术规范检测
检测：引用完整性、抄袭/洗稿迹象、基金披露、致谢/作者信息、伦理声明
依赖 common 模块。
"""
import sys, os, re, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ensure_utf8, get_text, write_result, CFG

ensure_utf8()


def detect_academic_norms_issues(text):
    issues = []
    score = 100
    details = []

    lines = text.split('\n')

    # 1. 引用完整性
    inline_citations = re.findall(r'\[\d+\]', text)
    ref_section_match = re.search(r'参考文献', text)
    details.append(f"**引用标记统计**：正文引用标记数 {len(inline_citations)}")
    if inline_citations:
        max_cite = max(int(re.search(r'\d+', c).group()) for c in inline_citations)
        details.append(f"- 最大引用序号：{max_cite}")
        cite_pos = [m.start() for m in re.finditer(r'\[\d+\]', text)]
        if len(cite_pos) >= 5:
            chunk = len(text) // 4
            dist = [0, 0, 0, 0]
            for p in cite_pos:
                dist[min(int(p / chunk), 3)] += 1
            if max(dist) > sum(dist) * 0.6:
                issues.append({"level": "warning", "msg": f"引用标记分布不均（{max(dist)}/{sum(dist)}集中在某部分），可能堆砌",
                                "location": "全文"})
                score -= 8
    if not inline_citations and ref_section_match:
        issues.append({"level": "critical", "msg": "有参考文献列表但正文无引用标记，文后引用须与正文对应",
                        "location": "全文"})
        score -= 20
    elif not inline_citations and not ref_section_match:
        issues.append({"level": "warning", "msg": "无任何引用和参考文献，学术论文通常需要文献支撑", "location": "全文"})
        score -= 15
    elif len(inline_citations) < 3 and len(text) > 3000:
        issues.append({"level": "info", "msg": f"仅{len(inline_citations)}处引用，长论文偏少", "location": "全文"})

    # 2. 抄袭/洗稿迹象（风格突变 + 大段无引用）
    paragraphs = [p.strip() for p in text.split('\n\n') if len(p.strip()) > 50]
    if len(paragraphs) >= 8:
        sents = []
        for para in paragraphs:
            sents.extend([len(s.strip()) for s in re.split(r'[。！？；]', para) if len(s.strip()) > 5])
        if len(sents) >= 10:
            gmean = statistics.mean(sents)
            para_means = []
            for para in paragraphs[:min(len(paragraphs), 20)]:
                ss = [len(s.strip()) for s in re.split(r'[。！？；]', para) if len(s.strip()) > 5]
                if ss:
                    para_means.append(statistics.mean(ss))
            if para_means:
                outliers = sum(1 for m in para_means if abs(m - gmean) > gmean * 1.5)
                ratio = outliers / len(para_means)
                if ratio > 0.3:
                    issues.append({"level": "info", "msg": f"{int(ratio*100)}%段落句长明显偏离均值，可能存在拼接/复制痕迹",
                                    "location": "全文"})

    long_unref = []
    cur = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped and re.search(r'\[\d+\]', stripped):
            if i - cur > 15:
                long_unref.append((cur + 1, i))
            cur = i
    for start, end in long_unref:
        if end - start > 25:
            issues.append({"level": "warning", "msg": f"第{start}-{end}行（约{end-start}行）无引用标记，可能来自未标注来源",
                            "location": f"第{start}-{end}行"})
            score -= 10

    # 3. 基金/资助
    funding = any(re.search(p, text) for p in [
        r'(?:基金|项目|课题)[^。]{0,30}(?:资助|支持|批准号|编号)',
        r'(?:National Natural Science|NSFC|humanities.*social.*science)',
        r'(?:项目编号|批准号|基金号)\s*[:：]\s*\w+'])
    details.append(f"\n**基金/资助信息**：{'✅ 已找到' if funding else '⚠️ 未发现'}")
    if not funding:
        issues.append({"level": "info", "msg": "未发现基金项目信息，如有基金支持应注明（部分期刊要求）", "location": "首页/页脚/致谢"})

    # 4. 致谢/作者/伦理
    has_ack = bool(re.search(r'(?:致谢|感谢|鸣谢|Acknowledg)', text, re.IGNORECASE))
    has_author = bool(re.search(r'(?:作者简介|作者单位|通讯作者|Email|e-mail)', text, re.IGNORECASE))
    has_conflict = bool(re.search(r'(?:利益冲突|Conflict of Interest|无利益相关|作者声明.*无)', text, re.IGNORECASE))
    details.append(f"**致谢**：{'✅' if has_ack else '⚠️ 未发现'} | **作者信息**：{'✅' if has_author else '⚠️ 未发现'} | **利益冲突声明**：{'✅' if has_conflict else '⚠️ 未发现'}")

    human_kw = ['调查', '问卷', '访谈', '实验', '被试', '参与者', '学生', '教师']
    if any(kw in text for kw in human_kw) and not has_conflict and not has_ack:
        issues.append({"level": "info", "msg": "研究涉及人类受试者但未发现伦理审查声明（部分期刊/学位论文要求）",
                        "location": "方法部分或文末"})

    score = max(0, min(100, score))
    return {"error": None, "score": score, "issues": issues, "details": '\n'.join(details)}


def main():
    import argparse
    parser = argparse.ArgumentParser(description='学术规范检测')
    parser.add_argument('--input', '-i', required=True)
    parser.add_argument('--output', '-o', required=True)
    args = parser.parse_args()
    text = get_text(args.input, args.output) or ''
    result = detect_academic_norms_issues(text)
    write_result(args.output, __file__, result)
    print(f"✅ 学术规范检测完成：{result['score']}分，发现{len(result['issues'])}项问题")


if __name__ == '__main__':
    main()
