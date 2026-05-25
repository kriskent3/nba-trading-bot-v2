import requests
import pandas as pd
import io

url = "https://www.sportsbookreviewsonline.com/scoresoddsarchives/nba-odds-2022-23/"
headers = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
}

response = requests.get(url, headers=headers, timeout=15)
if response.status_code == 200:
    try:
        dfs = pd.read_html(io.StringIO(response.text))
        print(f"Found {len(dfs)} tables.")
        if len(dfs) > 0:
            df = dfs[0]
            df.to_csv("sbr_2022_2023_raw.csv", index=False)
            print(f"Saved SBR data, total rows: {len(df)}")
            print(df.head())
    except Exception as e:
        print("Error parsing HTML:", e)
else:
    print("Failed to fetch page. Status code:", response.status_code)
