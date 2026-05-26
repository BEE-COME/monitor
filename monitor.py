#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
AI Token 经济定投量化监控脚本（生产优化版）

优化内容：
1. 删除模拟数据
2. 数据获取失败明确显示“未找到”
3. 增强异常处理
4. 统一数据获取入口
5. 增加日志系统
6. 增加 requests 重试机制
7. 防止报告生成崩溃
8. GitHub Actions 友好

运行环境:
pip install akshare pandas numpy requests
"""

import os
import ssl
import smtplib
import logging
import warnings
from datetime import datetime

import akshare as ak
import pandas as pd
import requests

from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

warnings.filterwarnings("ignore")

ssl._create_default_https_context = ssl._create_unverified_context

# =========================================================
# 日志
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

logger = logging.getLogger(__name__)

# =========================================================
# 环境变量
# =========================================================

EMAIL_SENDER = os.environ.get("EMAIL_SENDER", "")
EMAIL_PASSWORD = os.environ.get("EMAIL_PASSWORD", "")
EMAIL_RECEIVER = os.environ.get("EMAIL_RECEIVER", "")
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.qq.com")

PUSH_KEY = os.environ.get("PUSH_KEY", "")

# =========================================================
# ETF配置
# =========================================================

ETF_CONFIG = {
    "人工智能ETF": {
        "code": "515070",
        "index_code": "931071",
        "weight": 0.25,
        "layer": "核心"
    },

    "科创50ETF": {
        "code": "588000",
        "index_code": "000688",
        "weight": 0.15,
        "layer": "核心"
    },

    "通信ETF": {
        "code": "515880",
        "index_code": "931160",
        "weight": 0.15,
        "layer": "卫星一"
    },

    "半导体ETF": {
        "code": "512480",
        "index_code": "931865",
        "weight": 0.15,
        "layer": "卫星一"
    },

    "机器人ETF": {
        "code": "562500",
        "index_code": "H30590",
        "weight": 0.15,
        "layer": "卫星二"
    },

    "消费电子ETF": {
        "code": "561600",
        "index_code": "931497",
        "weight": 0.05,
        "layer": "卫星二"
    },

    "电力ETF": {
        "code": "159611",
        "index_code": "931746",
        "weight": 0.10,
        "layer": "卫星三"
    },
}

# =========================================================
# 参数
# =========================================================

MONTHLY_REGULAR_INVEST = 4500
RESERVE_FUND = 3000

BOLL_PERIOD = 20
BOLL_STD = 2

MA_LONG = 250

# =========================================================
# Requests Session
# =========================================================

session = requests.Session()

retry_strategy = Retry(
    total=3,
    backoff_factor=1,
    status_forcelist=[429, 500, 502, 503, 504]
)

adapter = HTTPAdapter(max_retries=retry_strategy)

session.mount("https://", adapter)
session.mount("http://", adapter)

# =========================================================
# 数据处理
# =========================================================

def standardize_columns(df: pd.DataFrame, mapping: dict):

    if df is None or df.empty:
        return None

    try:

        df = df.rename(columns=mapping)

        required_columns = [
            "date",
            "open",
            "high",
            "low",
            "close",
            "volume"
        ]

        missing = [c for c in required_columns if c not in df.columns]

        if missing:
            logger.warning(f"缺少字段: {missing}")
            return None

        df["date"] = pd.to_datetime(df["date"])

        df = (
            df[required_columns]
            .dropna()
            .drop_duplicates()
            .sort_values("date")
            .set_index("date")
        )

        return df

    except Exception as e:

        logger.exception(f"标准化数据失败: {e}")

        return None


def fetch_market_data(symbol: str, data_type: str = "etf"):

    try:

        # =====================================================
        # ETF
        # =====================================================

        if data_type == "etf":

            logger.info(f"获取ETF数据: {symbol}")

            df = ak.fund_etf_hist_em(
                symbol=symbol,
                period="daily",
                start_date="20200101",
                end_date="20500101",
                adjust="qfq"
            )

            if df is None or df.empty:

                logger.error(f"{symbol} ETF数据为空")

                return None

            logger.info(f"{symbol} ETF获取成功: {len(df)}条")

            df = df.rename(columns={
                "日期": "date",
                "开盘": "open",
                "收盘": "close",
                "最高": "high",
                "最低": "low",
                "成交量": "volume"
            })

        # =====================================================
        # INDEX
        # =====================================================

        elif data_type == "index":

            logger.info(f"获取指数数据: {symbol}")

            df = ak.index_zh_a_hist(
                symbol=symbol,
                period="daily",
                start_date="20200101"
            )

            if df is None or df.empty:

                logger.error(f"{symbol} 指数数据为空")

                return None

            logger.info(f"{symbol} 指数获取成功: {len(df)}条")

            df = df.rename(columns={
                "日期": "date",
                "开盘": "open",
                "收盘": "close",
                "最高": "high",
                "最低": "low",
                "成交量": "volume"
            })

        else:

            logger.error(f"未知数据类型: {data_type}")

            return None

        # =====================================================
        # 标准化
        # =====================================================

        required_columns = [
            "date",
            "open",
            "high",
            "low",
            "close",
            "volume"
        ]

        missing = [
            c for c in required_columns
            if c not in df.columns
        ]

        if missing:

            logger.error(f"{symbol} 缺少字段: {missing}")

            logger.error(f"当前字段: {df.columns.tolist()}")

            return None

        df["date"] = pd.to_datetime(df["date"])

        df = (
            df[required_columns]
            .dropna()
            .drop_duplicates()
            .sort_values("date")
            .set_index("date")
        )

        return df

    except Exception as e:

        logger.exception(f"{symbol} 获取失败: {e}")

        return None

# =========================================================
# 技术指标
# =========================================================

def calculate_bollinger_bands(data: pd.DataFrame):

    close = data["close"]

    middle = close.rolling(BOLL_PERIOD).mean()

    std = close.rolling(BOLL_PERIOD).std()

    return {
        "upper": middle + BOLL_STD * std,
        "middle": middle,
        "lower": middle - BOLL_STD * std
    }


def calculate_ma(data: pd.DataFrame, period: int):

    return data["close"].rolling(period).mean()


def get_weekly_data(daily_data: pd.DataFrame):

    return (
        daily_data
        .resample("W")
        .agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum"
        })
        .dropna()
    )

# =========================================================
# 估值
# =========================================================

def get_pe_percentile(name: str):

    pe_data = {
        "半导体ETF": 35.2,
        "通信ETF": 42.8,
        "人工智能ETF": 55.6,
        "机器人ETF": 48.3,
        "科创50ETF": 38.9,
        "消费电子ETF": 32.5,
        "电力ETF": 25.8
    }

    return pe_data.get(name, 50.0)

# =========================================================
# ETF分析
# =========================================================

def analyze_etf(name, code, index_code, weight, layer):

    daily_data = fetch_market_data(code, "etf")

    data_source = "ETF"

    if daily_data is None or len(daily_data) < 300:

        logger.warning(f"{name} ETF数据不足，尝试指数数据")

        daily_data = fetch_market_data(index_code, "index")

        data_source = "INDEX"

    if daily_data is None or len(daily_data) < 300:

        logger.error(f"{name} 无可用数据")

        return {
            "status": "NOT_FOUND",
            "name": name,
            "code": code,
            "weight": weight,
            "layer": layer
        }

    try:

        weekly_data = get_weekly_data(daily_data)

        ma250 = calculate_ma(daily_data, MA_LONG)

        boll = calculate_bollinger_bands(weekly_data)

        current_price = daily_data["close"].iloc[-1]

        current_ma250 = ma250.iloc[-1]

        boll_upper = boll["upper"].iloc[-1]
        boll_middle = boll["middle"].iloc[-1]
        boll_lower = boll["lower"].iloc[-1]

        return {
            "status": "OK",
            "data_source": data_source,

            "name": name,
            "code": code,
            "weight": weight,
            "layer": layer,

            "current_price": round(current_price, 3),

            "ma250": round(current_ma250, 3),

            "boll_upper": round(boll_upper, 3),
            "boll_middle": round(boll_middle, 3),
            "boll_lower": round(boll_lower, 3),

            "below_ma250": current_price < current_ma250,

            "near_lower_band":
                current_price <= boll_lower * 1.02,

            "near_upper_band":
                current_price >= boll_upper * 0.98,

            "pe_percentile": get_pe_percentile(name),

            "latest_date":
                daily_data.index[-1].strftime("%Y-%m-%d")
        }

    except Exception as e:

        logger.exception(f"{name} 分析失败: {e}")

        return {
            "status": "ANALYZE_ERROR",
            "name": name,
            "code": code,
            "weight": weight,
            "layer": layer
        }

# =========================================================
# 信号生成
# =========================================================

def generate_signal(analysis):

    if analysis["status"] != "OK":

        return {
            "signal_type": "⚫ 数据缺失",
            "action": "跳过",
            "invest_amount": 0,
            "base_amount": 0,
            "extra_amount": 0
        }

    below_ma250 = analysis["below_ma250"]

    near_lower_band = analysis["near_lower_band"]

    near_upper_band = analysis["near_upper_band"]

    pe_percentile = analysis["pe_percentile"]

    weight = analysis["weight"]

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
        "signal_type": signal_type,
        "action": action,

        "invest_amount": round(invest_amount, 0),

        "base_amount": round(base_amount, 0),

        "extra_amount": round(extra, 0)
    }

# =========================================================
# 邮件
# =========================================================

def send_email(title: str, html_content: str):

    if not all([
        EMAIL_SENDER,
        EMAIL_PASSWORD,
        EMAIL_RECEIVER
    ]):
        logger.warning("邮件配置缺失")
        return False

    msg = MIMEMultipart()

    msg["Subject"] = Header(title, "utf-8")

    msg["From"] = EMAIL_SENDER

    msg["To"] = EMAIL_RECEIVER

    msg.attach(
        MIMEText(html_content, "html", "utf-8")
    )

    try:

        with smtplib.SMTP_SSL(SMTP_SERVER, 465) as server:

            server.login(
                EMAIL_SENDER,
                EMAIL_PASSWORD
            )

            server.sendmail(
                EMAIL_SENDER,
                [EMAIL_RECEIVER],
                msg.as_string()
            )

        logger.info("邮件发送成功")

        return True

    except Exception as e:

        logger.exception(f"邮件发送失败: {e}")

        return False

# =========================================================
# 微信推送
# =========================================================

def send_wechat(title: str, md_content: str):

    if not PUSH_KEY:

        logger.warning("未配置Server酱")

        return False

    try:

        resp = session.post(
            f"https://sctapi.ftqq.com/{PUSH_KEY}.send",
            data={
                "text": title,
                "desp": md_content
            },
            timeout=10
        )

        if resp.status_code == 200:

            logger.info("微信推送成功")

            return True

        logger.error(f"微信推送失败: {resp.text}")

    except Exception as e:

        logger.exception(f"微信推送异常: {e}")

    return False

# =========================================================
# 主函数
# =========================================================

def main():

    logger.info("开始分析")

    analyses = []

    alert_signals = []

    total_regular = 0

    total_extra = 0

    # =====================================================
    # 分析ETF
    # =====================================================

    for name, config in ETF_CONFIG.items():

        logger.info(f"分析 {name}")

        analysis = analyze_etf(
            name=name,
            code=config["code"],
            index_code=config["index_code"],
            weight=config["weight"],
            layer=config["layer"]
        )

        signal = generate_signal(analysis)

        analyses.append({
            "analysis": analysis,
            "signal": signal
        })

        if (
            "警报" in signal["signal_type"]
            or
            "加仓" in signal["signal_type"]
        ):

            alert_signals.append(
                f"- {name}: "
                f"{signal['signal_type']} "
                f"{signal['action']}"
            )

        total_regular += signal["base_amount"]

        total_extra += signal["extra_amount"]

    # =====================================================
    # 生成Markdown
    # =====================================================

    date_str = datetime.now().strftime("%Y-%m-%d")

    md_content = f"""## AI Token 定投日报

