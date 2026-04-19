import difflib
import hashlib
import hmac
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from github import Github, InputGitTreeElement


REVIEWABLE_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".json",
    ".css",
    ".scss",
    ".md",
}

AUTO_FIX_COMMIT_PREFIX = "chore(ai-review): apply automated fixes"


def get_github_client():
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("缺少 GITHUB_TOKEN，无法访问 GitHub API。")
    return Github(token)


def verify_github_webhook_signature(signature_header, payload_body):
    secret = os.getenv("GITHUB_WEBHOOK_SECRET")
    if not secret:
        raise RuntimeError("缺少 GITHUB_WEBHOOK_SECRET，无法校验 webhook 签名。")

    if not signature_header:
        return False

    expected_signature = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        payload_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected_signature, signature_header)


def get_pull_request(repo_name, pr_number):
    github_client = get_github_client()
    repo = github_client.get_repo(repo_name)
    pr = repo.get_pull(pr_number)
    return repo, pr


def should_skip_pr_review(pr):
    latest_commit = pr.head.repo.get_commit(pr.head.sha)
    latest_message = latest_commit.commit.message or ""
    if latest_message.startswith(AUTO_FIX_COMMIT_PREFIX):
        return True, "最近一次提交由 AI 自动修复产生，跳过本轮 webhook，避免无限触发。"
    return False, ""


def is_reviewable_file(pr_file):
    extension = Path(pr_file.filename).suffix.lower()
    if pr_file.status == "removed":
        return False
    if extension not in REVIEWABLE_EXTENSIONS:
        return False
    if getattr(pr_file, "patch", None) is None:
        return False
    return True


def fetch_pull_request_files(repo_name, pr_number):
    repo, pr = get_pull_request(repo_name, pr_number)
    head_repo = pr.head.repo
    if head_repo is None:
        raise RuntimeError("PR 源仓库不存在，无法拉取待审查文件。")

    reviewable_files = []
    skipped_files = []

    for pr_file in pr.get_files():
        if not is_reviewable_file(pr_file):
            skipped_files.append(
                {
                    "filename": pr_file.filename,
                    "reason": "非文本代码文件、已删除文件或缺少 patch 信息，跳过审查。",
                }
            )
            continue

        content_file = head_repo.get_contents(pr_file.filename, ref=pr.head.ref)
        reviewable_files.append(
            {
                "filename": pr_file.filename,
                "status": pr_file.status,
                "patch": pr_file.patch or "",
                "sha": content_file.sha,
                "content": content_file.decoded_content.decode("utf-8"),
            }
        )

    return {
        "repo": repo,
        "pr": pr,
        "files": reviewable_files,
        "skipped_files": skipped_files,
    }


def create_batch_commit_for_pr(pr, changed_files, commit_message):
    if not changed_files:
        raise ValueError("changed_files 不能为空。")

    head_repo = pr.head.repo
    base_commit = head_repo.get_git_commit(pr.head.sha)
    base_tree = head_repo.get_git_tree(pr.head.sha)

    tree_elements = [
        InputGitTreeElement(
            path=file_info["path"],
            mode="100644",
            type="blob",
            content=file_info["content"],
        )
        for file_info in changed_files
    ]

    new_tree = head_repo.create_git_tree(tree_elements, base_tree=base_tree)
    new_commit = head_repo.create_git_commit(commit_message, new_tree, [base_commit])
    ref = head_repo.get_git_ref(f"heads/{pr.head.ref}")
    ref.edit(new_commit.sha)

    return {
        "commit_sha": new_commit.sha,
        "commit_url": f"{head_repo.html_url}/commit/{new_commit.sha}",
    }


def build_unified_diff(file_path, old_content, new_content):
    diff_lines = difflib.unified_diff(
        old_content.splitlines(),
        new_content.splitlines(),
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
        lineterm="",
    )
    return "\n".join(diff_lines)


