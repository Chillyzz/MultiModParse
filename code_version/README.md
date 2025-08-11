本代码只适用于pdf格式的文档解析。

首先创建环境，这个过程会下载pdf解析相关的包和模型。

```
git clone https://github.com/Chillyzz/MultiModParse.git
cd code_version
conda env create -f environment.yaml -n pdf_parser   # 构建适用的虚拟环境
conda activate pdf_parser
```

接着开始解析。

```
# 修改pdf_parser.sh文件中的待解析文档输入路径和期望的输出路径即可，接着运行↓
bash pdf_parser.sh
```

