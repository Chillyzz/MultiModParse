from docling.document_converter import DocumentConverter
from docling.datamodel.base_models import InputFormat
from docling.document_converter import WordFormatOption
from docling.pipeline.simple_pipeline import SimplePipeline
import json
import time
from typing import Dict, List, Tuple
from openai import OpenAI

def extract_docling_content_hybrid(legacy_dict: Dict, full_data: Dict) -> Tuple[Dict, List[Dict]]:
    """
    结合legacy导出数据和完整数据生成简化JSON
    :param legacy_dict: legacy_document.export_to_dict()的输出
    :param full_data: 完整的Docling JSON数据
    :return: 简化JSON和图片信息列表
    """
    # 1. 从完整数据中提取表格内容
    def extract_table(table: Dict) -> Dict:
        if "data" not in table or "grid" not in table["data"]:
            return {}

        table_data = table["data"]
        grid = table_data["grid"]

        headers = []
        if grid:
            has_column_headers = any(cell.get("column_header", False) for cell in grid[0])

            if has_column_headers:
                headers = [cell.get("text", "") for cell in grid[0]]
                data_rows = [[cell.get("text", "") for cell in row] for row in grid[1:]]
            else:
                data_rows = [[cell.get("text", "") for cell in row] for row in grid]
        else:
            data_rows = []

        return {
            "dimensions": {
                "rows": table_data.get("num_rows", 0),
                "columns": table_data.get("num_cols", 0)
            },
            "headers": headers,
            "data": data_rows
        }

    # 2. 构建表格和图片的引用映射
    table_ref_map = {}
    for idx, table in enumerate(full_data.get("tables", [])):
        ref = f"#/tables/{idx}"
        table_ref_map[ref] = extract_table(table)

    picture_ref_map = {}
    image_info_list = []
    for idx, pic in enumerate(full_data.get("pictures", [])):
        ref = pic.get("self_ref", f"#/pictures/{idx}")
        picture_ref_map[ref] = {
            "type": "image",
            "name": ref,
            "description": "[待生成]"
        }
        image_info_list.append({
            "type": "image",
            "name": ref,
            "uri": pic.get("image", {}).get("uri", "")
        })

    # 3. 处理legacy内容并填充表格/图片
    content = []

    for item in legacy_dict.get("main-text", []):
        item_type = item.get("type", "")
        ref = item.get("$ref", "")

        # 处理图片
        if item_type == "figure" and ref.replace("figures","pictures") in picture_ref_map:
            content.append(picture_ref_map[ref.replace("figures","pictures")])

        # 处理表格
        elif item_type == "table" and ref in table_ref_map:
            content.append({
                "type": "table",
                "content": table_ref_map[ref]
            })

        # 处理文本内容
        elif "text" in item:
            # 特殊处理标题类型
            if item_type.startswith("subtitle-level"):
                content.append({
                    "type": "heading",
                    "level": int(item_type.split("-")[-1]) if item_type.split("-")[-1].isdigit() else 1,
                    "content": item["text"]
                })
            # 处理列表项
            elif item.get("name") == "List-item":
                content.append({
                    "type": "list_item",
                    "content": item["text"]
                })
            # 处理普通段落
            else:
                # 跳过空段落
                if item["text"].strip():
                    content.append({
                        "type": "text",
                        "content": item["text"]
                    })

    # 4. 添加文档标题
    title = full_data.get("name", legacy_dict.get("file-info", {}).get("filename", "未命名文档"))
    if title.endswith(".docx"):
        title = title[:-5]

    return {
        "title": title,
        "content": content
    }, image_info_list


def word_to_json_basic(
    input_path: str
) -> Tuple[Dict, List[Dict]]:
    """
    生成基础JSON和图片信息，包含文本概括功能
    参数:
        input_path: Word 文件路径
        config_path: YAML配置文件路径
        max_chars: 最大字符数限制
        model_name: 概括文档使用的模型名称
    返回:
        tuple: (基础JSON, 图片信息列表)
    """
    # 3. 创建转换器实例并执行转换
    converter = DocumentConverter(format_options={
        InputFormat.DOCX: WordFormatOption(pipeline_cls=SimplePipeline)
        },
                                  allowed_formats=[InputFormat.DOCX])

    result = converter.convert(input_path)
    json_data_legacy = result.legacy_document.export_to_dict()
    json_data = result.document.export_to_dict()

    # 4. 先正常提取基础内容和图片信息
    basic_json, image_info_list = extract_docling_content_hybrid(json_data_legacy, json_data)

    # 9. 返回基础JSON和图片信息
    return basic_json, image_info_list

def process_images(image_info_list: List[Dict], 
                   model_name: str,
                   api_base: str,
                   api_key: str) -> List[Dict]:
    """
    处理图片并填充描述
    参数:
        image_info_list: 图片信息列表（包含type, name, uri）
        config_path: YAML配置文件路径
        model_name: 配置文件中使用的模型名称（默认为"Qwen2.5-vl-7b"）
    返回:
        完整的图片信息列表（包含描述）
    """

    
    # 3. 初始化大模型客户端
    client = OpenAI(
        api_key=api_key,
        base_url=api_base
    )

    # 4. 处理每张图片
    for img in range(len(image_info_list)):
        try:
            start_image = time.time()
            # 准备API请求
            messages = [
                {
                    "role": "system",
                    "content": [{"type": "text", "text": "You are a helpful assistant."}]
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": image_info_list[img]["uri"]}
                        },
                        {
                            "type": "text",
                            "text": "描述图片内容。"
                        }
                    ]
                }
            ]

            completion = client.chat.completions.create(
                model=model_name,
                messages=messages
            )

            # 更新图片描述
            #image_info_list[img]["description"] = completion['choices'][0]['message']['content']
            image_info_list[img]["description"] = completion.choices[0].message.content
            print(f"图片处理完成: {image_info_list[img]['name']}")
            print(f"图片处理耗时: {time.time() - start_image:.2f} 秒")
        except Exception as e:
            print(f"图片处理失败: {image_info_list[img]['name']}, 错误: {str(e)}")
            image_info_list[img]["description"] = f"图片处理失败: {str(e)}"

    return image_info_list

# 使用示例
if __name__ == "__main__":
    # 第一步：生成基础JSON和图片信息（带文本概括）
    start = time.time()

    # 使用YAML配置文件
    basic_json, image_info_list = word_to_json_basic(
        input_path="/home/lnp/Multimodal-Analysis/tests/test1.docx"
    )

    # 保存基础JSON
    with open("/home/lnp/Multimodal-Analysis/tests/test2.json", 'w', encoding='utf-8') as f:
        json.dump(basic_json, f, ensure_ascii=False, indent=2)

    print(f"基础转换耗时: {time.time() - start:.2f} 秒")

    # # 第二步：处理图片（独立进行）
    # start = time.time()


    # # 使用YAML配置文件
    # processed_images = process_images(
    #     image_info_list,
    #     config_path="/home/huyixin/Multimodal-Analysis-latest/config/apikey.yaml",  # 配置文件路径
    #     model_name="Qwen2.5-vl-7b"     # 用于图片解析的模型
    # )

    # # 保存处理后的图片信息
    # with open("/home/huyixin/Multimodal-Analysis-new/results/image_info_processed.json", 'w', encoding='utf-8') as f:
    #     json.dump(processed_images, f, ensure_ascii=False, indent=2)

    # print(f"图片处理耗时: {time.time() - start:.2f} 秒")