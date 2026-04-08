user_info = {
    "name": "Gemini",
    "age": 25,
    "male": True
}


def get_data():
    """获取并打印用户年龄和性别"""
    print(user_info["age"])
    print(user_info["male"])


if __name__ == "__main__":
    get_data()