def build_pr_review_comment(results, skipped_files):
    total_files = len(results)
    changed_files = sum(1 for item in results if item["changed"])
    committed_files = sum(1 for item in results if item["remote_update_status"] == "committed")

    lines = [
        "## AI Code Review Summary",
        "",
        f"- Reviewed files: {total_files}",
        f"- Auto-fixed locally: {changed_files}",
        f"- Auto-committed to PR branch: {committed_files}",
    ]

    if skipped_files:
        lines.extend(["", "### Skipped Files"])
        for skipped in skipped_files:
            lines.append(f"- `{skipped['filename']}`: {skipped['reason']}")

    for result in results:
        lines.extend(
            [
                "",
                f"### `{result['file_path']}`",
                f"- Changed: {'yes' if result['changed'] else 'no'}",
                f"- Remote update: {result['remote_update_status']}",
            ]
        )

        if result.get("commit_url"):
            lines.append(f"- Commit: {result['commit_url']}")
        if result.get("remote_update_error"):
            lines.append(f"- Remote update error: {result['remote_update_error']}")

        agent_log = (result.get("agent_log") or "").strip()
        if agent_log:
            lines.extend(
                [
                    "",
                    "<details>",
                    "<summary>Agent trace</summary>",
                    "",
                    "```text",
                    agent_log[:4000],
                    "```",
                    "</details>",
                ]
            )

        if result.get("diff"):
            lines.extend(
                [
                    "",
                    "<details>",
                    "<summary>Unified diff</summary>",
                    "",
                    "```diff",
                    result["diff"][:6000],
                    "```",
                    "</details>",
                ]
            )

    return "\n".join(lines)


def extract_review_line_from_patch(patch):
    if not patch:
        return None

    current_new_line = None
    fallback_line = None
    hunk_pattern = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")

    for raw_line in patch.splitlines():
        if raw_line.startswith("@@"):
            match = hunk_pattern.match(raw_line)
            if not match:
                current_new_line = None
                continue
            current_new_line = int(match.group(1))
            fallback_line = fallback_line or current_new_line
            continue

        if current_new_line is None:
            continue

        if raw_line.startswith("+++"):
            continue
        if raw_line.startswith("+"):
            return current_new_line
        if raw_line.startswith(" "):
            fallback_line = fallback_line or current_new_line
            current_new_line += 1
            continue
        if raw_line.startswith("-") and not raw_line.startswith("---"):
            continue

    return fallback_line


def build_line_review_comments(results, reviewable_files):
    file_map = {file_info["filename"]: file_info for file_info in reviewable_files}
    comments = []

    for result in results:
        if not result["changed"] and not result.get("remote_update_error"):
            continue

        file_info = file_map.get(result["file_path"])
        if not file_info:
            continue

        review_line = extract_review_line_from_patch(file_info.get("patch", ""))
        if review_line is None:
            continue

        body_lines = [
            "AI 重点审查了这一处变更。",
            "",
            f"- Auto-fix applied: {'yes' if result['changed'] else 'no'}",
            f"- Remote update: {result['remote_update_status']}",
        ]

        if result.get("remote_update_error"):
            body_lines.append(f"- Remote update error: {result['remote_update_error']}")

        if result.get("diff"):
            body_lines.extend(
                [
                    "",
                    "```diff",
                    result["diff"][:1200],
                    "```",
                ]
            )

        comments.append(
            {
                "path": result["file_path"],
                "line": review_line,
                "side": "RIGHT",
                "body": "\n".join(body_lines),
            }
        )

    return comments


def create_pull_request_review(repo_name, pr_number, commit_id, body, comments):
    if not comments:
        return None

    token = os.getenv("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("缺少 GITHUB_TOKEN，无法创建行级 review comment。")

    api_url = f"https://api.github.com/repos/{repo_name}/pulls/{pr_number}/reviews"
    payload = json.dumps(
        {
            "body": body,
            "event": "COMMENT",
            "commit_id": commit_id,
            "comments": comments,
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        api_url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "ai-code-review-agent",
        },
    )

    try:
        with urllib.request.urlopen(request) as response:
            response_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8")
        raise RuntimeError(f"创建行级 review 失败: {error_body}") from exc

    return json.loads(response_body)


def post_github_comment(repo_name, pr_number, comment_body):
    """
    使用 GitHub API 在指定的 PR 下发表评论。
    """
    repo, pr = get_pull_request(repo_name, pr_number)
    comment = pr.create_issue_comment(comment_body)
    return {
        "message": "✅ 已成功将审查建议同步至 GitHub PR。",
        "comment_url": getattr(comment, "html_url", None),
        "repo_full_name": repo.full_name,
    }
