import json
import os

def migrate_memory(input_file=r"c:\Users\krisk\trade_memory.json", output_file=r"c:\Users\krisk\OneDrive\Desktop\ULTIMATE_NBA_BOT_DEPLOYMENT\trade_memory.json"):
    if not os.path.exists(input_file):
        print(f"Error: {input_file} not found.")
        return

    print(f"Loading {input_file}...")
    with open(input_file, 'r') as f:
        old_memory = json.load(f)

    new_memory = {}
    total_migrated = 0

    for date_key, tickers in old_memory.items():
        if not isinstance(tickers, list): continue
        for ticker in tickers:
            parts = ticker.split('-')
            if len(parts) >= 2:
                event_id = parts[1]
                if event_id not in new_memory: new_memory[event_id] = []
                if ticker not in new_memory[event_id]:
                    new_memory[event_id].append(ticker)
                    total_migrated += 1

    with open(output_file, 'w') as f:
        json.dump(new_memory, f, indent=4)
    
    print(f"Migration complete. Saved {total_migrated} trades to {output_file}")

if __name__ == "__main__":
    migrate_memory()
