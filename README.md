# monitor — 中证A500（000510.SH）缠论「三买」每日扫描与邮件推送

从 `BEE-COME/chanlun-02` 迁移过来的独立定时任务仓库：每个工作日盘后自动扫描中证A500 全部 500 只成分股的日线缠论「三买」结构，并把精简 HTML 简报（附完整榜单 `a500_b3_report.md`）发到指定邮箱。

## 定时与手动触发
- 工作流：`.github/workflows/a500_b3_daily.yml`
- 定时：**周一至周五 北京时间 18:17**（`cron: '17 10 * * 1-5'`）
- 手动测试：GitHub → **Actions** → **A500 B3 Daily Scan** → **Run workflow**（可选 `sina` / `yahoo` 数据源，`old` 老笔 / `new` 新笔）

## Secrets 配置（沿用原 monitor 仓库）
在 **Settings → Secrets and variables → Actions → Repository secrets** 中配置：
- `EMAIL_SENDER`：发件邮箱
- `EMAIL_PASSWORD`：SMTP 授权码
- `EMAIL_RECEIVER`：收件邮箱

（可选）在 **Variables** 中配置 `SMTP_SERVER`，默认 `smtp.qq.com`（SSL 端口 `465`）。

## 本地运行
```bash
pip install -r requirements.txt
python3 tools/scan_a500_b3.py --source sina --workers 8
python3 tools/notify_a500_b3.py --dry-run
```

> 以上仅作缠论技术结构初筛，不构成任何投资建议。
