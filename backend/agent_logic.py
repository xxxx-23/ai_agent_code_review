import os
import json
import asyncio
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain import hub
from langchain.tools.retriever import create_retriever_tool
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
# 新增：引入混合检索相关组件
from langchain_community.retrievers import BM25Retriever
from langchain.retrievers import EnsembleRetriever
from backend.tools import read_local_file, execute_python_code, write_local_file

from langchain.retrievers import ContextualCompressionRetriever
from langchain.retrievers.document_compressors import FlashrankRerank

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
    ensemble_retriever, # 使用混合检索器
    "search_coding_standards",
    "用于高精度查询前端代码规范。该工具经过混合检索与重排序优化，能提供最准确的合规建议。"
)
tools = [read_local_file, execute_python_code, write_local_file, retriever_tool]

# 4. 创建 Agent (逻辑保持不变)
prompt = hub.pull("hwchase17/openai-tools-agent")
agent = create_tool_calling_agent(llm, tools, prompt)
agent_executor = AgentExecutor(agent=agent, tools=tools, verbose=True)

# 5. 异步生成器 (逻辑保持不变)
async def run_code_review_stream(target_file: str):
    query = f"任务：审查并修复 {target_file}。请先读取文件，运行它查看报错，然后根据规范进行修复并写回文件。"
    async for event in agent_executor.astream_events({"input": query}, version="v1"):
        kind = event["event"]
        if kind == "on_chat_model_stream":
            content = event["data"]["chunk"].content
            if content: yield {"type": "thought", "content": content}
        elif kind == "on_tool_start":
            yield {"type": "tool", "content": f"\n🛠️ 正在调用工具: {event['name']}...\n"}
        elif kind == "on_tool_end":
            yield {"type": "tool_output", "content": f"✅ 执行完毕。\n"}