# ABPR: Agent-Based Program Repair with Neuro-Symbolic APD

## Our paper has been accepted at NeurIPS 2026 (Poster)! 🎉

**Paper link:** https://arxiv.org/abs/2603.20334

ABPR is a neuro-symbolic framework that combines Large Language Models (LLMs) with Algorithmic Program Debugging (APD) for automated iterative program repair on ARC-AGI tasks.

## Key Features

- **Neuro-Symbolic APD Integration**: Uses declarative debugging to generate proof trees, enabling LLMs to apply APD methodology for systematic bug localization
- **Multi-Expert System**: Parallel execution of multiple LLM agents with diverse random seeds for robust solution generation
- **Iterative Debugging Loop**: Automated fix-validate-refine cycle guided by execution traces

## Directory Structure

```
ABPR_attachment/
├── data/                       # ARC task data (sample tasks)
│   ├── 3e6067c3.json
│   └── 1818057f.json
├── abpr/                       # Core framework
│   ├── bk.pl                       # Background knowledge library for grid operations
│   ├── debugger.pl                 # Declarative debugger with proof tree generation
│   ├── agent.py                    # Multi-expert orchestrator
│   ├── expert.py                   # Single expert agent with APD-guided debugging
│   ├── prompts.py                  # Prompt templates with APD instructions
│   └── validate.py                 # Prolog validator with trace capture
├── nesy_apd_demo/              # Standalone Nesy-APD demonstration
│   ├── README.md                   # Demo instructions
│   ├── run_demo.py                 # Demo script
│   ├── solver_buggy.pl             # Buggy solver for demonstration
│   ├── solver_correct.pl           # Reference correct solver
│   └── task.json                   # Demo task data
└── experiment_results/             # Sample experiment logs
    ├── 3e6067c3.json
    └── 1818057f.json
```

## How It Works

1. **Initial Generation**: LLM generates Prolog solver code based on input-output examples
2. **Validation with Tracing**: Declarative debugger executes code and builds proof tree
3. **APD-Guided Analysis**: LLM analyzes proof tree using APD rules:
   - If a node's output is CORRECT → skip its subtree
   - If a node's output is INCORRECT → examine children
   - Bug location: output incorrect, but all children correct
4. **Iterative Refinement**: LLM fixes identified bugs and repeats until solved

## Requirements

- Python 3.10+
- SWI-Prolog 8.0+
- cloudscraper (for API calls)

## Quick Start

```bash
# Run APD demonstration
cd nesy_apd_demo
python run_demo.py
```
