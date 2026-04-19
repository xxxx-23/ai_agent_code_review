import os

from dotenv import load_dotenv
from langchain import hub
from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain.retrievers import ContextualCompressionRetriever, EnsembleRetriever
from langchain.retrievers.document_compressors import FlashrankRerank
from langchain.tools.retriever import create_retriever_tool
from langchain_community.retrievers import BM25Retriever
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_openai import ChatOpenAI

from backend.tools import execute_python_code, read_local_file, write_local_file

load_dotenv()

# 1. 初始化星火大脑
api_password = os.getenv("SPARK_API_PASSWORD")
os.environ["OPENAI_API_KEY"] = api_password

# 1. 加载大脑 (Spark X1/X2)
llm = ChatOpenAI(
    model="spark-x", # 对应 Spark-X2 的模型版本号，请根据你控制台显示的填写
    base_url="https://spark-api-open.xf-yun.com/x2",
    temperature=0,
    streaming=True
)

# 2. 构建混合检索器 (Hybrid Search)
embeddings = HuggingFaceEmbeddings(model_name="shibing624/text2vec-base-chinese")
vector_store = FAISS.load_local("vector_store/faiss_index", embeddings, allow_dangerous_deserialization=True)

# 2a. 向量检索器 (语义匹配)
vector_retriever = vector_store.as_retriever(search_kwargs={"k": 2})

# 2b. BM25 检索器 (关键词匹配)
# 从向量库提取原始文档
all_docs = [vector_store.docstore.search(vector_store.index_to_docstore_id[i]) for i in range(len(vector_store.index_to_docstore_id))]
bm25_retriever = BM25Retriever.from_documents(all_docs)
bm25_retriever.k = 2

# 2c. 合并检索器 (权重各占 0.5)
ensemble_retriever = EnsembleRetriever(
    retrievers=[bm25_retriever, vector_retriever],
    weights=[0.5, 0.5]
)

# 1. 初始化重排序器 (Reranker)
# 它会自动下载一个极小的模型（约 4MB），用于对检索结果进行二次打分
compressor = FlashrankRerank()

# 2. 创建压缩检索器 (Rerank 包装层)
# 它会先通过混合检索拿回 Top-10，然后重排序后只输出最相关的 Top-3
compression_retriever = ContextualCompressionRetriever(
    base_compressor=compressor, 
    base_retriever=ensemble_retriever # 这里连接我们上一步写的混合检索器
)

# 3. 封装工具
retriever_tool = create_retriever_tool(
    compression_retriever, 
    "search_coding_standards",
    "用于高精度查询前端代码规范。该工具经过混合检索与重排序优化，能提供最准确的合规建议。"
)
tools = [read_local_file, execute_python_code, write_local_file, retriever_tool]

# 4. 创建 Agent (逻辑保持不变)
prompt = hub.pull("hwchase17/openai-tools-agent")
agent = create_tool_calling_agent(llm, tools, prompt)
agent_executor = AgentExecutor(agent=agent, tools=tools, verbose=True)

# 5. 生成审查提示词
def build_review_query(target_file: str, review_context: dict | None = None) -> str:
    review_context = review_context or {}
    file_patch = review_context.get("patch")
    source = review_context.get("source", "local")

    instructions = [
        f"任务：审查并修复文件 {target_file}。",
        "必须先调用 read_local_file 读取完整文件内容。",
        "随后调用 search_coding_standards 检索最相关的团队规范，再结合代码上下文进行审查。",
        "如果文件是可直接运行的 Python 文件，可以调用 execute_python_code 观察运行报错；如果不是 Python 文件，则以静态审查为主，不要强行执行。",
        "当你确认有必要修复时，调用 write_local_file 将修复后的完整内容写回原文件。",
        "最后请给出简洁总结，包含：发现的问题、修复动作、是否已经写回文件。",
    ]

    if source == "github_pr":
        instructions.append("当前任务来自 GitHub Pull Request，请优先关注本次变更相关的问题，避免进行无关的大规模重构。")

    if file_patch:
        instructions.append("下面是本次 Pull Request 中该文件的 patch，请优先审查这些变更附近的逻辑：")
        instructions.append(file_patch)

    return "\n".join(instructions)


async def run_code_review_stream(target_file: str, review_context: dict | None = None):
    query = build_review_query(target_file, review_context)
    async for event in agent_executor.astream_events({"input": query}, version="v1"):
        kind = event["event"]
        if kind == "on_chat_model_stream":
            content = event["data"]["chunk"].content
            if content:
                yield {"type": "thought", "content": content}
        elif kind == "on_tool_start":
            yield {"type": "tool", "content": f"\n🛠️ 正在调用工具: {event['name']}...\n"}
        elif kind == "on_tool_end":
            yield {"type": "tool_output", "content": f"✅ 执行完毕。\n"}
