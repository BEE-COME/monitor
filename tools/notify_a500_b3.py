#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中证A500「三买」扫描结果 HTML 邮件推送脚本。

沿用 BEE-COME/monitor 的 SMTP 环境变量约定：
    EMAIL_SENDER    发件邮箱
    EMAIL_PASSWORD  SMTP 授权码（放 GitHub Secrets，勿硬编码）
    EMAIL_RECEIVER  收件邮箱
    SMTP_SERVER     SMTP 服务器，默认 smtp.qq.com
    SMTP_PORT       SSL 端口，默认 465

用法：
    python3 tools/notify_a500_b3.py                # 读取 out/a500_b3_report.json 并发送
    python3 tools/notify_a500_b3.py --dry-run      # 只生成预览 HTML，不真正发信
"""
import os
import sys
import json
import html
import smtplib
import argparse
import datetime
from email.header import Header
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

OUT = os.environ.get("CHANLUN_OUT") or os.path.join(REPO, "out")
os.makedirs(OUT, exist_ok=True)

EMAIL_SENDER = os.environ.get("EMAIL_SENDER", "").strip()
EMAIL_PASSWORD = os.environ.get("EMAIL_PASSWORD", "").strip()
EMAIL_RECEIVER = os.environ.get("EMAIL_RECEIVER", "").strip()
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.qq.com").strip() or "smtp.qq.com"
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))


def _esc(val):
    return html.escape(str(val))


def _table(rows, empty_text="暂无"):
    if not rows:
        return f'<p style="color:#666;margin:6px 0 14px;">{_esc(empty_text)}</p>'
    trs = []
    for x in rows:
        star = '<span style="color:#d97706;font-weight:bold;">★共振 </span>' if x.get("both_above") else ""
        pc = f'{x["pc_zg"]:.2f} ({x["dist_pc"]:+.1f}%)' if x.get("pc_zg") is not None else "无"
        sc = f'{x["sc_zg"]:.2f} ({x["dist_sc"]:+.1f}%)' if x.get("sc_zg") is not None else "无"
        b3 = " / ".join(f'{b["level"]}:{b["date"]}({b["price"]})' for b in x.get("recent_b3", [])) or "-"
        trs.append(
            "<tr>"
            f'<td style="padding:6px 8px;border-bottom:1px solid #eee;">{star}{_esc(x["name"])}</td>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #eee;color:#555;">{_esc(x["symbol"])}</td>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #eee;text-align:right;">{x["close"]:.2f}</td>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #eee;">{_esc(pc)}</td>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #eee;">{_esc(sc)}</td>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #eee;color:#0f766e;">{_esc(b3)}</td>'
            "</tr>"
        )
    return (
        '<table style="border-collapse:collapse;width:100%;font-size:13px;margin:6px 0 16px;">'
        '<thead><tr style="background:#f3f4f6;text-align:left;">'
        '<th style="padding:6px 8px;border-bottom:2px solid #d1d5db;">名称</th>'
        '<th style="padding:6px 8px;border-bottom:2px solid #d1d5db;">代码</th>'
        '<th style="padding:6px 8px;border-bottom:2px solid #d1d5db;text-align:right;">收盘</th>'
        '<th style="padding:6px 8px;border-bottom:2px solid #d1d5db;">笔ZG(距离)</th>'
        '<th style="padding:6px 8px;border-bottom:2px solid #d1d5db;">段ZG(距离)</th>'
        '<th style="padding:6px 8px;border-bottom:2px solid #d1d5db;">三买记录</th>'
        '</tr></thead>'
        f'<tbody>{"".join(trs)}</tbody></table>'
    )


def _etf_table(rows):
    if not rows:
        return '<p style="color:#666;margin:6px 0 14px;">暂无 ETF 数据</p>'
    trs = []
    for x in rows:
        if x.get("tier") == "A":
            status = '<span style="color:#0f766e;font-weight:bold;">A档:三买</span>'
        elif x.get("tier") == "B":
            status = '<span style="color:#d97706;font-weight:bold;">B档:★共振</span>' if x.get("both_above") else "B档:上方等回踩"
        elif x.get("tier") == "C":
            status = "C档:贴沿待突破"
        else:
            status = "下跌/箱体内" if x.get("seg_dir") == "down" else "区间震荡"
        amt = x.get("avg_amt_yi")
        amt_s = f"{amt:.2f}亿" + (' <span style="color:#b45309;">⚠</span>' if amt < 1.0 else "") if amt is not None else "-"
        pc = f'{x["pc_zg"]:.3f} ({x["dist_pc"]:+.1f}%)' if x.get("pc_zg") is not None else "无"
        sc = f'{x["sc_zg"]:.3f} ({x["dist_sc"]:+.1f}%)' if x.get("sc_zg") is not None else "无"
        b3 = " / ".join(f'{b["level"]}:{b["date"]}({b["price"]})' for b in x.get("recent_b3", [])) or "-"
        trs.append(
            "<tr>"
            f'<td style="padding:5px 7px;border-bottom:1px solid #eee;color:#555;">{_esc(x.get("tier_group",""))}</td>'
            f'<td style="padding:5px 7px;border-bottom:1px solid #eee;">{_esc(x["name"])}</td>'
            f'<td style="padding:5px 7px;border-bottom:1px solid #eee;color:#555;">{_esc(x["symbol"])}</td>'
            f'<td style="padding:5px 7px;border-bottom:1px solid #eee;text-align:right;">{x["close"]:.3f}</td>'
            f'<td style="padding:5px 7px;border-bottom:1px solid #eee;text-align:right;">{amt_s}</td>'
            f'<td style="padding:5px 7px;border-bottom:1px solid #eee;">{_esc(pc)}</td>'
            f'<td style="padding:5px 7px;border-bottom:1px solid #eee;">{_esc(sc)}</td>'
            f'<td style="padding:5px 7px;border-bottom:1px solid #eee;">{status}</td>'
            f'<td style="padding:5px 7px;border-bottom:1px solid #eee;color:#0f766e;">{_esc(b3)}</td>'
            "</tr>"
        )
    return (
        '<table style="border-collapse:collapse;width:100%;font-size:12px;margin:6px 0 16px;">'
        '<thead><tr style="background:#f3f4f6;text-align:left;">'
        '<th style="padding:5px 7px;border-bottom:2px solid #d1d5db;">分组</th>'
        '<th style="padding:5px 7px;border-bottom:2px solid #d1d5db;">名称</th>'
        '<th style="padding:5px 7px;border-bottom:2px solid #d1d5db;">代码</th>'
        '<th style="padding:5px 7px;border-bottom:2px solid #d1d5db;text-align:right;">收盘</th>'
        '<th style="padding:5px 7px;border-bottom:2px solid #d1d5db;text-align:right;">20日均额</th>'
        '<th style="padding:5px 7px;border-bottom:2px solid #d1d5db;">笔ZG(距离)</th>'
        '<th style="padding:5px 7px;border-bottom:2px solid #d1d5db;">段ZG(距离)</th>'
        '<th style="padding:5px 7px;border-bottom:2px solid #d1d5db;">状态</th>'
        '<th style="padding:5px 7px;border-bottom:2px solid #d1d5db;">近期三买</th>'
        '</tr></thead>'
        f'<tbody>{"".join(trs)}</tbody></table>'
    )


def build_email(data):
    idx = data.get("index") or {}
    etfs = data.get("etfs") or []
    tier_a = data.get("tier_a") or []
    tier_b = data.get("tier_b") or []
    tier_c = data.get("tier_c") or []
    errors = data.get("errors") or []

    b_star = [x for x in tier_b if x.get("both_above")][:15]
    c_top = tier_c[:10]
    a_star_cnt = sum(1 for x in tier_a if x.get("both_above"))

    report_date = idx.get("date") or datetime.date.today().isoformat()
    title = f"中证A500三买日报 {report_date} | ETF {len(etfs)}只 · A档{len(tier_a)}只(共振{a_star_cnt}) · B档{len(tier_b)}只"

    if "error" not in idx and idx.get("close") is not None:
        idx_block = (
            f'<div style="background:#f8fafc;border-left:4px solid #2563eb;padding:10px 14px;margin:10px 0 18px;font-size:13px;">'
            f'<b>大盘背景（中证A500 · {_esc(idx.get("date"))}）</b>：收盘 <b>{idx.get("close")}</b> ｜ '
            f'当前大段 <b>{_esc(idx.get("seg_dir"))}</b> ｜ '
            f'笔ZG <code>{_esc(idx.get("pc_zg"))}</code>（{_esc(idx.get("dist_pc"))}%）｜ '
            f'段ZG <code>{_esc(idx.get("sc_zg"))}</code>（{_esc(idx.get("dist_sc"))}%）'
            f'</div>'
        )
    else:
        idx_block = '<p style="color:#b45309;">大盘指数数据获取失败。</p>'

    html_body = (
        '<html><body style="font-family:-apple-system,BlinkMacSystemFont,Segoe UI,PingFang SC,Microsoft YaHei,sans-serif;color:#111827;max-width:960px;margin:0 auto;padding:16px;">'
        f'<h2 style="margin:0 0 8px;">中证A500（000510.SH）日线「三买」简报</h2>'
        f'<p style="color:#6b7280;font-size:12px;margin:0 0 12px;">日期：{_esc(report_date)} ｜ ETF {len(etfs)} 只 ｜ A档 {len(tier_a)} 只 ｜ B档 {len(tier_b)} 只（精选共振前 {len(b_star)} 只）｜ C档 {len(tier_c)} 只（展示前 {len(c_top)} 只）｜ 失败 {len(errors)} 只</p>'
        f'{idx_block}'
        f'<h3 style="margin:14px 0 4px;">ETF 观察池（国内源 sina，{len(etfs)} 只）</h3>'
        f'{_etf_table(etfs)}'
        f'<h3 style="margin:14px 0 4px;">A 档：近期已触发「三买」（全量 {len(tier_a)} 只）</h3>'
        f'{_table(tier_a, "近期无新增三买")}'
        f'<h3 style="margin:14px 0 4px;">B 档：大段向上 + 双中枢共振（Top {len(b_star)} / 共 {len(tier_b)} 只）</h3>'
        f'{_table(b_star, "暂无双中枢共振候选，完整 B 档见附件")}'
        f'<h3 style="margin:14px 0 4px;">C 档：紧贴 ZG 下方待突破（Top {len(c_top)} / 共 {len(tier_c)} 只）</h3>'
        f'{_table(c_top, "暂无贴沿待突破标的")}'
        '<p style="color:#6b7280;font-size:12px;margin-top:18px;border-top:1px solid #e5e7eb;padding-top:10px;">'
        '完整榜单见邮件附件 <code>a500_b3_report.md</code>（或 GitHub Actions Artifact）。'
        '提示：★共振 表示同时站在最新笔中枢与大线段中枢上沿 ZG 上方；ETF 成交额带 ⚠ 表示近 20 日均额低于 1 亿元（注意滑点/折溢价）。本邮件仅作缠论技术结构初筛，不构成任何投资建议。'
        '</p></body></html>'
    )
    return title, html_body


def send_email(title, html_content, attachment_path=None):
    if not all([EMAIL_SENDER, EMAIL_PASSWORD, EMAIL_RECEIVER]):
        print("邮件配置缺失（需要 EMAIL_SENDER / EMAIL_PASSWORD / EMAIL_RECEIVER），跳过发送。")
        return False

    msg = MIMEMultipart()
    msg["Subject"] = Header(title, "utf-8")
    msg["From"] = EMAIL_SENDER
    msg["To"] = EMAIL_RECEIVER
    msg.attach(MIMEText(html_content, "html", "utf-8"))

    if attachment_path and os.path.exists(attachment_path):
        with open(attachment_path, "rb") as f:
            part = MIMEApplication(f.read(), Name=os.path.basename(attachment_path))
        part["Content-Disposition"] = f'attachment; filename="{os.path.basename(attachment_path)}"'
        msg.attach(part)

    with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
        server.login(EMAIL_SENDER, EMAIL_PASSWORD)
        server.sendmail(EMAIL_SENDER, [EMAIL_RECEIVER], msg.as_string())

    print(f"邮件发送成功：{title} -> {EMAIL_RECEIVER}")
    return True


def main():
    ap = argparse.ArgumentParser(description="发送中证A500三买扫描邮件")
    ap.add_argument("--report-json", default=os.path.join(OUT, "a500_b3_report.json"))
    ap.add_argument("--report-md", default=os.path.join(OUT, "a500_b3_report.md"))
    ap.add_argument("--dry-run", action="store_true", help="只输出 HTML 预览文件，不发信")
    args = ap.parse_args()

    data = json.load(open(args.report_json, encoding="utf-8"))
    title, html_body = build_email(data)

    if args.dry_run:
        preview = os.path.join(OUT, "a500_b3_email_preview.html")
        with open(preview, "w", encoding="utf-8") as f:
            f.write(html_body)
        print(f"[dry-run] 标题: {title}")
        print(f"[dry-run] 预览已写入: {preview}")
        return

    ok = send_email(title, html_body, attachment_path=args.report_md)
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
