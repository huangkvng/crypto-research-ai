import json
import os
import re
import sys
from datetime import datetime

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils import load_yaml, resolve_path

def parse_markdown_report(md_content):
    # Basic regex parsing for the dashboard
    report = {
        "metrics": {
            "btc": {"price": "n/a", "change_24h": "n/a"},
            "eth": {"price": "n/a", "change_24h": "n/a"},
            "dominance": "n/a",
            "dominance_change": "n/a",
            "tvl": "n/a",
            "tvl_change": "n/a"
        },
        "main_thesis": "",
        "scenarios": [],
        "risks": [],
        "actions": [],
        "date": ""
    }

    # Extract Date
    date_match = re.search(r"## Crypto Market Report \((.*?)\)", md_content)
    if date_match:
        report["date"] = date_match.group(1)

    # Extract Metrics
    btc_match = re.search(r"- BTC: (.*?) \((.*?) 24h", md_content)
    if btc_match:
        report["metrics"]["btc"]["price"] = btc_match.group(1)
        report["metrics"]["btc"]["change_24h"] = btc_match.group(2)

    eth_match = re.search(r"- ETH: (.*?) \((.*?) 24h", md_content)
    if eth_match:
        report["metrics"]["eth"]["price"] = eth_match.group(1)
        report["metrics"]["eth"]["change_24h"] = eth_match.group(2)

    dom_match = re.search(r"- BTC Dominance: (.*?) \(Δ (.*?) vs yesterday\)", md_content)
    if dom_match:
        report["metrics"]["dominance"] = dom_match.group(1)
        report["metrics"]["dominance_change"] = dom_match.group(2)

    tvl_match = re.search(r"- DeFi TVL \(Top-11\): (.*?) \(Δ (.*?) vs yesterday\)", md_content)
    # Flexible match for TVL (Top-15) as well
    if not tvl_match:
        tvl_match = re.search(r"- DeFi TVL \(Top-15\): (.*?) \(Δ (.*?) vs yesterday\)", md_content)
    if tvl_match:
        report["metrics"]["tvl"] = tvl_match.group(1)
        report["metrics"]["tvl_change"] = tvl_match.group(2)

    # Extract Thesis
    thesis_match = re.search(r"## 2\) Main Thesis\n(.*?)\n\n", md_content, re.S)
    if thesis_match:
        report["main_thesis"] = thesis_match.group(1).strip()

    # Extract Scenarios
    scenario_section = re.search(r"## 4\) Scenarios 1/2/3.*?\n(.*?)\n## 5\)", md_content, re.S)
    if scenario_section:
        lines = scenario_section.group(1).strip().split('\n')
        for line in lines:
            if line.startswith('- Scenario:'):
                s_type = "Neutral"
                if "Bullish" in line: s_type = "Bullish"
                elif "Bearish" in line: s_type = "Bearish"
                
                # Simple extraction
                because_match = re.search(r"Because: (.*?)(?=Short-term impact:|$)", line)
                trigger_match = re.search(r"Trigger: (.*?)(?=Confirm:|$)", line)
                confirm_match = re.search(r"Confirm: (.*)", line)
                
                report["scenarios"].append({
                    "type": s_type,
                    "scenario": line.split('Because:')[0].replace('- Scenario:', '').strip(),
                    "because": because_match.group(1).strip() if because_match else "",
                    "trigger": trigger_match.group(1).strip() if trigger_match else "",
                    "confirm": confirm_match.group(1).strip() if confirm_match else ""
                })

    # Extract Risks
    risk_section = re.search(r"## 6\) Key Risks\n(.*?)\n\n## 7\)", md_content, re.S)
    if risk_section:
        report["risks"] = [l.strip('- ').strip() for l in risk_section.group(1).strip().split('\n') if l.strip()]

    # Extract Actions
    action_section = re.search(r"## 7\) Priority Actions.*?\n(.*?)\n\n---", md_content, re.S)
    if action_section:
        report["actions"] = [l.strip('- ').strip() for l in action_section.group(1).strip().split('\n') if l.strip()]

    return report

def main():
    settings = load_yaml(resolve_path("config/settings.yaml"))
    app_cfg = settings["app"]
    output_dir = resolve_path(app_cfg["output_dir"])
    
    # Find latest report
    files = [f for f in os.listdir(output_dir) if f.startswith("report_") and f.endswith(".md")]
    if not files:
        print("No reports found")
        return
    
    latest_file = sorted(files)[-1]
    with open(os.path.join(output_dir, latest_file), "r", encoding="utf-8") as f:
        md_content = f.read()
    
    report_data = parse_markdown_report(md_content)
    
    # Save to dashboard public folder
    target_path = resolve_path("dashboard/public/latest_report.json")
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    with open(target_path, "w", encoding="utf-8") as f:
        json.dump(report_data, f, indent=2)
    
    print(f"Synced {latest_file} to dashboard")

if __name__ == "__main__":
    main()
