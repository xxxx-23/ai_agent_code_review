from backend.agent_logic import run_code_review

if __name__ == "__main__":
    print("🚀 Agent 医生开始查房...")
    run_code_review("test_buggy.py")