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
    "A500_Stock":    {"code": "022424", "shares": 12500, "name": "A500", "type": "fund"},
    "Long_Bond":     {"code": "018285", "shares": 12500, "name": "Bond30Y", "type": "fund"},
    "Gold":          {"code": "000216", "shares": 12500, "name": "Gold", "type": "fund"},
    "Cash":          {"code": "CASH",   "shares": 25000, "name": "Cash", "type": "cash"}
}

UPPER_LIMIT, LOWER_LIMIT = 0.30, 0.20
GOLD_DROP_THRESHOLD = -0.05  # 黄金跌幅超过5%判定为大跌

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

def analyze_gold_status(fund_code):
    """分析黄金回撤情况"""
    try:
        df = ak.fund_open_fund_info_em(symbol=fund_code, indicator="单位净值走势")
        if df is None or df.empty: return None
        
        df['单位净值'] = df['单位净值'].astype(float)
        recent_year = df.tail(250) # 获取约一年交易日数据
        current_nav = recent_year.iloc[-1]['单位净值']
        max_nav = recent_year['单位净值'].max()
        
        drawdown = (current_nav - max_nav) / max_nav
        return drawdown
    except:
        return None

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
    msg.attach(MIMEText(html_content, 'html', 'utf-8'))
    
    if chart_path and os.path.exists(chart_path):
        with open(chart_path, 'rb') as f:
            img = MIMEImage(f.read())
            img.add_header('Content-ID', '<portfolio_img>')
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
    market_signals = []

    print(f"开始巡检: {datetime.now()}")

    # 1. 获取数据
    for key, item in PORTFOLIO.items():
        if item['type'] == 'cash':
            nav, date = 1.0, datetime.now().strftime("%Y-%m-%d")
        else:
            nav, date = get_fund_nav(item['code'])
            # 针对黄金进行深度分析
            if key == "Gold":
                dd = analyze_gold_status(item['code'])
                if dd and dd <= GOLD_DROP_THRESHOLD:
                    market_signals.append(f"📉 黄金大跌特报：当前较年内高点回撤 {dd*100:.2f}%")
        
        if nav:
            val = nav * item['shares']
            item['val'], item['nav'], item['date'] = val, nav, date
            total_val += val
            results.append(item)

    if total_val == 0: return

    # 2. 计算占比与触发逻辑
    for item in results:
        ratio = item['val'] / total_val
        item['ratio_pct'] = ratio * 100
        chart_data[item['name']] = ratio * 100
        
        if ratio > UPPER_LIMIT: 
            alert_msgs.append(f"🔴 卖出预警: {item['name']} (占比 {ratio*100:.1f}%)")
        elif ratio < LOWER_LIMIT: 
            # 结合黄金大跌信息
            buy_note = "【强烈建议买入】" if item['name'] == "Gold" and any("📉" in s for s in market_signals) else "买入提示"
            alert_msgs.append(f"🔵 {buy_note}: {item['name']} (占比 {ratio*100:.1f}%)")

    # 3. 生成图表
    create_pie_chart(chart_data)

    # 4. 准备展示数据
    df_display = pd.DataFrame(results)[['name', 'val', 'ratio_pct', 'nav', 'date']]
    df_display.columns = ['资产', '市值', '占比%', '净值', '日期']
    df_display['市值'] = df_display['市值'].map('{:,.0f}'.format)
    df_display['占比%'] = df_display['占比%'].map('{:.2f}%'.format)

    # 5. 构建通知内容
    status_title = "【巡检】" + ("需再平衡" if alert_msgs else "资产正常")
    if market_signals: status_title = "【机会提示】" + status_title

    # 微信 Markdown
    md_content = f"## 总资产: {total_val:,.2f} 元\n\n"
    if market_signals: md_content += "### 💡 市场机会\n" + "\n".join(market_signals) + "\n\n"
    if alert_msgs: md_content += "### ⚖️ 操作建议\n- " + "\n- ".join(alert_msgs) + "\n\n"
    md_content += df_display.to_markdown(index=False)

    # 邮件 HTML
    html_table = df_display.to_html(index=False, border=1, justify='center', classes='table')
    html_content = f"""
    <html>
      <body style="font-family: sans-serif;">
        <h2 style="color: #333;">总资产: <span style="color:red">{total_val:,.2f} 元</span></h2>
        {('<div style="background:#fff3cd; padding:10px; border-radius:5px;"><b>市场信号:</b><br>' + '<br>'.join(market_signals) + '</div>') if market_signals else ''}
        <p style="font-weight:bold; color:{'red' if alert_msgs else 'green'};">
            {('<br>'.join(alert_msgs)) if alert_msgs else '当前持仓比例正常。'}
        </p>
        <hr>
        {html_table}
        <br>
        <img src="cid:portfolio_img" style="max-width:600px;">
      </body>
    </html>
    """

    # 6. 发送
    send_wechat(status_title, md_content)
    send_email(status_title, html_content, "portfolio.png")

if __name__ == "__main__":
    main()
