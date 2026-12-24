"""ContactLint CLI. Default is read-only: it reports, it does not merge."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from . import __version__
from .engine import audit, cleaned_rows, load_contacts, merge_plan_rows

LEVEL_ZH = {"error": "错误", "warning": "警告", "info": "提示"}


def render_text(rep) -> str:
    c = rep.counts()
    lines = [f"ContactLint 通讯录体检：{rep.source}",
             f"联系人 {len(rep.contacts)} 条 · 健康分 {rep.score}/100 · "
             f"错误 {c['error']} · 警告 {c['warning']} · 提示 {c['info']}", ""]
    if not rep.issues:
        lines.append("没发现问题，这份通讯录很整齐。")
    for i in rep.issues:
        lines.append(f"[{LEVEL_ZH[i.level]}] {i.message}")
    return "\n".join(lines)


def render_md(rep) -> str:
    c = rep.counts()
    lines = [f"# ContactLint 通讯录体检报告", "",
             f"- 来源：`{rep.source}`", f"- 联系人：{len(rep.contacts)} 条",
             f"- 健康分：**{rep.score}/100**（错误 {c['error']} · 警告 {c['warning']} · 提示 {c['info']}）",
             "- 报告默认打码号码，可放心转发；加 `--show-full` 显示完整号码。", ""]
    if not rep.issues:
        lines.append("没发现问题，这份通讯录很整齐。")
    for level in ("error", "warning", "info"):
        group = [i for i in rep.issues if i.level == level]
        if group:
            lines += [f"## {LEVEL_ZH[level]}", ""] + [f"- {i.message}" for i in group] + [""]
    return "\n".join(lines)


def render_json(rep) -> str:
    return json.dumps({
        "source": rep.source, "contacts": len(rep.contacts), "score": rep.score,
        "counts": rep.counts(),
        "issues": [{"level": i.level, "code": i.code, "rows": i.rows, "message": i.message}
                   for i in rep.issues],
    }, ensure_ascii=False, indent=2)


def _write_csv(path: str, rows: list[dict], fallback_fields: list[str]) -> None:
    fields = list(rows[0].keys()) if rows else fallback_fields
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="contactlint",
        description="ContactLint 通讯录体检：查同号异名/同名多号/坏号码/坏邮箱/空联系人，只读报告，默认不合并、不删除")
    ap.add_argument("path", nargs="?", help="通讯录文件（.csv/.tsv/.vcf）")
    ap.add_argument("--format", choices=("text", "md", "json"), default="text")
    ap.add_argument("-o", "--output", help="报告写到文件而不是屏幕")
    ap.add_argument("--require-org", action="store_true", help="缺公司/单位也提示（销售/CRM 通讯录用）")
    ap.add_argument("--show-full", action="store_true", help="报告显示完整号码（默认打码）")
    ap.add_argument("--plan", metavar="CSV", help="导出合并清单 CSV（只出清单，人工填决定，不执行）")
    ap.add_argument("--cleaned", metavar="CSV", help="导出清洗副本 CSV（号码规范化、去完全重复；不覆盖原文件）")
    ap.add_argument("--version", action="version", version=f"contactlint {__version__}")
    args = ap.parse_args(argv)

    if not args.path:
        ap.print_help()
        return 2
    src = Path(args.path)
    if not src.is_file():
        print(f"文件不存在：{args.path}", file=sys.stderr)
        return 2
    for target in (args.plan, args.cleaned):
        if target and Path(target).resolve() == src.resolve():
            print("拒绝覆盖原文件：请换一个输出文件名", file=sys.stderr)
            return 2

    contacts = load_contacts(src)
    rep = audit(contacts, source=str(src), require_org=args.require_org, show_full=args.show_full)
    rendered = {"text": render_text, "md": render_md, "json": render_json}[args.format](rep)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        print(f"报告已写入 {args.output}（健康分 {rep.score}/100）")
    else:
        print(rendered)
    if args.plan:
        rows = merge_plan_rows(rep)
        _write_csv(args.plan, rows, ["类型", "涉及行", "说明", "人工决定(保留/合并/删除)"])
        print(f"合并清单已写入 {args.plan}（{len(rows)} 组，填好决定再动手）")
    if args.cleaned:
        rows = cleaned_rows(contacts)
        _write_csv(args.cleaned, rows, ["姓名", "电话", "邮箱", "公司", "职位"])
        print(f"清洗副本已写入 {args.cleaned}（{len(contacts)} → {len(rows)} 条，原文件未动）")
    c = rep.counts()
    return 1 if (c["error"] or c["warning"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
