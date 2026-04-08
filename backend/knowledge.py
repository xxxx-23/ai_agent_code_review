# import os
# from dotenv import load_dotenv
# from langchain_community.vectorstores import FAISS
# from langchain_openai import OpenAIEmbeddings 
# from langchain_text_splitters import RecursiveCharacterTextSplitter
# from langchain_community.document_loaders import TextLoader

# # 1. 加载环境变量
# load_dotenv()

# # 核心修正：强制注入环境变量，防止 SDK 报错
# api_password = os.getenv("SPARK_API_PASSWORD")
# os.environ["OPENAI_API_KEY"] = api_password 

# def init_knowledge_base():
#     # 路径检查：确保在项目根目录运行
#     file_path = "docs/guide.md"
#     if not os.path.exists(file_path):
#         print(f"❌ 找不到文件: {file_path}，请确认路径是否正确。")
#         return

#     print("开始加载文档...")
#     loader = TextLoader(file_path, encoding='utf-8')
#     documents = loader.load()

#     # 2. 切分文档
#     text_splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)
#     docs = text_splitter.split_documents(documents)

#     # 3. 向量化并保存
#     # 核心：这里也要指定 base_url 指向星火
#     embeddings = OpenAIEmbeddings(
#         model="spark-x", # 星火 X2 对应推荐使用 lite 
#         api_key=api_password,
#         base_url="https://spark-api-open.xf-yun.com/v1/"
#     )
    
#     print("正在生成向量索引，这可能需要几秒钟...")
#     try:
#         vectorstore = FAISS.from_documents(docs, embeddings)
        
#         # 确保保存目录存在
#         if not os.path.exists("vector_store"):
#             os.makedirs("vector_store")
            
#         vectorstore.save_local("vector_store/faiss_index")
#         print("✅ 知识库构建完成！索引已存入 vector_store/faiss_index")
#     except Exception as e:
#         print(f"❌ 构建失败: {str(e)}")

# if __name__ == "__main__":
#     init_knowledge_base()

import os
from dotenv import load_dotenv
from langchain_community.vectorstores import FAISS
# 核心修正：改用本地 HuggingFace 嵌入
from langchain_huggingface import HuggingFaceEmbeddings 
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import TextLoader

# 1. 加载环境变量
load_dotenv()

def init_knowledge_base():
    # 路径检查
    file_path = "docs/guide.md"
    if not os.path.exists(file_path):
        print(f"❌ 找不到文件: {file_path}")
        return

    print("开始加载文档...")
    loader = TextLoader(file_path, encoding='utf-8')
    documents = loader.load()

    # 2. 切分文档
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)
    docs = text_splitter.split_documents(documents)

    # 3. 使用本地向量模型 (面试加分点：解释为什么用本地模型优化成本与性能)
    print("正在加载本地向量模型（第一次运行会自动下载，约几十MB）...")
    # 推荐使用这个适合中文的轻量模型：shibing624/text2vec-base-chinese
    embeddings = HuggingFaceEmbeddings(model_name="shibing624/text2vec-base-chinese")
    
    print("正在生成向量索引...")
    try:
        if not os.path.exists("vector_store"):
            os.makedirs("vector_store")
            
        vectorstore = FAISS.from_documents(docs, embeddings)
        vectorstore.save_local("vector_store/faiss_index")
        print("✅ 知识库构建完成！索引已存入 vector_store/faiss_index")
    except Exception as e:
        print(f"❌ 构建失败: {str(e)}")

if __name__ == "__main__":
    init_knowledge_base()