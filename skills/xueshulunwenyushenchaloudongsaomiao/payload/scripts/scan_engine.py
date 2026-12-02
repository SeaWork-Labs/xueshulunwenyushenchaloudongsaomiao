# -*- coding: utf-8 -*-
"""
学术稿件审查台 —— 机械扫描主控引擎
核心理念：对论文做本地七维深度扫描，产出量化报告。
用法：python scan_engine.py --input <路径> --output <输出目录>
异常处理原则：绝不静默跳过，所有异常记录到全景报告。
"""
import sys, os, json, re, time, subprocess, traceback
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ensure_utf8, CFG, read_paper_content, SKILL_DIR, normalize_path

ensure_utf8()

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = ''

EXCEPTION_REPORT = {"skipped_files": [], "failed_modules": [], "missing_dependencies": [], "warnings": [], "operation_log": []}


def log_op(action, detail, status="ok"):
    EXCEPTION_REPORT["operation_log"].append({"time": datetime.now().isoformat(), "action": action, "detail": detail, "status": status})


def find_paper_files(input_path):
    files = []
    if os.path.isfile(input_path):
        if os.path.splitext(input_path)[1].lower() in ('.docx', '.pdf', '.txt', '.md'):
            files.append(input_path)
    elif os.path.isdir(input_path):
        for root, dirs, names in os.walk(input_path):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d != 'output']
            for fn in names:
                if os.path.splitext(fn)[1].lower() in ('.docx', '.pdf', '.txt', '.md'):
                    files.append(os.path.join(root, fn))
    return sorted(files)


