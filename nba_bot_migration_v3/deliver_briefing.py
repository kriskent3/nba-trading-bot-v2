import subprocess
import requests
import sys

WEBHOOK_URL = "https://discord.com/api/webhooks/1497582064525115545/pjY48v2o1aFybJXwrdAhmElJm0kJqcwfDBlO-zW21nqM8fjwQPjesn3-ZE16OpGG0zmj"
BRIEFING_SCRIPT = r"C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER\morning_star_briefing.py"

def main():
    try:
        print(f"Running briefing script: {BRIEFING_SCRIPT}")
        result = subprocess.run(['python', BRIEFING_SCRIPT], capture_output=True, text=True, check=True)
        briefing_output = result.stdout.strip()
        
        if not briefing_output:
            print("Error: Briefing output is empty.")
            sys.exit(1)
            
        print("Briefing generated successfully. Sending to Discord...")
        
        response = requests.post(WEBHOOK_URL, json={"content": briefing_output}, timeout=15)
        
        if response.status_code == 204 or response.status_code == 200:
            print("Successfully delivered to Discord.")
        else:
            print(f"Failed to deliver to Discord. Status Code: {response.status_code}")
            print(f"Response: {response.text}")
            sys.exit(1)
            
    except subprocess.CalledProcessError as e:
        print(f"Error running briefing script: {e}")
        print(f"Stderr: {e.stderr}")
        sys.exit(1)
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
