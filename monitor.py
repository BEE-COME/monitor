import ssl
ssl._create_default_https_context = ssl._create_unverified_context
import akshare as ak

import pandas as pd
import requests
from datetime import datetime
import os
# ================= 配置区域 =================

# 1. 您的持仓配置 (请填入您实际买入的“份额”，不是金额)
# 注意：现金/余额宝通常视为净值永远为 1
PORTFOLIO = {
    "A500_Stock":   {"code": "022424", "shares": 12500, "name": "广发A500联接A", "type": "fund"},
    "Long_Bond":    {"code": "018285", "shares": 12500, "name": "鹏扬30年国债A", "type": "fund"},
    "Gold":         {"code": "000216", "shares": 12500, "name": "华安黄金联接A", "type": "fund"},
    "Cash":         {"code": "CASH",   "shares": 25000, "name": "余额宝/现金",   "type": "cash"}
}

# 2. 阈值设置
UPPER_LIMIT = 0.30  # 30% 提醒卖出
LOWER_LIMIT = 0.20  # 20% 提醒买入 (可选)

# 3. 推送配置 (这里以 Server酱 为例，也可以换成钉钉机器人)
# Server酱官网: https://sct.ftqq.com/
# PUSH_KEY = "您的_SERVER酱_KEY" 
PUSH_KEY = os.environ.get("PUSH_KEY")
# ================= 核心逻辑 =================

def get_fund_nav(fund_code):
    """获取基金最新净值"""
    try:
        # 使用 akshare 获取开放式基金实时数据
        df = ak.fund_open_fund_info_em(fund=fund_code, indicator="单位净值走势")
        # 获取最新一天的净值
        latest_nav = float(df.iloc[-1]['单位净值'])
        latest_date = df.iloc[-1]['净值日期']
        return latest_nav, latest_date
    except Exception as e:
        print(f"获取 {fund_code} 失败: {e}")
        return None, None

def send_push(title, content):
    """发送推送消息"""
    url = f"https://sctapi.ftqq.com/{PUSH_KEY}.send"
    data = {"text": title, "desp": content}
    requests.post(url, data=data)

def main():
    total_asset_value = 0
    current_status = {}
    
    print(f"开始巡检: {datetime.now()}")

    # 1. 获取数据并计算各项市值
    for key, item in PORTFOLIO.items():
        if item['type'] == 'cash':
            nav = 1.0
            date = datetime.now().strftime("%Y-%m-%d")
        else:
            nav, date = get_fund_nav(item['code'])
            if nav is None: continue
        
        market_value = nav * item['shares']
        PORTFOLIO[key]['current_value'] = market_value
        PORTFOLIO[key]['nav'] = nav
        PORTFOLIO[key]['date'] = date
        total_asset_value += market_value

    # 2. 计算占比并检查报警
    alert_messages = []
    summary_text = f"当前总资产: {total_asset_value:.2f} 元\n\n"

    for key, item in PORTFOLIO.items():
        ratio = item['current_value'] / total_asset_value
        ratio_percent = ratio * 100
        
        # 记录状态
        line = f"[{item['name']}] 市值:{item['current_value']:.0f} | 占比:{ratio_percent:.2f}%"
        print(line)
        summary_text += line + "\n"

        # 检查阈值
        if ratio > UPPER_LIMIT:
            alert_messages.append(f"⚠️【卖出警告】{item['name']} 占比已达 {ratio_percent:.2f}%，超过30%！请考虑再平衡。")
        elif ratio < LOWER_LIMIT:
            alert_messages.append(f"🔵【抄底提示】{item['name']} 占比仅为 {ratio_percent:.2f}%，低于20%！")

    # 3. 只有触发阈值时才推送 (或者每周五强制推送一次月报)
    if alert_messages:
        final_push_text = "\n".join(alert_messages) + "\n\n" + "-"*20 + "\n" + summary_text
        print("触发报警，正在推送...")
        send_push("投资组合偏离预警", final_push_text)
    else:
        print("一切正常，无需打扰。")

if __name__ == "__main__":
    main()
