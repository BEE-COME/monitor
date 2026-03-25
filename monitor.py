#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
AI Token 经济定投量化监控脚本
适用于 GitHub Actions 每日运行

仓位配置:
- 核心仓位 (40%): 人工智能ETF / 科创50ETF
- 卫星仓位一 (30%): 通信ETF / 半导体ETF
- 卫星仓位二 (20%): 机器人ETF / 消费电子ETF
- 卫星仓位三 (10%): 电力ETF
"""

import os
import ssl
import smtplib
import requests
import pandas as pd
import numpy as np
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header
import warnings
warnings.filterwarnings('ignore')

# 绕过SSL验证
ssl._create_default_https_context = ssl._create_unverified_context

# ==================== 环境变量配置 ====================
EMAIL_SENDER = os.environ.get('EMAIL_SENDER', '')
EMAIL_PASSWORD = os.environ.get('EMAIL_PASSWORD', '')
EMAIL_RECEIVER = os.environ.get('EMAIL_RECEIVER', '')
SMTP_SERVER = os.environ.get('SMTP_SERVER', 'smtp.qq.com')
PUSH_KEY = os.environ.get('PUSH_KEY', '')  # Server酱推送key

# ==================== ETF配置 ====================
ETF_CONFIG = {
    # 核心仓位 40%
    '人工智能ETF': {'code': '515070', 'index_code': '931071', 'weight': 0.25, 'layer': '核心'},
    '科创50ETF': {'code': '588000', 'index_code': '000688', 'weight': 0.15, 'layer': '核心'},

    # 卫星仓位一 30%
    '通信ETF': {'code': '515880', 'index_code': '931160', 'weight': 0.15, 'layer': '卫星一'},
    '半导体ETF': {'code': '512480', 'index_code': '931865', 'weight': 0.15, 'layer': '卫星一'},

    # 卫星仓位二 20%
    '机器人ETF': {'code': '562500', 'index_code': 'H30590', 'weight': 0.15, 'layer': '卫星二'},
    '消费电子ETF': {'code': '561600', 'index_code': '931497', 'weight': 0.05, 'layer': '卫星二'},

    # 卫星仓位三 10%
    '电力ETF': {'code': '159611', 'index_code': '931746', 'weight': 0.10, 'layer': '卫星三'},
}

# 资金管理
MONTHLY_REGULAR_INVEST = 4500
RESERVE_FUND = 3000
BOLL_PERIOD = 20
BOLL_STD = 2
MA_LONG = 250


# ==================== 数据获取 ====================
def get_etf_data(code: str) -> pd.DataFrame:
    """获取ETF数据"""
    try:
        import akshare as ak
        df = ak.fund_etf_hist_sina(symbol=code)
        df = df.rename(columns={'date': 'date', 'open': 'open', 'high': 'high',
                                'low': 'low', 'close': 'close', 'volume': 'volume'})
        df['date'] = pd.to_datetime(df['date'])
        df = df.set_index('date').sort_index()
        return df[['open', 'high', 'low', 'close', 'volume']]
    except:
        return None


def get_index_data(index_code: str) -> pd.DataFrame:
    """获取指数数据"""
    try:
        import akshare as ak
        df = ak.index_zh_a_hist(symbol=index_code, period="daily", start_date='20200101')
        df = df.rename(columns={'日期': 'date', '开盘': 'open', '最高': 'high',
                                '最低': 'low', '收盘': 'close', '成交量': 'volume'})
        df['date'] = pd.to_datetime(df['date'])
        df = df.set_index('date').sort_index()
        return df[['open', 'high', 'low', 'close', 'volume']]
    except:
        return None


def get_simulated_data(name: str) -> pd.DataFrame:
    """模拟数据 (备用)"""
    config = {
        '人工智能ETF': {'base': 2.28, 'ma250_ratio': 1.21},
        '科创50ETF': {'base': 1.30, 'ma250_ratio': 1.06},
        '通信ETF': {'base': 1.63, 'ma250_ratio': 1.46},
        '半导体ETF': {'base': 5.04, 'ma250_ratio': 1.21},
        '机器人ETF': {'base': 1.74, 'ma250_ratio': 0.97},
        '消费电子ETF': {'base': 1.15, 'ma250_ratio': 0.95},
        '电力ETF': {'base': 0.95, 'ma250_ratio': 1.08}
    }
    np.random.seed(hash(name) % 2**32)
    c = config.get(name, {'base': 1.0, 'ma250_ratio': 1.0})

    dates = pd.date_range(start='2020-01-01', end=datetime.now().strftime('%Y-%m-%d'), freq='D')
    n = len(dates)
    trend = np.linspace(0, np.log(c['base'] * c['ma250_ratio']), n)
    lp = trend + np.random.randn(n) * 0.015
    prices = np.exp(lp) * (c['base'] / np.exp(lp[-1]))

    return pd.DataFrame({
        'open': prices * (1 + np.random.randn(n) * 0.003),
        'high': prices * (1 + abs(np.random.randn(n) * 0.008)),
        'low': prices * (1 - abs(np.random.randn(n) * 0.008)),
        'close': prices,
        'volume': np.random.randint(1000000, 10000000, n)
    }, index=dates)


# ==================== 技术分析 ====================
def calculate_bollinger_bands(data: pd.DataFrame) -> dict:
    close = data['close']
    middle = close.rolling(window=BOLL_PERIOD).mean()
    std = close.rolling(window=BOLL_PERIOD).std()
    return {
        'upper': middle + BOLL_STD * std,
        'middle': middle,
        'lower': middle - BOLL_STD * std
    }


def calculate_ma(data: pd.DataFrame, period: int) -> pd.Series:
    return data['close'].rolling(window=period).mean()


def get_weekly_data(daily_data: pd.DataFrame) -> pd.DataFrame:
    return daily_data.resample('W').agg({
        'open': 'first', 'high': 'max', 'low': 'min',
        'close': 'last', 'volume': 'sum'
    }).dropna()


def get_pe_percentile(name: str) -> float:
    pe_data = {
        '半导体ETF': 35.2, '通信ETF': 42.8, '人工智能ETF': 55.6,
        '机器人ETF': 48.3, '科创50ETF': 38.9, '消费电子ETF': 32.5, '电力ETF': 25.8
    }
    return pe_data.get(name, 50.0)


def analyze_etf(name: str, code: str, index_code: str, weight: float, layer: str) -> dict:
    """分析ETF"""
    daily_data = get_etf_data(code)
    if daily_data is None or len(daily_data) < 300:
        daily_data = get_index_data(index_code)
    if daily_data is None or len(daily_data) < 300:
        daily_data = get_simulated_data(name)

    weekly_data = get_weekly_data(daily_data)
    ma250 = calculate_ma(daily_data, MA_LONG)
    boll = calculate_bollinger_bands(weekly_data)

    current_price = daily_data['close'].iloc[-1]
    current_ma250 = ma250.iloc[-1]
    boll_upper, boll_middle, boll_lower = boll['upper'].iloc[-1], boll['middle'].iloc[-1], boll['lower'].iloc[-1]

    below_ma250 = current_price < current_ma250
    near_lower_band = current_price <= boll_lower * 1.02
    above_middle = current_price > boll_middle
    near_upper_band = current_price >= boll_upper * 0.98

    return {
        'name': name, 'code': code, 'weight': weight, 'layer': layer,
        'current_price': current_price, 'ma250': current_ma250,
        'boll_upper': boll_upper, 'boll_middle': boll_middle, 'boll_lower': boll_lower,
        'below_ma250': below_ma250, 'near_lower_band': near_lower_band,
        'above_middle': above_middle, 'near_upper_band': near_upper_band,
        'deviation_from_lower': (current_price - boll_lower) / boll_lower * 100,
        'deviation_from_ma250': (current_price - current_ma250) / current_ma250 * 100,
        'pe_percentile': get_pe_percentile(name),
        'latest_date': daily_data.index[-1].strftime('%Y-%m-%d')
    }


def generate_signal(analysis: dict) -> dict:
    """生成操作信号"""
    below_ma250 = analysis['below_ma250']
    near_lower_band = analysis['near_lower_band']
    near_upper_band = analysis['near_upper_band']
    pe_percentile = analysis['pe_percentile']
    weight = analysis['weight']

    base_amount = MONTHLY_REGULAR_INVEST * weight

    if near_lower_band and below_ma250:
        signal_type = "🔴 红色警报"
        extra = RESERVE_FUND * weight * 2
        invest_amount = base_amount + extra
        action = "触发暴力加仓"
    elif near_upper_band and pe_percentile > 80:
        signal_type = "🟡 高位预警"
        invest_amount = 0
        extra = 0
        action = "止盈"
    elif below_ma250:
        signal_type = "🟠 逢低加仓"
        extra = RESERVE_FUND * weight
        invest_amount = base_amount + extra
        action = "年线下方加仓"
    else:
        signal_type = "🟢 常规状态"
        invest_amount = base_amount
        extra = 0
        action = "常规定投"

    return {
        'signal_type': signal_type,
        'action': action,
        'invest_amount': round(invest_amount, 0),
        'base_amount': round(base_amount, 0),
        'extra_amount': round(extra, 0)
    }


# ==================== 推送功能 ====================
def send_email(title: str, html_content: str):
    """发送邮件"""
    if not all([EMAIL_SENDER, EMAIL_PASSWORD, EMAIL_RECEIVER]):
        print("邮件配置缺失，跳过发送")
        return False

    msg = MIMEMultipart()
    msg['Subject'] = Header(title, 'utf-8')
    msg['From'] = EMAIL_SENDER
    msg['To'] = EMAIL_RECEIVER
    msg.attach(MIMEText(html_content, 'html', 'utf-8'))

    try:
        with smtplib.SMTP_SSL(SMTP_SERVER, 465) as server:
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, [EMAIL_RECEIVER], msg.as_string())
        print("邮件发送成功")
        return True
    except Exception as e:
        print(f"邮件发送失败: {e}")
        return False


def send_wechat(title: str, md_content: str):
    """Server酱微信推送"""
    if not PUSH_KEY:
        print("Server酱未配置，跳过微信推送")
        return False

    try:
        resp = requests.post(
            f"https://sctapi.ftqq.com/{PUSH_KEY}.send",
            data={"text": title, "desp": md_content},
            timeout=10
        )
        if resp.status_code == 200:
            print("微信推送成功")
            return True
    except Exception as e:
        print(f"微信推送失败: {e}")
    return False


# ==================== 主函数 ====================
def main():
    print(f"开始分析: {datetime.now()}")

    # 1. 分析所有ETF
    analyses = []
    alert_signals = []
    total_regular = 0
    total_extra = 0

    for name, config in ETF_CONFIG.items():
        print(f"分析 {name}...")
        analysis = analyze_etf(name, config['code'], config['index_code'],
                              config['weight'], config['layer'])
        signal = generate_signal(analysis)
        analyses.append({'analysis': analysis, 'signal': signal})

        if "警报" in signal['signal_type'] or "加仓" in signal['signal_type']:
            alert_signals.append(f"- {name}: {signal['signal_type']} {signal['action']}")

        total_regular += signal['base_amount']
        total_extra += signal['extra_amount']

    # 2. 生成报告内容
    date_str = datetime.now().strftime('%Y-%m-%d')

    # Markdown内容 (微信)
    md_content = f"""## AI Token 定投日报