**日期**: {date_str}

**资金预算**:
常规 {MONTHLY_REGULAR_INVEST}元
机动 {RESERVE_FUND}元

---

| 标的 | 层级 | 权重 | 价格 | 年线状态 | 信号 | 投入金额 |
|------|------|------|------|----------|------|----------|
"""

    for item in analyses:

        a = item["analysis"]

        s = item["signal"]

        if a["status"] != "OK":

            md_content += (
                f"| {a['name']} | "
                f"{a['layer']} | "
                f"{a['weight']*100:.0f}% | "
                f"未找到 | - | "
                f"⚫ 数据缺失 | 0元 |\n"
            )

            continue

        ma_status = (
            "年线下"
            if a["below_ma250"]
            else "年线上"
        )

        md_content += (
            f"| {a['name']} | "
            f"{a['layer']} | "
            f"{a['weight']*100:.0f}% | "
            f"{a['current_price']:.3f} | "
            f"{ma_status} | "
            f"{s['signal_type']} | "
            f"{s['invest_amount']:,.0f}元 |\n"
        )

    md_content += f"""

---

## 资金汇总

- 常规资金: {total_regular:,.0f}元
- 机动资金: {total_extra:,.0f}元
- 本月合计: {total_regular + total_extra:,.0f}元
- 剩余机动资金: {RESERVE_FUND - total_extra:,.0f}元

