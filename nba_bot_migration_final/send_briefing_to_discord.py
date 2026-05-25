import requests
import os

webhook_url = "https://discord.com/api/webhooks/1497582064525115545/pjY48v2o1aFybJXwrdAhmElJm0kJqcwfDBlO-zW21nqM8fjwQPjesn3-ZE16OpGG0zmj"
briefing_path = r'C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER\briefing_output.txt'

if os.path.exists(briefing_path):
    with open(briefing_path, 'r', encoding='utf-8') as f:
        message = f.read()
    
    response = requests.post(webhook_url, json={"content": message}, timeout=15)
    print(f"Status Code: {response.status_code}")
    print(f"Response: {response.text}")
else:
    print(f"Briefing file not found: {briefing_path}")
