# DukanAgent: Multi-Dialect AI E-Commerce Assistant 🛒🤖

An innovative, intelligent multi-agent AI assistant tailored for the Arab e-commerce market. Developed as a Capstone Project for **Kaggle's 5-Day AI Agents: Intensive Vibe Coding Course with Google** (June 2026).

This repository contains a fully open-source, environment-agnostic implementation designed to run seamlessly on any standard cloud sandbox or local runtime environment (such as GitHub Codespaces, Hugging Face Spaces, or Render) without dependency on proprietary IDE assistants.

---

## 📌 Problem Statement & Market Gap
The rapid digital transformation in the Middle East and North Africa (MENA) region has led to an explosion in social commerce and e-commerce platforms. However, existing automated customer service solutions (chatbots) suffer from major limitations:
1. **Language Barrier:** Most bots only understand Formal Arabic (Fusha) or English, failing to comprehend the diverse local dialects (Saudi, Egyptian, Sudanese, Emiri, etc.) that customers naturally use.
2. **Static Configurations:** Traditional bots rely on rigid, pre-programmed decision trees rather than dynamic tool use.
3. **Privacy Vulnerabilities:** Many tools lack localized, built-in security features to protect sensitive consumer data (like phone numbers or delivery addresses).

**DukanAgent** solves this by leveraging generative AI to understand nuanced regional dialects, dynamically access inventory using a custom Model Context Protocol (MCP) tool design, and enforce strict, real-time data security guardrails.

---

## 🏗️ System Architecture (Multi-Agent Design)

Built using clean, modular Python software architecture, the system splits core operational tasks into specialized components to maintain fluid execution:

1. **Gatekeeper / Router Agent:**
   - **Role:** Handles direct consumer interactions.
   - **Capabilities:** Identifies the user's specific Arabic dialect, filters out potential prompt injections, detects consumer intent (pricing, availability, shipping), and rewires data back to the customer in their native dialect.

2. **Operations & Inventory Agent:**
   - **Role:** Executes backend queries without exposing system logs directly to users.
   - **Capabilities:** Interacts with the data layer via simulated MCP tools to fetch structural product updates.

```text
  [ User Dialog (Any Dialect) ]
               │
               ▼
     ┌───────────────────┐
     │  Security Layer   │ ──► [Masks Phone Numbers/PII]
     └───────────────────┘
               │
               ▼
   ┌───────────────────────┐
   │ Gatekeeper Agent (ADK)│
   └───────────────────────┘
               │
               ▼
 ┌───────────────────────────┐
 │ Operations Agent (Tools)  │
 └───────────────────────────┘
               │
               ▼
     ┌───────────────────┐
     │  Simulated MCP    │ ──► [Reads products_db.csv & shipping_rates.json]
     └───────────────────┘

🛠️ Key Course Concepts Applied
​As required by the capstone evaluation, this project successfully implements three major architectural components using standard Python libraries and official SDKs:
​1. Multi-Agent Orchestration (Agent Development Kit Context)
​The logic is cleanly split between an orchestrating layer that maintains cultural persona constraints and an executing layer that queries external data tools.
​2. Environment-Agnostic MCP Tool Architecture
​To accommodate mobile-first cloud environments and ensure portability across platforms like GitHub Codespaces, the system abstracts database connections through custom Python bindings mimicking an MCP Server framework. It safely reads from:
​products_db.csv: Live tracking of product descriptions, catalog prices, and available stock units.
​shipping_rates.json: Real-time cross-border shipping parameters across regional Arab hubs (Khartoum, Riyadh, Cairo, Jeddah).
​3. Advanced Security & Privacy Guardrails
​Data Masking (PII Protection): RegEx-driven runtime sanitization dynamically checks and masks customer phone numbers or emails into [CONFIDENTIAL_DATA] fragments before logging details to backend frameworks.
​Prompt Injection Defense: Strict structural guardrails inside system instructions stop adversarial tampering.
​📦 Project Structure
.
├── app.py               # Main multi-agent execution & routing module
├── mcp_tools.py         # Standard Python tool bindings (Simulated MCP)
├── products_db.csv      # Local e-commerce storage data (CSV)
├── shipping_rates.json  # Regional logistics parameters (JSON)
└── README.md            # Detailed capstone system documentation
🚀 Setup & Execution Instructions (Cloud & Local)
​This project avoids proprietary dependencies, making it easy to deploy on free cloud platforms or standard dev containers.
​1. Environment Setup
​Clone this repository to your preferred cloud platform (e.g., GitHub Codespaces):
git clone <your-repository-url>
cd Dukan-Agent
2. Prerequisites
​Install the required standard libraries and official Google GenAI SDK:
pip install google-genai pandas
3. Configuration
​Set your API key as a secure environment variable within your platform's configuration panel or terminal:
export GEMINI_API_KEY="your_actual_api_key_here"
4. Running the Agent Application
​Execute the primary runtime thread from your terminal workspace:
python app.py
👥 Evaluation Credentials & Metadata
​Author: Mohamed Moatsem Mohamed Ali
​Location: Khartoum, Sudan 🇸🇩
​Event: AI Agents: Intensive Vibe Coding Capstone Project (Kaggle/Google - June 2026)
​Track Registration: Agents for Business / Agents for Good