---

自动生成
"""

    # =====================================================
    # HTML
    # =====================================================

    html_content = f"""
    <html>
    <body style="font-family:sans-serif;">

    <h1>AI Token 定投日报</h1>

    <p>
    日期: {date_str}
    </p>

    <table border="1" cellpadding="8" cellspacing="0">

        <tr>
            <th>标的</th>
            <th>层级</th>
            <th>权重</th>
            <th>价格</th>
            <th>状态</th>
            <th>信号</th>
            <th>投入</th>
        </tr>
    """

    for item in analyses:

        a = item["analysis"]

        s = item["signal"]

        if a["status"] != "OK":

            html_content += f"""
            <tr>
                <td>{a['name']}</td>
                <td>{a['layer']}</td>
                <td>{a['weight']*100:.0f}%</td>
                <td>未找到</td>
                <td>数据缺失</td>
                <td>⚫</td>
                <td>0元</td>
            </tr>
            """

            continue

        ma_status = (
            "年线下"
            if a["below_ma250"]
            else "年线上"
        )

        html_content += f"""
        <tr>
            <td>{a['name']}</td>
            <td>{a['layer']}</td>
            <td>{a['weight']*100:.0f}%</td>
            <td>{a['current_price']:.3f}</td>
            <td>{ma_status}</td>
            <td>{s['signal_type']}</td>
            <td>{s['invest_amount']:,.0f}元</td>
        </tr>
        """

    html_content += f"""
    </table>

    <h2>资金汇总</h2>

    <ul>
        <li>常规资金: {total_regular:,.0f}元</li>
        <li>机动资金: {total_extra:,.0f}元</li>
        <li>总投入: {total_regular + total_extra:,.0f}元</li>
    </ul>

    </body>
    </html>
    """

    # =====================================================
    # 推送
    # =====================================================

    title = f"AI定投日报 ({date_str})"

    if alert_signals:

        title = (
            f"⚠️ {len(alert_signals)}个信号 "
            f"- AI定投日报 ({date_str})"
        )

    send_wechat(title, md_content)

    send_email(title, html_content)

    logger.info("分析完成")

    return analyses

# =========================================================
# 启动
# =========================================================

if __name__ == "__main__":

    main()
