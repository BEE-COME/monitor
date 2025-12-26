import akshare as ak
import pandas as pd
import requests
import os
from datetime import datetime
import ssl
import smtplib
from email.mime.text import MIMEText
from email.header import Header


# 忽略SSL校验
ssl._create_default_https_context = ssl._create_unverified_context

# ================= 配置区域 =================

# 份额请根据你实际买入后的确认份额填写
PORTFOLIO = {
    "A500_Stock":   {"code": "022424", "shares": 12500, "name": "广发A500联接A", "type": "fund"},
    "Long_Bond":    {"code": "018285", "shares": 12500, "name": "鹏扬30年国债A", "type": "fund"},
    "Gold":         {"code": "000216", "shares": 12500, "name": "华安黄金联接A", "type": "fund"},
    "Cash":         {"code": "CASH",   "shares": 25000, "name": "余额宝/现金",   "type": "cash"}
}

UPPER_LIMIT = 0.30  
LOWER_LIMIT = 0.20  
PUSH_KEY = os.environ.get("PUSH_KEY") 

# ================= 核心逻辑 =================

def send_email(subject, content):
    # 配置信息（建议通过 GitHub Secrets 传入）
    smtp_server = "smtp.qq.com"  # 如果用163就改 smtp.163.com
    smtp_port = 465
    sender = os.environ.get("EMAIL_SENDER")     # 你的发件箱
    password = os.environ.get("EMAIL_PASSWORD") # 邮箱授权码（非登录密码）
    receiver = os.environ.get("EMAIL_RECEIVER") # 你的收件箱

    if not all([sender, password, receiver]):
        print("邮件配置不全，跳过发送")
        return

    message = MIMEText(content, 'markdown', 'utf-8') # 支持Markdown格式
    message['From'] = sender
    message['To'] = receiver
    message['Subject'] = Header(subject, 'utf-8')

    try:
        with smtplib.SMTP_SSL(smtp_server, smtp_port) as server:
            server.login(sender, password)
            server.sendmail(sender, [receiver], message.as_string())
        print("邮件推送成功")
    except Exception as e:
        print(f"邮件推送失败: {e}")
        
def get_fund_nav(fund_code):
    """获取基金最新净值"""
    print(f"正在获取基金数据: {fund_code}")
    try:
        # 修复点：参数名从 fund 改为 symbol
        df = ak.fund_open_fund_info_em(symbol=fund_code, indicator="单位净值走势")
        if df is not None and not df.empty:
            latest_nav = float(df.iloc[-1]['单位净值'])
            latest_date = df.iloc[-1]['净值日期']
            return latest_nav, latest_date
        return None, None
    except Exception as e:
        print(f"获取 {fund_code} 失败: {e}")
        return None, None

def send_push(title, content):
    if not PUSH_KEY:
        print("未配置 PUSH_KEY，取消推送")
        return
    url = f"https://sctapi.ftqq.com/{PUSH_KEY}.send"
    data = {"text": title, "desp": content}
    requests.post(url, data=data)

def main():
    total_asset_value = 0
    valid_portfolio = []
    
    print(f"开始巡检: {datetime.now()}")

    # 1. 获取数据并计算市值
    for key, item in PORTFOLIO.items():
        if item['type'] == 'cash':
            nav, date = 1.0, datetime.now().strftime("%Y-%m-%d")
        else:
            nav, date = get_fund_nav(item['code'])
        
        if nav is not None:
            market_value = nav * item['shares']
            item['current_value'] = market_value
            item['nav'] = nav
            item['date'] = date
            total_asset_value += market_value
            valid_portfolio.append(item)
        else:
            print(f"警告：无法获取 {item['name']} 的数据，跳过该项计算")

    if total_asset_value == 0:
        print("所有资产数据获取失败，退出。")
        return

    # 2. 计算占比并检查报警
    alert_messages = []
    summary_list = []

    for item in valid_portfolio:
        ratio = item['current_value'] / total_asset_value
        ratio_percent = ratio * 100
        
        status_line = f"- **{item['name']}**: 占比 {ratio_percent:.2f}% (市值:{item['current_value']:.0f})"
        summary_list.append(status_line)

        if ratio > UPPER_LIMIT:
            alert_messages.append(f"🚩 **卖出预警**: {item['name']} 占比已达 {ratio_percent:.2f}%")
        elif ratio < LOWER_LIMIT:
            alert_messages.append(f"🔵 **买入提示**: {item['name']} 占比仅为 {ratio_percent:.2f}%")

    # 3. 结果汇总与推送
    summary_text = f"### 总资产: {total_asset_value:.2f} 元\n\n" + "\n".join(summary_list)
    
    if alert_messages:
        full_content = "## 资产偏离预警\n" + "\n".join(alert_messages) + "\n\n---\n" + summary_text
        print("触发阈值，发送推送...")
        send_push("投资组合提醒", full_content)
        send_email("投资组合提醒", full_content)
    else:
        print("状态正常，无需提醒。")
        # 调试用：如果想每天都收到报告，可以取消下面这行的注释
        send_push("每日投资巡检", summary_text)
        send_email("每日投资巡检", summary_text)
if __name__ == "__main__":
    main()
