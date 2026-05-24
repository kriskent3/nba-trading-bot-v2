import os
import glob

def check_for_failures():
    output_dir = os.path.expanduser('~/AppData/Local/hermes/cron/output/')
    failed_jobs = []

    if not os.path.exists(output_dir):
        return failed_jobs

    # Look for all .md files in the output directory
    md_files = glob.glob(os.path.join(output_dir, '**/*.md'), recursive=True)

    for filepath in md_files:
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read()
                if "(FAILED)" in content:
                    failed_jobs.append(filepath)
        except Exception as e:
            print(f"Error reading {filepath}: {e}")

    return failed_jobs

if __name__ == "__main__":
    failures = check_for_failures()
    if failures:
        print("🚨 ALERT: JOB FAILURE DETECTED 🚨")
        print(f"Found {len(failures)} failed job logs:")
        for f in failures:
            print(f" - {f}")
    else:
        # For a cron job, we want it to be SILENT if everything is fine
        # so it doesn't spam the user.
        print("[SILENT]")
