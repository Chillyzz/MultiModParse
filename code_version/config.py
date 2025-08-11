import os

from dotenv import load_dotenv

# 加载环境变量
load_dotenv(override=True)


# 项目基础配置
class Settings:
    TEMP_DIR = "tmp"

settings = Settings()