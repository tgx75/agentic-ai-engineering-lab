
# Agentic AI Engineering Lab

A hands-on engineering laboratory exploring the core mechanisms of LLM-powered agents through modular, reproducible experiments.

## Overview

This project investigates how Large Language Models (LLMs) can interact with external tools, plan multi-step tasks, manage execution states, retrieve external knowledge, and complete tasks through structured workflows.

Rather than building a single chatbot, this repository focuses on understanding and implementing the fundamental engineering components behind reliable AI agents.

## Learning Objectives

- Structured Outputs and Schema Validation
- LLM Tool / Function Calling
- Planning and Multi-step Execution
- State Management and Memory
- Retrieval-Augmented Generation (RAG)
- Workflow Orchestration and Multi-Agent Systems
- Agent Evaluation and Reliability Testing

## Experiments

| ID | Experiment | Key Topics | Status |
|---|---|---|---|
| E1 | Basic Tool Calling | Function Calling, Pydantic, Tool Execution | Planned |
| E2 | Planning & Execution | Task Planning, Execution Engine | Planned |
| E3 | State & Memory | Session State, Persistent Memory | Planned |
| E4 | Retrieval-Augmented Generation | Embeddings, Vector Search, RAG | Planned |
| E5 | Workflow & Multi-Agent | Workflow Orchestration, Agent Collaboration | Planned |
| E6 | Agent Evaluation | Benchmarking, Reliability, Cost Analysis | Planned |

## Technology Stack

- Language: Python 3.11
- Data Validation: Pydantic
- Data Processing: Pandas, NumPy
- Database: DuckDB
- LLM Integration: Model API / OpenAI-compatible API
- Testing: Pytest
- Visualization: Matplotlib, Plotly
- Development: VS Code, Git, GitHub

## Repository Structure

```text
agentic-ai-engineering-lab/
├── configs/
├── common/
├── experiments/
│   ├── e1_tool_calling/
│   ├── e2_planning_execution/
│   ├── e3_state_memory/
│   ├── e4_rag/
│   ├── e5_workflow_multi_agent/
│   └── e6_evaluation/
├── tests/
├── reports/
└── docs/
```

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/tgx75/agentic-ai-engineering-lab.git
cd agentic-ai-engineering-lab
```

### 2. Create the environment

```bash
conda create -n agentic_lab python=3.11 -y
conda activate agentic_lab
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and configure the required model provider credentials.

Never commit API keys or other secrets.

## Engineering Principles

1. Modular and reusable components.
2. Explicit input and output schemas.
3. Controlled tool execution.
4. Error handling and execution traceability.
5. Reproducible experiments.
6. Evidence-based evaluation.
7. Secure configuration management.

## Relationship to Other Projects

This repository serves as the technical foundation for:

**Project 03 — Agentic Business Intelligence & Autonomous Data Analyst**

The validated agent components developed here will be adapted to a practical business analytics application.

## Project Status

Currently under development.

All experiments, benchmarks, and results will be documented based on actual implementation and testing.

## Author

GitHub: [@tgx75](https://github.com/tgx75)
