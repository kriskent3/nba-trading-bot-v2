---
type: pattern
salience: 9
tags: [#automation, #intelligence-sync, #thoth]
timestamp_utc: 2026-05-13T19:20:00Z
status: verified
source_agent: Thoth
---

# Thoth Synthesizer

> [!INFO] **Summary**
> The thoth_synthesizer.py tool automates the process of converting raw work logs into formal Universal Intelligence Repository (UIR) patterns, ensuring consistent documentation across the project.

## 🔍 Deep Dive
The synthesizer is a utility designed to enforce the Universal Intelligence Protocol (UIP) standards. It parses a structured work log (containing Title, Type, Salience, Tags, Summary, Deep Dive, and Implementation) and maps it to the standard UIR template. This reduces manual overhead for agents (Promy, Hef, Thoth) when recording their contributions. It automatically timestamps, categorizes, and saves the resulting file into the appropriate UIR directory.

## 🛠️ Implementation / Action
To use the synthesizer, run the following command in the terminal, pointing it to your raw work log file:
```bash
python thoth_synthesizer.py <path_to_work_log>
```
The script will then parse the content, apply the template, and save the final entry to the UIR storage structure.

## 🔗 Related Context
- [[UIP_FRAMEWORK_OVERVIEW.md]]
