# Universal Intelligence Protocol (UIP) v1.0 Overview

## 🎯 Purpose
The UIP v1.0 establishes a standardized framework for communication, documentation, and agent-based task execution within the NBA Bot architecture. By centralizing knowledge in the Universal Intelligence Repository (UIR), the ecosystem ensures that all agents maintain a shared state of truth.

## 🤝 Agent Roles
- **Promy (Project Manager):** Oversees orchestration, task delegation, and progress tracking. Ensures alignment with the high-level roadmap.
- **Hef (Heuristic Engine):** Focused on technical implementation, analysis, and data processing. Provides the logical foundation for agents.
- **Thoth (Intelligence Synthesizer):** Manages the UIR, codifying learnings into patterns, strategies, and root cause analyses to inform future operations.

## 🧠 UIR Interaction
The UIR acts as the "brain" of the ecosystem. Agents read from and write to the UIR to share intelligence. 
1. **Creation:** When an agent completes a task, they generate a raw work log.
2. **Synthesis:** The `thoth_synthesizer.py` tool transforms these logs into standardized documentation (patterns, strategies, etc.).
3. **Consumption:** Agents query the UIR before initiating new tasks to leverage existing knowledge, preventing redundant work and errors.

## 🚀 Standardization
Every entry follows the mandated template to ensure readability and automated indexing. This overview serves as the master index for all architecture-related patterns and protocols.
