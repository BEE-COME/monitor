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
    "A500_Stock":   {"code": "022424", "shares": 12500, "name": "A500", "type": "fund"},
    "Long_Bond":    {"code": "018285", "shares": 12500, "name": "Bond30Y", "type": "fund"},
    "Gold":         {"code": "000216", "shares": 12500, "name": "Gold", "type": "fund"},
    "Cash":         {"code": "CASH",   "shares": 25000, "name": "Cash", "type": "cash"}
}

UPPER_LIMIT, LOWER_LIMIT = 0.30, 0.20

# 环境变量
PUSH_KEY = os.environ.get("PUSH_KEY")
EMAIL_SENDER = os.environ.get("EMAIL_SENDER")
EMAIL_PASSWORD = os.environ.get("EMAIL_PASSWORD")
EMAIL_RECEIVER = os.environ.get("EMAIL_RECEIVER")
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.qq.com")

# ================= 核心功能 =================

def get_fund_nav(fund_code):
    try:
        df = ak.fund_open_fund_info_em(symbol=fund_code, indicator="单位净值走势")
        if df is not None and not df.empty:
            return float(df.iloc[-1]['单位净值']), str(df.iloc[-1]['净值日期'])
        return None, None
    except Exception as e:
        print(f"获取 {fund_code} 失败: {e}")
        return None, None

def create_pie_chart(data):
    labels = [f"{k}\n({v:.1f}%)" for k, v in data.items()]
    plt.figure(figsize=(8, 6))
    plt.pie(data.values(), labels=labels, autopct='%1.1f%%', startangle=140, shadow=True)
    plt.title(f"Portfolio Distribution ({datetime.now().strftime('%Y-%m-%d')})")
    plt.savefig("portfolio.png")
    plt.close()

def send_email(title, html_content, chart_path=None):
    if not all([EMAIL_SENDER, EMAIL_PASSWORD, EMAIL_RECEIVER]):
        print("⚠️ 邮件配置缺失，跳过邮件发送")
        return

    msg = MIMEMultipart()
    msg['Subject'] = Header(title, 'utf-8')
    msg['From'] = EMAIL_SENDER
    msg['To'] = EMAIL_RECEIVER
    
    # 注意：这里改成了 'html' 格式
    msg.attach(MIMEText(html_content, 'html', 'utf-8'))
    
    if chart_path and os.path.exists(chart_path):
        with open(chart_path, 'rb') as f:
            img_data = f.read()
            img = MIMEImage(img_data)
            img.add_header('Content-ID', '<portfolio_img>') # 用于在HTML里引用图片
            img.add_header('Content-Disposition', 'attachment', filename="portfolio.png")
            msg.attach(img)
    
    try:
        with smtplib.SMTP_SSL(SMTP_SERVER, 465) as server: 
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, [EMAIL_RECEIVER], msg.as_string())
        print("✅ 邮件发送成功！")
    except Exception as e:
        print(f"❌ 邮件发送失败: {e}")

def send_wechat(title, md_content):
    if PUSH_KEY:
        try:
            requests.post(f"https://sctapi.ftqq.com/{PUSH_KEY}.send", data={"text": title, "desp": md_content})
            print("✅ 微信推送成功")
        except Exception as e:
            print(f"❌ 微信推送失败: {e}")

def main():
    total_val = 0
    results = []
    chart_data = {}
    alert_msgs = []

    print(f"开始巡检: {datetime.now()}")

    # 1. 获取数据
    for key, item in PORTFOLIO.items():
        if item['type'] == 'cash':
            nav, date = 1.0, datetime.now().strftime("%Y-%m-%d")
        else:
            nav, date = get_fund_nav(item['code'])
        
        if nav:
            val = nav * item['shares']
            item['val'] = val
            item['nav'] = nav
            item['date'] = date
            item['ratio'] = 0 # 占位
            total_val += val
            results.append(item)
        else:
            print(f"⚠️ 跳过 {item['name']}")

    if total_val == 0: return

    # 2. 计算占比
    for item in results:
        ratio = item['val'] / total_val
        item['ratio_pct'] = ratio * 100
        chart_data[item['name']] = ratio * 100
        
        if ratio > UPPER_LIMIT: 
            alert_msgs.append(f"🔴 卖出预警: {item['name']} (占比 {ratio*100:.1f}%)")
        elif ratio < LOWER_LIMIT: 
            alert_msgs.append(f"🔵 买入提示: {item['name']} (占比 {ratio*100:.1f}%)")

    # 3. 生成图表
    create_pie_chart(chart_data)

    # 4. 准备表格数据 (Pandas)
    df = pd.DataFrame(results)
    # 选取需要的列并重命名
    df_display = df[['name', 'val', 'ratio_pct', 'nav', 'date']].copy()
    df_display.columns = ['资产名称', '当前市值(元)', '占比(%)', '今日净值', '净值日期']
    # 格式化数字
    df_display['当前市值(元)'] = df_display['当前市值(元)'].apply(lambda x: f"{x:,.2f}")
    df_display['占比(%)'] = df_display['占比(%)'].apply(lambda x: f"{x:.2f}%")
    df_display['今日净值'] = df_display['今日净值'].apply(lambda x: f"{x:.4f}")

    # 5. 构建内容
    title = "【巡检】需再平衡" if alert_msgs else "【巡检】资产正常"
    
    # --- 微信内容 (Markdown) ---
    md_content = f"### 总资产: {total_val:,.2f} 元\n\n"
    if alert_msgs: md_content += "> " + "\n> ".join(alert_msgs) + "\n\n"
    md_content += df_display.to_markdown(index=False) # 需要 tabulate 库，但 GitHub Actions 环境通常自带或可用

    # --- 邮件内容 (HTML) ---
    # CSS 样式：简单的边框和内边距
    html_table = df_display.to_html(index=False, classes='table', border=1, justify='center')
    html_content = f"""
    <html>
      <body>
        <h2>今日总资产: <span style="color:red">{total_val:,.2f} 元</span></h2>
        {'<p style="color:red; font-weight:bold">' + '<br>'.join(alert_msgs) + '</p>' if alert_msgs else '<p style="color:green">当前持仓比例健康，无需操作。</p>'}
        <hr>
        <h3>资产详情表</h3>
        {html_table}
        <br>
        <h3>分布图</h3>
        <img src="cid:portfolio_img">
      </body>
    </html>
    """

    # 6. 发送
    send_wechat(title, md_content)
    send_email(title, html_content, "portfolio.png")

if __name__ == "__main__":
    main()
