# import os
# import subprocess
# from langchain.tools import tool

# # 确保路径相对于项目根目录
# BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# @tool
# def read_local_file(file_path: str) -> str:
#     """读取本地文件内容。"""
#     full_path = os.path.join(BASE_DIR, file_path)
#     with open(full_path, 'r', encoding='utf-8') as f:
#         return f.read()

# @tool
# def execute_python_code(file_path: str) -> str:
#     """运行 Python 脚本并捕获 Traceback 错误。"""
#     full_path = os.path.join(BASE_DIR, file_path)
#     result = subprocess.run(['python', full_path], capture_output=True, text=True)
#     if result.returncode == 0:
#         return f"运行成功: {result.stdout}"
#     return f"运行报错: {result.stderr}"

# @tool
# def write_local_file(file_path: str, content: str) -> str:
#     """将修复后的代码写回文件。"""
#     full_path = os.path.join(BASE_DIR, file_path)
#     with open(full_path, 'w', encoding='utf-8') as f:
#         f.write(content)
#     return f"成功修复文件: {file_path}"
import docker
import os
from langchain.tools import tool

# 初始化 Docker 客户端
client = docker.from_env()

@tool
def execute_python_code(file_path: str) -> str:
    """
    在隔离的 Docker 容器中安全地运行 Python 代码，并捕获输出或错误。
    """
    try:
        # 1. 读取要运行的代码内容
        # 假设 BASE_DIR 已经定义，指向项目根目录
        full_path = os.path.abspath(file_path)
        with open(full_path, 'r', encoding='utf-8') as f:
            code_content = f.read()

        # 2. 配置并启动临时容器
        # 使用 python:3.9-slim 镜像，轻量且安全
        # 限制内存为 128MB，防止 OOM
        container = client.containers.run(
            image="python:3.9-slim",
            command=["python", "-c", code_content],
            detach=True,
            mem_limit="128m",
            cpu_period=100000,
            cpu_quota=50000, # 限制 CPU 使用率为 50%
            network_disabled=True # 禁用网络，防止 Agent 变身黑客攻击外网
        )

        # 3. 等待运行结果，设置超时时间（例如 5 秒）
        try:
            result = container.wait(timeout=5)
            logs = container.logs().decode('utf-8')
            container.remove() # 运行完立即销毁
            
            if result['StatusCode'] == 0:
                return f"运行成功:\n{logs}"
            else:
                return f"运行报错 (状态码 {result['StatusCode']}):\n{logs}"
                
        except Exception as timeout_error:
            container.kill()
            container.remove()
            return "❌ 错误：代码执行超时（可能存在死循环）。"

    except Exception as e:
        return f"❌ 沙箱环境启动失败: {str(e)}"