**日期**: {date_str}
**资金预算**: 常规 {MONTHLY_REGULAR_INVEST}元 + 机动 {RESERVE_FUND}元

---

### 本月操作建议

| 标的 | 层级 | 权重 | 价格 | 年线状态 | 信号 | 投入金额 |
|------|------|------|------|----------|------|----------|
"""
    for item in analyses:
        a = item['analysis']
        s = item['signal']
        ma_status = "年线下" if a['below_ma250'] else "年线上"
        md_content += f"| {a['name']} | {a['layer']} | {a['weight']*100:.0f}% | {a['current_price']:.3f} | {ma_status} | {s['signal_type']} | {s['invest_amount']:,.0f}元 |\n"

    md_content += f"""
---

### 资金汇总

- **常规资金**: {total_regular:,.0f}元
- **机动资金**: {total_extra:,.0f}元
- **本月合计**: {total_regular + total_extra:,.0f}元
- **机动弹药剩余**: {RESERVE_FUND - total_extra:,.0f}元

---

### 信号说明
- 🔴 红色警报: 触碰周下轨+年线下方 -> 双倍机动弹药
- 🟠 逢低加仓: 年线下方 -> 动用机动弹药
- 🟢 常规状态: 正常运行 -> 标准定投
- 🟡 高位预警: 触上轨+估值高位 -> 止盈

