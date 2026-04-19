from mcp.server.fastmcp import FastMCP
import docker
import asyncio

# 1. 初始化 FastMCP 服务，名字叫 "DockerExecutor"
mcp = FastMCP("DockerExecutor")

# 初始化 Docker 客户端
client = docker.from_env()

# 2. 定义一个 Tool（技能）
@mcp.tool()
async def execute_python_code(code: str):
    """
    在隔离的 Python 环境中执行代码，并返回输出结果。
    适合用于代码审查后的修复验证。
    """
    container = None
    try:
        # 3. 创建并启动容器
        # 使用 slim 镜像确保速度，同时设置资源限制防止逃逸
        container = client.containers.run(
            image="python:3.11-slim",
            command=f"python3 -c \"{code}\"",
            mem_limit="128m",       # 限制内存
            nano_cpus=500000000,    # 限制 CPU 为 0.5 核
            network_disabled=True,  # 彻底断网，保证安全
            detach=True
        )

        # 4. 等待执行结果（设置 10 秒超时）
        # 注意：在真实的 MCP Server 中，我们需要处理异步逻辑
        # 这里为了演示简洁，使用简单的等待逻辑
        result = container.wait(timeout=10)
        logs = container.logs().decode("utf-8")

        if result["StatusCode"] == 0:
            return f"执行成功！输出如下：\n{logs}"
        else:
            return f"执行失败，错误代码：{result['StatusCode']}\n日志：{logs}"

    except Exception as e:
        return f"沙箱执行出错: {str(e)}"
    finally:
        # 5. 无论成功失败，必须清理容器（防止僵尸容器）
        if container:
            try:
                container.remove(force=True)
            except:
                pass

# 3. 启动 Server（使用标准 IO 传输，这是 MCP 最常用的方式）
if __name__ == "__main__":
    mcp.run(transport="stdio")