def run_module(module_name, input_path, output_dir):
    module_path = os.path.join(SCRIPT_DIR, module_name)
    result_file = os.path.join(output_dir, module_name.replace('.py', '_result.json'))
    mod_display = module_name.replace('.py', '')
    if not os.path.exists(module_path):
        msg = f"模块文件不存在: {module_path}"
        print(f"[错误] {msg}")
        EXCEPTION_REPORT["failed_modules"].append({"module": mod_display, "reason": msg})
        return {"error": msg, "score": 0, "issues": [{"level": "critical", "msg": f"⚠️ 模块缺失: {mod_display}"}]}
    try:
        log_op("模块执行", f"{mod_display} 开始")
        ret = subprocess.run([sys.executable, module_path, '--input', input_path, '--output', output_dir],
                             capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        if ret.returncode != 0:
            err = ret.stderr.strip()[:300] if ret.stderr else "未知错误"
            print(f"[警告] {mod_display} 异常: {err}")
            EXCEPTION_REPORT["failed_modules"].append({"module": mod_display, "reason": err})
            return {"error": err, "score": 0, "issues": [{"level": "critical", "msg": f"⚠️ {mod_display}执行异常: {err[:100]}"}]}
        if os.path.exists(result_file):
            with open(result_file, 'r', encoding='utf-8') as f:
                result = json.load(f)
            log_op("模块执行", f"{mod_display} 完成 (得分:{result.get('score','?')})")
            return result
        snippet = ret.stdout.strip()[:200] if ret.stdout else "(无输出)"
        EXCEPTION_REPORT["warnings"].append({"module": mod_display, "reason": "未生成结果文件"})
        return {"error": None, "score": 50, "issues": [{"level": "warning", "msg": f"⚠️ {mod_display}完成但未输出结构化结果"}], "details": snippet}
    except subprocess.TimeoutExpired:
        msg = f"模块执行超时(>60秒): {mod_display}"
        print(f"[错误] {msg}")
        EXCEPTION_REPORT["failed_modules"].append({"module": mod_display, "reason": "执行超时60秒"})
        return {"error": "执行超时", "score": 0, "issues": [{"level": "critical", "msg": f"⚠️ {mod_display}执行超时"}]}
    except Exception as e:
        tb = traceback.format_exc()[-500:]
        msg = f"{type(e).__name__}: {e}"
        print(f"[错误] {mod_display} 异常: {msg}")
        EXCEPTION_REPORT["failed_modules"].append({"module": mod_display, "reason": msg, "traceback": tb})
        return {"error": msg, "score": 0, "issues": [{"level": "critical", "msg": f"⚠️ {mod_display}异常: {msg}"}]}


def generate_report(all_results, paper_title, output_dir):
    report = []
    weights = CFG.get('weights', {})
    thresholds = CFG.get('thresholds', {"excellent": 90, "good": 75, "pass": 60, "needs_work": 40})
    dimensions = [
        ("format_check", "📐 排版规范检测", weights.get("format_check", 0.10)),
        ("authenticity_check", "🔎 内容真实性检测", weights.get("authenticity_check", 0.25)),
        ("feasibility_check", "⚙️ 可行性检测", weights.get("feasibility_check", 0.15)),
        ("fact_check", "🧠 内容真伪检测", weights.get("fact_check", 0.15)),
        ("ai_detect", "🤖 AI痕迹检测", weights.get("ai_detect", 0.15)),
        ("academic_norms", "📋 学术规范检测", weights.get("academic_norms", 0.10)),
        ("journal_fit", "🎯 期刊适配检测", weights.get("journal_fit", 0.10)),
    ]
    total, wsum = 0.0, 0.0
    for key, name, w in dimensions:
        s = all_results.get(key, {}).get('score', 0)
        total += s * w
        wsum += w
    final = round(total / wsum, 1) if wsum else 0

    if final >= thresholds.get("excellent", 90):
        grade = "🏆 优秀"
    elif final >= thresholds.get("good", 75):
        grade = "✅ 良好"
    elif final >= thresholds.get("pass", 60):
        grade = "🟡 合格"
    elif final >= thresholds.get("needs_work", 40):
        grade = "⚠️ 需改进"
    else:
        grade = "❌ 不合格"

    report.append("# 📋 论文机械扫描报告\n")
    report.append(f"> 论文：《{paper_title}》 | 扫描时间：{datetime.now().strftime('%Y-%m-%d %H:%M')} | 总评分：**{final}/100**\n")
    report.append(f"## 🏆 总评等级：{grade}\n---\n")

    critical, warning = [], []
    for key, name, w in dimensions:
        r = all_results.get(key, {})
        s = r.get('score', 0)
        issues = r.get('issues', [])
        icon = "🟢" if s >= 85 else ("🟡" if s >= 60 else "🔴")
        report.append(f"## {name} — **{s}/100** 分 {icon}\n")
        if len(issues) == 0:
            report.append("### ✅ 未发现明显问题\n")
        else:
            report.append(f"### 发现问题（{len(issues)}项）\n")
            for i, iss in enumerate(issues, 1):
                lvl = iss.get('level', 'info')
                msg = iss.get('msg', '')
                loc = iss.get('location', '')
                ic = {"critical": "🔴", "warning": "🟡", "info": "🟢", "pass": "🟢"}.get(lvl, "⚪")
                lb = {"critical": "[严重]", "warning": "[注意]", "info": "[提示]", "pass": "[合格]"}.get(lvl, "")
                loc_str = f" → {loc}" if loc else ""
                report.append(f"- {ic} {lb} {msg}{loc_str}")
                if lvl == "critical":
                    critical.append(f"{ic} [{name}] {msg}{loc_str}")
                elif lvl == "warning":
                    warning.append(f"{ic} [{name}] {msg}{loc_str}")
        if r.get('details'):
            report.append(f"\n### 详细分析\n{r['details']}\n")
        report.append("---\n")

    report.append("## 📊 综合诊断结论\n")
    ai_s = all_results.get("ai_detect", {}).get("score", 100)
    auth_s = all_results.get("authenticity_check", {}).get("score", 100)
    cons = []
    if ai_s < 60:
        cons.append("⚠️ **AI生成痕迹明显**——建议大幅改写增加个人细节。")
    if auth_s < 70:
        cons.append("🔴 **内容真实性存疑**——数据或引用问题最致命，须逐项核实。")
    if final < 60:
        cons.append("❌ **整体未达发表标准**——按下方清单修改后复检。")
    elif final < 75:
        cons.append("🟡 **基本达标但有改进空间**——优先修复严重项。")
    else:
        cons.append("✅ **整体良好**——处理注意级问题可提升发表概率。")
    report.extend(f"{c}\n" for c in cons)

    report.append("\n## ⚡ 优先修复清单（按严重程度）\n")
    for i, item in enumerate(critical + warning, 1):
        report.append(f"{i}. {item}")
    if not (critical or warning):
        report.append("🎉 未发现需紧急修复的问题！")

    report.append("\n---\n## 🔍 运行状态与异常报告\n")
    has_exc = any([EXCEPTION_REPORT["skipped_files"], EXCEPTION_REPORT["failed_modules"],
                  EXCEPTION_REPORT["missing_dependencies"], EXCEPTION_REPORT["warnings"]])
    if has_exc:
        for dep in EXCEPTION_REPORT["missing_dependencies"]:
            report.append(f"- ❌ **{dep['package']}** — {dep['reason']}\n")
        for m in EXCEPTION_REPORT["failed_modules"]:
            report.append(f"- ❌ **{m['module']}** — {m.get('reason','')}\n")
        for sf in EXCEPTION_REPORT["skipped_files"]:
            report.append(f"- ⏭️ `{sf['path']}` — {sf['reason']}\n")
        for w in EXCEPTION_REPORT["warnings"][:5]:
            report.append(f"- 💡 [{w.get('module','系统')}] {w.get('reason','')}\n")
    else:
        report.append("✅ 所有模块正常运行，无异常。\n")

    report.append("### 📋 操作日志\n")
    for e in EXCEPTION_REPORT["operation_log"]:
        si = {"ok": "✅", "warning": "⚠️", "error": "❌"}.get(e["status"], "📌")
        report.append(f"- {si} `{e['time']}` {e['action']} — {e['detail']}\n")
    report.append(f"\n---\n*报告由 学术稿件审查台 机械扫描引擎自动生成 | 扫描时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*\n")

    text = '\n'.join(report)
    with open(os.path.join(output_dir, 'report_summary.md'), 'w', encoding='utf-8') as f:
        f.write(text)
    scores = {
        "paper_title": paper_title,
        "scan_time": datetime.now().isoformat(),
        "final_score": final,
        "grade": grade,
        "dimensions": {d[0]: {"name": d[1], "score": all_results.get(d[0], {}).get('score', 0),
                              "weight": d[2], "issue_count": len(all_results.get(d[0], {}).get('issues', []))}
                      for d in dimensions},
        "critical_count": len(critical),
        "warning_count": len(warning),
    }
    with open(os.path.join(output_dir, 'scores.json'), 'w', encoding='utf-8') as f:
        json.dump(scores, f, ensure_ascii=False, indent=2)
    with open(os.path.join(output_dir, 'report_detail.json'), 'w', encoding='utf-8') as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)

    print(f"\n{'='*60}")
    print(f"  📋 学术稿件审查台 · 机械扫描完成")
    print(f"  📄 论文：《{paper_title}》")
    print(f"  🏆 总评分：{final}/100 （{grade}）")
    print(f"  🔴 严重：{len(critical)} 项  🟡 注意：{len(warning)} 项")
    print(f"  📁 报告：{os.path.join(output_dir, 'report_summary.md')}")
    print(f"{'='*60}")
    return final, grade


