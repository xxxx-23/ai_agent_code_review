from github import Github
import os

def post_github_comment(repo_name, pr_number, comment_body):
    """
    使用 GitHub API 在指定的 PR 下发表评论
    """
    g = Github(os.getenv("GITHUB_TOKEN"))
    repo = g.get_repo(repo_name)
    pr = repo.get_pull(pr_number)
    pr.create_issue_comment(comment_body)
    return "✅ 已成功将审查建议同步至 GitHub PR。"