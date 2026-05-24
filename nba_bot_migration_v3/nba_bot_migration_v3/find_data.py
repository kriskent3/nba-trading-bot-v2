import os

def find_nba_data():
    search_root = r'C:\Users\krisk'
    target_exts = ['.csv', '.xlsx']
    must_have = 'nba'
    betting_keywords = ['odds', 'lines', 'vegas', 'closing']
    exclusions = ['atlas', 'forex', 'ghost', 'appdata', '.git', 'node_modules']
    
    print(f"--- STARTING TARGETED NBA SEARCH IN {search_root} ---")
    
    matches_found = 0
    try:
        for root, dirs, files in os.walk(search_root):
            # 1. Strict Exclusions: Skip any directory containing restricted words
            root_lower = root.lower()
            if any(ex in root_lower for ex in exclusions):
                # This ensures we don't even look inside these folders
                continue
                
            for file in files:
                file_lower = file.lower()
                
                # 2. File Type Restriction: .csv or .xlsx only
                if not any(file_lower.endswith(ext) for ext in target_exts):
                    continue
                
                # 3. The 'AND' Condition: Must contain 'nba' AND (odds/lines/vegas/closing)
                if must_have in file_lower:
                    if any(key in file_lower for key in betting_keywords):
                        full_path = os.path.join(root, file)
                        print(f"TARGET FOUND: {full_path}")
                        matches_found += 1
                        
    except KeyboardInterrupt:
        print("\nSearch stopped by user.")

    print(f"\n--- SEARCH COMPLETE ---")
    print(f"Total Targeted NBA Matches Found: {matches_found}")

if __name__ == "__main__":
    find_nba_data()
