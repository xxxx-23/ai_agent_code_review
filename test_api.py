import os
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

# 1. 加载环境变量
load_dotenv()

# 2. 从 .env 获取配置 (确保你的 .env 里写了 SPARK_API_PASSWORD)
# api_password = os.getenv("qbNbWdhCbmuiBZhPFLrN:jUrsLORPdormCiYuMKxv") 
# 核心修正：getenv 应该传入变量名，而不是变量的值
api_password = os.getenv("SPARK_API_PASSWORD")
# 注意：这里建议在 .env 里增加这一项，填入你截图里那个 qbN 开头的完整字符串

os.environ["OPENAI_API_KEY"] = api_password

# 3. 初始化星火大模型 (OpenAI 兼容模式)
llm = ChatOpenAI(
    model="spark-x", # Spark X2 对应版本
    # openai_api_key=api_password,
    openai_api_base="https://spark-api-open.xf-yun.com/x2",
    temperature=0.7
)

# 4. 执行测试调用
print("正在连接星火大模型...")
try:
    response = llm.invoke("你好，请自我介绍一下。")
    print("-" * 30)
    print("模型回复内容：")
    print(response.content)
    print("-" * 30)
    print("✅ 连接成功！你的 API 配置没问题。")
except Exception as e:
    print("❌ 连接失败，错误信息如下：")
    print(str(e))