import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .agent_logic import run_code_review_stream
from .utils import (
    AUTO_FIX_COMMIT_PREFIX,
    build_pr_review_comment,
    build_unified_diff,
    build_line_review_comments,
    create_batch_commit_for_pr,
    create_pull_request_review,
    fetch_pull_request_files,
    get_pull_request,
    post_github_comment,
    should_skip_pr_review,
    verify_github_webhook_signature,
)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

LANGUAGE_MAP = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".json": "json",
    ".css": "css",
    ".scss": "scss",
    ".md": "markdown",
}


class ReviewRequest(BaseModel):
    file_path: str = Field(description="要审核的文件路径")


class PullRequestReviewRequest(BaseModel):
    repo_name: str = Field(description="仓库全名，例如 owner/repo")
    pr_number: int = Field(description="Pull Request 编号")
    auto_commit: bool = Field(default=True, description="是否将修复结果自动提交回 PR 分支")


def to_sse(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def read_text_file(file_path: str | Path) -> str:
    return Path(file_path).read_text(encoding="utf-8")


def guess_language(file_path: str) -> str:
    return LANGUAGE_MAP.get(Path(file_path).suffix.lower(), "plaintext")


@app.post("/api/review/stream")
async def review_code_stream_endpoint(request: ReviewRequest):
    if not Path(request.file_path).exists():
        raise HTTPException(status_code=404, detail="指定文件不存在")

    async def event_generator():
        try:
            old_content = read_text_file(request.file_path)
            yield to_sse(
                {
                    "type": "old_code",
                    "file_path": request.file_path,
                    "language": guess_language(request.file_path),
                    "content": old_content,
                }
            )

            async for chunk in run_code_review_stream(request.file_path):
                chunk["file_path"] = request.file_path
                yield to_sse(chunk)

            new_content = read_text_file(request.file_path)
            diff = build_unified_diff(request.file_path, old_content, new_content)
            yield to_sse(
                {
                    "type": "new_code",
                    "file_path": request.file_path,
                    "language": guess_language(request.file_path),
                    "content": new_content,
                    "changed": old_content != new_content,
                }
            )
            yield to_sse(
                {
                    "type": "file_complete",
                    "file_path": request.file_path,
                    "changed": old_content != new_content,
                    "diff": diff,
                    "remote_update_status": "local_only",
                }
            )
        except Exception as exc:
            yield to_sse({"type": "error", "content": f"❌ 出错啦: {str(exc)}"})

    return StreamingResponse(event_generator(), media_type="text/event-stream")


async def iterate_pr_review(repo_name: str, pr_number: int, auto_commit: bool = True):
    try:
        review_bundle = fetch_pull_request_files(repo_name, pr_number)
        pr = review_bundle["pr"]
        original_head_sha = pr.head.sha
        reviewable_files = review_bundle["files"]
        skipped_files = review_bundle["skipped_files"]

        yield {
            "type": "review_start",
            "scope": "pull_request",
            "repo_name": repo_name,
            "pr_number": pr_number,
            "title": pr.title,
            "reviewable_file_count": len(reviewable_files),
            "skipped_file_count": len(skipped_files),
            "auto_commit": auto_commit,
        }

        if not reviewable_files:
            comment_payload = post_github_comment(
                repo_name,
                pr_number,
                "## AI Code Review Summary\n\n没有找到可自动审查的文本代码文件。",
            )
            yield {
                "type": "review_complete",
                "repo_name": repo_name,
                "pr_number": pr_number,
                "reviewed_files": 0,
                "changed_files": 0,
                "comment_url": comment_payload.get("comment_url"),
                "skipped_files": skipped_files,
            }
            return

        results = []
        changed_files_to_commit = []
        with TemporaryDirectory(prefix=f"pr_{pr_number}_") as temp_dir:
            workspace_root = Path(temp_dir)

            for file_info in reviewable_files:
                file_path = file_info["filename"]
                local_path = workspace_root / file_path
                local_path.parent.mkdir(parents=True, exist_ok=True)
                local_path.write_text(file_info["content"], encoding="utf-8")

                old_content = file_info["content"]
                agent_log = ""

                yield {
                    "type": "file_start",
                    "file_path": file_path,
                    "language": guess_language(file_path),
                }
                yield {
                    "type": "old_code",
                    "file_path": file_path,
                    "language": guess_language(file_path),
                    "content": old_content,
                }

                review_context = {
                    "source": "github_pr",
                    "patch": file_info["patch"],
                }
                async for chunk in run_code_review_stream(str(local_path), review_context=review_context):
                    chunk["file_path"] = file_path
                    if chunk["type"] in {"thought", "tool", "tool_output"}:
                        agent_log += chunk["content"]
                    yield chunk

                new_content = read_text_file(local_path)
                changed = old_content != new_content
                diff = build_unified_diff(file_path, old_content, new_content)

                result = {
                    "file_path": file_path,
                    "changed": changed,
                    "diff": diff,
                    "agent_log": agent_log,
                    "remote_update_status": "pending_batch_commit" if changed and auto_commit else ("pending_manual_apply" if changed else "no_change"),
                    "remote_update_error": None,
                    "commit_url": None,
                    "commit_sha": None,
                }
                results.append(result)

                if changed:
                    changed_files_to_commit.append(
                        {
                            "path": file_path,
                            "content": new_content,
                        }
                    )

                yield {
                    "type": "new_code",
                    "file_path": file_path,
                    "language": guess_language(file_path),
                    "content": new_content,
                    "changed": changed,
                }

        batch_commit = None
        batch_commit_error = None
        if changed_files_to_commit and auto_commit:
            try:
                batch_commit = create_batch_commit_for_pr(
                    pr,
                    changed_files_to_commit,
                    f"{AUTO_FIX_COMMIT_PREFIX} for PR #{pr_number}",
                )
            except Exception as exc:
                batch_commit_error = str(exc)

        for result in results:
            if result["changed"] and auto_commit:
                if batch_commit:
                    result["remote_update_status"] = "committed"
                    result["commit_url"] = batch_commit.get("commit_url")
                    result["commit_sha"] = batch_commit.get("commit_sha")
                else:
                    result["remote_update_status"] = "failed"
                    result["remote_update_error"] = batch_commit_error

            yield {
                "type": "file_complete",
                "file_path": result["file_path"],
                "changed": result["changed"],
                "diff": result["diff"],
                "remote_update_status": result["remote_update_status"],
                "remote_update_error": result["remote_update_error"],
                "commit_url": result["commit_url"],
                "commit_sha": result["commit_sha"],
            }

        line_comments = build_line_review_comments(results, reviewable_files)
        review_payload = create_pull_request_review(
            repo_name,
            pr_number,
            original_head_sha,
            "AI 已按变更行补充重点审查意见，可结合汇总评论查看完整修复说明。",
            line_comments,
        )
        review_url = review_payload.get("html_url") if review_payload else None

        comment_body = build_pr_review_comment(results, skipped_files)
        if review_url:
            comment_body += f"\n\n- Line-level review: {review_url}"
        comment_payload = post_github_comment(repo_name, pr_number, comment_body)

        yield {
            "type": "review_complete",
            "repo_name": repo_name,
            "pr_number": pr_number,
            "reviewed_files": len(results),
            "changed_files": sum(1 for item in results if item["changed"]),
            "comment_url": comment_payload.get("comment_url"),
            "review_url": review_url,
            "skipped_files": skipped_files,
        }
    except Exception as exc:
        yield {
            "type": "error",
            "content": f"❌ PR 审查失败: {str(exc)}",
        }


@app.post("/api/github/review/stream")
async def github_review_stream(request: PullRequestReviewRequest):
    async def event_generator():
        async for event in iterate_pr_review(request.repo_name, request.pr_number, request.auto_commit):
            yield to_sse(event)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/github/webhook")
async def github_webhook(request: Request):
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_github_webhook_signature(signature, raw_body):
        raise HTTPException(status_code=401, detail="webhook 签名校验失败")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="webhook payload 不是合法 JSON") from exc

    if payload.get("action") not in ["opened", "synchronize"]:
        return {"status": "ignored"}

    repo_name = payload["repository"]["full_name"]
    pr_number = payload["number"]
    _, pr = get_pull_request(repo_name, pr_number)
    should_skip, skip_reason = should_skip_pr_review(pr)
    if should_skip:
        return {
            "status": "skipped",
            "repo_name": repo_name,
            "pr_number": pr_number,
            "reason": skip_reason,
        }

    last_event = None
    async for event in iterate_pr_review(repo_name, pr_number, auto_commit=True):
        last_event = event

    if last_event is None:
        return {"status": "ignored"}
    if last_event["type"] == "error":
        return {"status": "error", "message": last_event["content"]}

    return {
        "status": "review_posted",
        "repo_name": repo_name,
        "pr_number": pr_number,
        "comment_url": last_event.get("comment_url"),
        "reviewed_files": last_event.get("reviewed_files", 0),
        "changed_files": last_event.get("changed_files", 0),
    }

if __name__ == "__main__":
    import uvicorn
    # 确保在项目根目录运行，或者使用 python -m backend.app
    uvicorn.run(app, host="0.0.0.0", port=8000)
