import akshare as ak
import pandas as pd
import requests
import os
import ssl
import smtplib
import matplotlib.pyplot as plt
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.image import MIMEImage
from email.header import Header

# 忽略SSL校验
ssl._create_default_https_context = ssl._create_unverified_context

# ================= 配置区域 =================
PORTFOLIO = {
    "A500_Stock":   {"code": "022424", "shares": 12500, "name": "A500", "type": "fund"}, # 改成英文名防乱码
    "Long_Bond":    {"code": "018285", "shares": 12500, "name": "Bond30Y", "type": "fund"},
    "Gold":         {"code": "000216", "shares": 12500, "name": "Gold", "type": "fund"},
    "Cash":         {"code": "CASH",   "shares": 25000, "name": "Cash", "type": "cash"}
}

UPPER_LIMIT, LOWER_LIMIT = 0.30, 0.20

# 从环境变量获取配置
PUSH_KEY = os.environ.get("PUSH_KEY")
EMAIL_SENDER = os.environ.get("EMAIL_SENDER")
EMAIL_PASSWORD = os.environ.get("EMAIL_PASSWORD")
EMAIL_RECEIVER = os.environ.get("EMAIL_RECEIVER")
# 增加 SMTP 服务器配置，默认为 QQ，如果是 163 请在 Secrets 里配置 SMTP_SERVER 为 smtp.163.com
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.qq.com") 

# ================= 核心功能 =================

def get_fund_nav(fund_code):
    try:
        df = ak.fund_open_fund_info_em(symbol=fund_code, indicator="单位净值走势")
        if df is not None and not df.empty:
            return float(df.iloc[-1]['单位净值']), df.iloc[-1]['净值日期']
        return None, None
    except Exception as e:
        print(f"获取 {fund_code} 失败: {e}")
        return None, None

def create_pie_chart(data):
    # GitHub Actions 环境没有 SimHei，强制使用默认英文字体，避免方框乱码
    # 这里的 labels 我们已经改成了英文
    labels = [f"{k}\n({v:.1f}%)" for k, v in data.items()]
    plt.figure(figsize=(8, 6))
    plt.pie(data.values(), labels=labels, autopct='%1.1f%%', startangle=140, shadow=True)
    plt.title(f"Portfolio Distribution ({datetime.now().strftime('%Y-%m-%d')})")
    plt.savefig("portfolio.png")
    plt.close()

def send_all_notifs(title, content, chart_path=None):
    # 1. Server酱推送
    if PUSH_KEY:
        print("正在发送Server酱推送...")
        try:
            requests.post(f"https://sctapi.ftqq.com/{PUSH_KEY}.send", data={"text": title, "desp": content})
        except Exception as e:
            print(f"Server酱发送失败: {e}")
    
    # 2. 邮件推送 (带附件)
    # 增加打印，方便排查为什么没发邮件
    if not all([EMAIL_SENDER, EMAIL_PASSWORD, EMAIL_RECEIVER]):
        print("⚠️ 警告：邮件配置缺失！请检查 Github Secrets 中是否配置了 SENDER, PASSWORD 和 RECEIVER。")
        print(f"当前检测状态: Sender={'OK' if EMAIL_SENDER else 'Missing'}, Password={'OK' if EMAIL_PASSWORD else 'Missing'}, Receiver={'OK' if EMAIL_RECEIVER else 'Missing'}")
        return

    msg = MIMEMultipart()
    msg['Subject'] = Header(title, 'utf-8')
    msg['From'] = EMAIL_SENDER
    msg['To'] = EMAIL_RECEIVER
    
    msg.attach(MIMEText(content, 'markdown', 'utf-8'))
    
    if chart_path and os.path.exists(chart_path):
        with open(chart_path, 'rb') as f:
            img_data = f.read()
            img = MIMEImage(img_data)
            img.add_header('Content-ID', '<portfolio_img>')
            img.add_header('Content-Disposition', 'attachment', filename="portfolio.png")
            msg.attach(img)
    
    try:
        print(f"正在连接 SMTP 服务器: {SMTP_SERVER}...")
        with smtplib.SMTP_SSL(SMTP_SERVER, 465) as server: 
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, [EMAIL_RECEIVER], msg.as_string())
        print("✅ 邮件发送成功！")
    except Exception as e:
        print(f"❌ 邮件发送失败: {e}")

def main():
    total_val = 0
    results = []
    print(f"开始巡检: {datetime.now()}")

    for key, item in PORTFOLIO.items():
        nav, date = (1.0, datetime.now().strftime("%Y-%m-%d")) if item['type'] == 'cash' else get_fund_nav(item['code'])
        if nav:
            val = nav * item['shares']
            item.update({'val': val, 'nav': nav})
            total_val += val
            results.append(item)
        else:
            print(f"⚠️ 跳过 {item['name']}，因为未获取到净值")

    if total_val == 0: 
        print("总资产为0，停止运行")
        return

    # 逻辑分析
    chart_data = {}
    alert_msgs = []
    # 表格里用中文无所谓，因为 Markdown 纯文本支持中文
    # 但 PORTFOLIO 里的 name 最好留英文给图表用
    md_table = "| Asset | Val | Ratio | NAV |\n| :--- | :--- | :--- | :--- |\n"
    
    for item in results:
        ratio = item['val'] / total_val
        chart_data[item['name']] = ratio * 100
        md_table += f"| {item['name']} | {item['val']:.0f} | {ratio*100:.2f}% | {item['nav']:.4f} |\n"
        if ratio > UPPER_LIMIT: alert_msgs.append(f"🔴 **卖出预警**: {item['name']} 占比过高")
        elif ratio < LOWER_LIMIT: alert_msgs.append(f"🔵 **买入提示**: {item['name']} 占比过低")

    # 生成图表
    create_pie_chart(chart_data)

    # 组装消息
    title = "【Portfolio Check】Rebalance Alert" if alert_msgs else "【Portfolio Check】Normal"
    full_md = f"## Total: {total_val:.2f}\n\n" + ("> " + "\n> ".join(alert_msgs) + "\n\n" if alert_msgs else "") + md_table
    
    send_all_notifs(title, full_md, "portfolio.png")

if __name__ == "__main__":
    main()
