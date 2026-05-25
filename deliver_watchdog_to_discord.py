import subprocess
import requests

webhook_url = "https://discord.com/api/webhooks/1497582064525115545/pjY48v2o1aFybJXwrdAhmElJm0kJqcwfDBlO-zW21nqM8fjwQPjesn3-ZE16OpGG0zmj"

def run_watchdog():
    result = subprocess.run(['python', '/c/Users/krisk/Desktop/NBA_BOT_FINAL/NBA_BOT_FOR_TRANSFER/watchdog_monitor.py'], 
                            capture_output=True, text=True)
    return result.stdout.strip()

def send_to_discord(text):
    if text == "[SILENT]":
        message = "✅ **Watchdog Monitor:** All jobs are running smoothly. No failures detected."
    else:
        message = f"🚨 **Watchdog Monitor ALERT:**\n{text}"
    
    response = requests.post(webhook_url, json={"content": message}, timeout=15)
    return response.status_code, response.text

if __name__ == "__main__":
    output = run_watchdog()
    status, resp_text = send_to_discord(output)
    print(f"Discord Status: {status}")
    print(f"Discord Response: {resp_text}")
