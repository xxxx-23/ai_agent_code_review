from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
import json
import os

# 导入我们新写的异步流式逻辑
from .agent_logic import run_code_review_stream
from .utils import post_github_comment

app = FastAPI()

# 必须配置 CORS，否则前端 fetch 会报错
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ReviewRequest(BaseModel):
    file_path: str

# 核心：确保路径是 /api/review/stream
@app.post("/api/review/stream")
async def review_code_stream_endpoint(request: ReviewRequest):
    if not os.path.exists(request.file_path):
        raise HTTPException(status_code=404, detail="指定文件不存在")

    async def event_generator():
        try:
            # 1. 发送初始代码（旧代码）用于 Diff 对比
            with open(request.file_path, 'r', encoding='utf-8') as f:
                old_content = f.read()
                yield f"data: {json.dumps({'type': 'old_code', 'content': old_content})}\n\n"

            # 2. 迭代 Agent 的思考过程
            async for chunk in run_code_review_stream(request.file_path):
                yield f"data: {json.dumps(chunk)}\n\n"

            # 3. 发送修复后的代码（新代码）
            with open(request.file_path, 'r', encoding='utf-8') as f:
                new_content = f.read()
                yield f"data: {json.dumps({'type': 'new_code', 'content': new_content})}\n\n"

        except Exception as e:
            yield f"data: {json.dumps({'type': 'thought', 'content': f'❌ 出错啦: {str(e)}'})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")

@app.post("/api/github/webhook")
async def github_webhook(payload: dict):
    # 1. 提取 PR 信息
    if payload.get("action") not in ["opened", "synchronize"]:
        return {"status": "ignored"}
        
    repo_name = payload["repository"]["full_name"]
    pr_number = payload["number"]
    
    full_output = ""
    async for chunk in run_code_review_stream("test_buggy.py"): # 建议指向你测试的文件
        if chunk["type"] in ["thought", "tool", "tool_output"]:
            full_output += chunk["content"]
    
    # 3. 将合并后的完整诊断报告发送到 GitHub
    try:
        post_github_comment(repo_name, pr_number, full_output)
        return {"status": "review_posted"}
    except Exception as e:
        return {"status": "error", "message": str(e)}  

if __name__ == "__main__":
    import uvicorn
    # 确保在项目根目录运行，或者使用 python -m backend.app
    uvicorn.run(app, host="0.0.0.0", port=8000)