def main():
    import argparse
    parser = argparse.ArgumentParser(description='学术稿件审查台 · 机械扫描引擎')
    parser.add_argument('--input', '-i', required=True)
    parser.add_argument('--output', '-o', default=None)
    args = parser.parse_args()

    # 路径归一化：Git-Bash 的 /c/... 形式也能被原生 Windows Python 识别
    args.input = normalize_path(args.input)
    if args.output:
        args.output = normalize_path(args.output)

    global OUTPUT_DIR
    OUTPUT_DIR = args.output or os.path.join(SKILL_DIR, 'output')
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print("=" * 60)
    print("  🔬 学术稿件审查台 · 机械扫描引擎")
    print("=" * 60)
    print(f"\n📂 扫描路径：{args.input}")

    files = find_paper_files(args.input)
    if not files:
        print("\n❌ 未找到论文文件（支持 .docx/.pdf/.txt/.md）")
        return

    for fp in files:
        print(f"\n{'━'*60}\n🔍 正在扫描：{os.path.basename(fp)}\n{'━'*60}")
        content = read_paper_content(fp)
        if content is None or len(content.strip()) < 50:
            print(f"⚠️ 内容过短或读取失败，跳过：{os.path.basename(fp)}")
            continue
        title = os.path.basename(fp)
        for line in content.split('\n')[:10]:
            line = line.strip()
            if 5 < len(line) < 80:
                title = line
                break
        cache = os.path.join(OUTPUT_DIR, '_content_cache.txt')
        with open(cache, 'w', encoding='utf-8') as f:
            f.write(content)

        modules = ["format_check.py", "authenticity_check.py", "feasibility_check.py",
                   "fact_check.py", "ai_detect.py", "academic_norms.py", "journal_fit.py"]
        all_results = {}
        for mod in modules:
            mn = mod.replace('.py', '')
            print(f"\n  ▶ 运行模块：{mn}...", end='')
            res = run_module(mod, fp, OUTPUT_DIR)
            all_results[mn] = res
            print(f" 完成 ({res.get('score','?')}分, {len(res.get('issues',[]))}项)")
        generate_report(all_results, title, OUTPUT_DIR)

        if os.path.exists(cache):
            try:
                os.remove(cache)
            except OSError as e:
                # 沙箱/回收站不可用等情况下删除失败不应中断整体流程
                print(f"[提示] 临时缓存未能删除（不影响结果）：{cache} ({e})")
    print(f"\n✅ 扫描完成！报告已保存至：{OUTPUT_DIR}")


if __name__ == '__main__':
    main()
