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
    "A500_Stock":   {"code": "022424", "shares": 12500, "name": "中证A500", "type": "fund"},
    "Long_Bond":    {"code": "018285", "shares": 12500, "name": "30年国债", "type": "fund"},
    "Gold":         {"code": "000216", "shares": 12500, "name": "黄金ETF", "type": "fund"},
    "Cash":         {"code": "CASH",   "shares": 25000, "name": "余额宝/现金", "type": "cash"}
}

UPPER_LIMIT, LOWER_LIMIT = 0.30, 0.20
PUSH_KEY = os.environ.get("PUSH_KEY")
EMAIL_SENDER = os.environ.get("EMAIL_SENDER")
EMAIL_PASSWORD = os.environ.get("EMAIL_PASSWORD")
EMAIL_RECEIVER = os.environ.get("EMAIL_RECEIVER")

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
    plt.rcParams['font.sans-serif'] = ['SimHei'] # 可能在Linux下失效，下文有处理
    plt.rcParams['axes.unicode_minus'] = False
    labels = [f"{k}\n({v:.1f}%)" for k, v in data.items()]
    plt.figure(figsize=(8, 6))
    plt.pie(data.values(), labels=labels, autopct='%1.1f%%', startangle=140, shadow=True)
    plt.title(f"资产分布图 ({datetime.now().strftime('%Y-%m-%d')})")
    plt.savefig("portfolio.png")
    plt.close()

def send_all_notifs(title, content, chart_path=None):
    # 1. Server酱推送
    if PUSH_KEY:
        requests.post(f"https://sctapi.ftqq.com/{PUSH_KEY}.send", data={"text": title, "desp": content})
    
    # 2. 邮件推送 (带附件)
    if all([EMAIL_SENDER, EMAIL_PASSWORD, EMAIL_RECEIVER]):
        msg = MIMEMultipart()
        msg['Subject'] = Header(title, 'utf-8')
        msg['From'] = EMAIL_SENDER
        msg['To'] = EMAIL_RECEIVER
        
        # 邮件正文
        msg.attach(MIMEText(content, 'markdown', 'utf-8'))
        
        # 附件图片
        if chart_path and os.path.exists(chart_path):
            with open(chart_path, 'rb') as f:
                img_data = f.read()
                img = MIMEImage(img_data)
                img.add_header('Content-ID', '<portfolio_img>')
                img.add_header('Content-Disposition', 'attachment', filename="portfolio.png")
                msg.attach(img)
        
        try:
            with smtplib.SMTP_SSL("smtp.qq.com", 465) as server: # 如用163请改smtp.163.com
                server.login(EMAIL_SENDER, EMAIL_PASSWORD)
                server.sendmail(EMAIL_SENDER, [EMAIL_RECEIVER], msg.as_string())
            print("邮件发送成功")
        except Exception as e:
            print(f"邮件发送失败: {e}")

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

    if total_val == 0: return

    # 逻辑分析
    chart_data = {}
    alert_msgs = []
    md_table = "| 资产 | 市值 | 占比 | 净值 |\n| :--- | :--- | :--- | :--- |\n"
    
    for item in results:
        ratio = item['val'] / total_val
        chart_data[item['name']] = ratio * 100
        md_table += f"| {item['name']} | {item['val']:.0f} | {ratio*100:.2f}% | {item['nav']:.4f} |\n"
        if ratio > UPPER_LIMIT: alert_msgs.append(f"🔴 **卖出预警**: {item['name']} 占比过高")
        elif ratio < LOWER_LIMIT: alert_msgs.append(f"🔵 **买入提示**: {item['name']} 占比过低")

    # 生成图表
    create_pie_chart(chart_data)

    # 组装消息
    title = "【投资组合巡检】触发平衡提醒" if alert_msgs else "【投资组合巡检】今日状态正常"
    full_md = f"## 总市值: {total_val:.2f}\n\n" + ("> " + "\n> ".join(alert_msgs) + "\n\n" if alert_msgs else "") + md_table
    
    send_all_notifs(title, full_md, "portfolio.png")

if __name__ == "__main__":
    main()
