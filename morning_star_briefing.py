import requests
import json
import datetime
import os
import re
import glob
import pytz

# --- CONFIGURATION ---
WEATHER_LAT = "36.15"  # Orlinda, TN approx
WEATHER_LON = "-84.18"
SCHEDULE_FILE = r"C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER\MASTER_INTELLIGENCE_REGISTRY\MEMORY\User_Preferences\PERSONAL_SCHEDULE.md"
LOG_FILE = r"C:\Users\krisk\AppData\Local\hermes\logs\gateway.log"
# ---------------------

def get_weather():
    try:
        url = f"https://api.open-meteo.com/v1/forecast?latitude={WEATHER_LAT}&longitude={WEATHER_LON}&current_weather=true&temperature_unit=fahrenheit&daily=weathercode&timezone=auto"
        response = requests.get(url, timeout=15)
        data = response.json()
        temp = data['current_weather']['temperature']
        windspeed = data['current_weather']['windspeed']
        code = data['daily']['weathercode'][0]
        weather_map = {
            0: "☀️ Sunny", 1: "🌤️ Partly Cloudy", 2: "⛅ Mostly Cloudy", 3: "☁️ Overcast",
            45: "🌫️ Foggy", 48: "🌫️ Depositing Rime Fog", 51: "🌦️ Light Drizzle",
            53: "🌦️ Moderate Drizzle", 55: "🌦️ Dense Drizzle", 61: "🌧️ Slight Rain",
            63: "🌧️ Moderate Rain", 65: "🌧️ Heavy Rain", 71: "❄️ Slight Snowfall",
            73: "❄️ Moderate Snowfall", 75: "❄️ Heavy Snowfall", 80: "🌧️ Rain Showers",
            81: "🌧️ Heavy Rain Showers", 95: "⛈️ Thunderstorm"
        }
        condition = weather_map.get(code, "☁️ Cloudy")
        return f"{condition} | {temp}°F, Wind: {windspeed} mph"
    except Exception as e:
        return f"Weather unavailable ({str(e)})"

def get_schedule():
    if not os.path.exists(SCHEDULE_FILE):
        return "No schedule found."
    try:
        with open(SCHEDULE_FILE, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        schedule_tasks = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith('- [ ]'):
                schedule_tasks.append(stripped)
        
        if not schedule_tasks:
            return "No upcoming events scheduled."
        
        return "\n".join(schedule_tasks)
    except Exception as e:
        return f"Error reading schedule: {str(e)}"

def get_operational_status():
    if not os.path.exists(LOG_FILE):
        return "No recent job activity detected in logs."
    try:
        with open(LOG_FILE, 'r', encoding='utf-8', errors='ignore') as f:
            recent_lines = f.readlines()[-100:]
        active_tasks = []
        for line in recent_lines:
            if any(word in line.lower() for word in ["finished", "completed", "success"]):
                active_tasks.append(line.strip())
        if not active_tasks:
            return "System operational. No recent task completions detected."
        return "\n".join(list(set(active_tasks[-5:])))
    except Exception as e:
        return f"Error parsing logs: {str(e)}"

def generate_report():
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    weather = get_weather()
    schedule = get_schedule()
    ops = get_operational_status()
    
    recap_text = "No recent intelligence entries found."
    ui_log_dir = os.path.join(os.path.dirname(__file__), 'ARCHITECTURE_CORE', 'UIR', 'Intelligence_Logs')
    BLACKLIST = ["NBA", "CONFLUENCE", "SNIPER"]
    
    if os.path.exists(ui_log_dir):
        logs = glob.glob(os.path.join(ui_log_dir, '*.md'))
        valid_logs = []
        for log_path in logs:
            filename = os.path.basename(log_path).upper()
            if any(word in filename for word in BLACKLIST): continue
            try:
                with open(log_path, 'r', encoding='utf-8') as f:
                    first_line = f.readline().upper()
                    if any(word in first_line for word in BLACKLIST): continue
                valid_logs.append(log_path)
            except: continue

        if valid_logs:
            latest_log = max(valid_logs, key=os.path.getmtime)
            with open(latest_log, 'r', encoding='utf-8') as f:
                all_lines = [l.strip() for l in f.readlines() if l.strip()]
            
            content_start_idx = 0
            if all_lines and all_lines[0] == "---":
                for i, line in enumerate(all_lines):
                    if i > 0 and line == "---":
                        content_start_idx = i + 1
                        break
            
            useful_lines = all_lines[content_start_idx:]
            if useful_lines:
                title = useful_lines[0]
                if title.startswith("# "): title = title[2:]
                
                date_str = ""
                if len(useful_lines) > 1 and ("(" in useful_lines[1] or "2026" in useful_lines[1]):
                    date_str = f"\n({useful_lines[1]})"
                
                summary_lines = []
                found_header = False
                for line in useful_lines:
                    # Check for key headers
                    line_upper = line.upper()
                    if any(h in line_upper for h in ["SUMMARY", "KEY ACHIEVEMENTS", "RECAP"]):
                        found_header = True
                        continue
                    
                    if found_header:
                        # If we hit another header, we stop collecting summary lines
                        if line.startswith("#"):
                            break
                        
                        # Collect lines that look like summary content
                        # (bullets, or long lines of text)
                        if line.startswith(("*", "-", "•")) or len(line) > 10:
                            summary_lines.append(line)
                
                if summary_lines:
                    recap_text = f"{title}{date_str}\n\n**Key Achievements:**\n" + "\n".join(summary_lines)
                else:
                    recap_text = f"{title}{date_str}"

    report = f"""
# 🌅 PROJECT MORNING STAR: Daily Intelligence Briefing
**Timestamp:** {now}

## 🧠 YESTERDAY'S INTELLIGENCE RECAP
{recap_text}

## 🚀 OPERATIONAL STATUS (Live Task Monitor)
{ops}

## 🌤️ ENVIRONMENTAL UPDATE (Orlinda, TN)
{weather}

## 📅 PERSONAL SCHEDULE & REMINDERS
{schedule}

---
*Automated via Project MORNING STAR*
"""
    return report

if __name__ == "__main__":
    print(generate_report())