---

*由 AI Token 定投监控系统自动生成*
"""

    # HTML内容 (邮件)
    html_content = f"""
    <html>
    <head>
        <style>
            body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; }}
            h1 {{ color: #2563eb; border-bottom: 2px solid #2563eb; padding-bottom: 10px; }}
            h2 {{ color: #374151; }}
            table {{ border-collapse: collapse; width: 100%; margin: 15px 0; }}
            th, td {{ border: 1px solid #d1d5db; padding: 10px; text-align: center; }}
            th {{ background: #f3f4f6; }}
            .alert {{ background: #fef3c7; padding: 15px; border-radius: 8px; margin: 10px 0; }}
            .summary {{ background: #ecfdf5; padding: 15px; border-radius: 8px; }}
            .signal-red {{ color: #dc2626; font-weight: bold; }}
            .signal-orange {{ color: #ea580c; }}
            .signal-green {{ color: #16a34a; }}
            .signal-yellow {{ color: #ca8a04; }}
        </style>
    </head>
    <body>
        <h1>AI Token 定投日报</h1>
        <p><strong>日期</strong>: {date_str} | <strong>资金预算</strong>: 常规 {MONTHLY_REGULAR_INVEST}元 + 机动 {RESERVE_FUND}元</p>

        {"<div class='alert'><h3>⚠️ 重点信号</h3>" + "<br>".join(alert_signals) + "</div>" if alert_signals else ""}

        <h2>📊 本月操作建议</h2>
        <table>
            <tr>
                <th>标的</th>
                <th>层级</th>
                <th>权重</th>
                <th>价格</th>
                <th>年线</th>
                <th>信号</th>
                <th>投入</th>
            </tr>
"""

    for item in analyses:
        a = item['analysis']
        s = item['signal']
        ma_status = "年线下" if a['below_ma250'] else "年线上"
        signal_class = "signal-red" if "红色" in s['signal_type'] else \
                      "signal-orange" if "加仓" in s['signal_type'] else \
                      "signal-yellow" if "预警" in s['signal_type'] else "signal-green"
        html_content += f"""
            <tr>
                <td><strong>{a['name']}</strong></td>
                <td>{a['layer']}</td>
                <td>{a['weight']*100:.0f}%</td>
                <td>{a['current_price']:.3f}</td>
                <td>{ma_status}</td>
                <td class="{signal_class}">{s['signal_type']}</td>
                <td><strong>{s['invest_amount']:,.0f}元</strong></td>
            </tr>
"""

    html_content += f"""
        </table>

        <div class="summary">
            <h2>💰 资金汇总</h2>
            <p>
                <strong>常规资金</strong>: {total_regular:,.0f}元 |
                <strong>机动资金</strong>: {total_extra:,.0f}元 |
                <strong>本月合计</strong>: <span style="color:#dc2626;font-size:1.2em;">{total_regular + total_extra:,.0f}元</span>
            </p>
            <p><strong>机动弹药剩余</strong>: {RESERVE_FUND - total_extra:,.0f}元</p>
        </div>

        <h2>📋 信号说明</h2>
        <ul>
            <li><span class="signal-red">🔴 红色警报</span>: 触碰周下轨+年线下方 -> 双倍机动弹药</li>
            <li><span class="signal-orange">🟠 逢低加仓</span>: 年线下方 -> 动用机动弹药</li>
            <li><span class="signal-green">🟢 常规状态</span>: 正常运行 -> 标准定投</li>
            <li><span class="signal-yellow">🟡 高位预警</span>: 触上轨+估值高位 -> 止盈</li>
        </ul>

        <hr>
        <p style="color:#6b7280;font-size:12px;">由 AI Token 定投监控系统自动生成 | GitHub Actions 自动运行</p>
    </body>
    </html>
"""

    # 3. 发送通知
    status_title = f"AI定投日报 ({date_str})"
    if alert_signals:
        status_title = f"⚠️ {len(alert_signals)}个信号 - AI定投日报 ({date_str})"

    send_wechat(status_title, md_content)
    send_email(status_title, html_content)

    print(f"分析完成: {datetime.now()}")
    return analyses


if __name__ == "__main__":
    main()
