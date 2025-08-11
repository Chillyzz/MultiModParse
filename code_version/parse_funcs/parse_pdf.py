import copy
import json
import os
import sys
from pathlib import Path
import logging
import base64

from mineru.cli.common import convert_pdf_bytes_to_bytes_by_pypdfium2, prepare_env, read_fn
from mineru.data.data_reader_writer import FileBasedDataWriter
from mineru.utils.draw_bbox import draw_layout_bbox, draw_span_bbox
from mineru.utils.enum_class import MakeMode
from mineru.backend.vlm.vlm_analyze import doc_analyze as vlm_doc_analyze
from mineru.backend.pipeline.pipeline_analyze import doc_analyze as pipeline_doc_analyze
from mineru.backend.pipeline.pipeline_middle_json_mkcontent import union_make as pipeline_union_make
from mineru.backend.pipeline.model_json_to_middle_json import result_to_middle_json as pipeline_result_to_middle_json
from mineru.backend.vlm.vlm_middle_json_mkcontent import union_make as vlm_union_make
from mineru.utils.models_download_utils import auto_download_and_get_model_root_path

logger = logging.getLogger("pdf_parser")

def do_parse(
    output_dir,  # Output directory for storing parsing results
    pdf_file_names: list[str],  # List of PDF file names to be parsed
    pdf_bytes_list: list[bytes],  # List of PDF bytes to be parsed
    p_lang_list: list[str],  # List of languages for each PDF, default is 'ch' (Chinese)
    backend="pipeline",  # The backend for parsing PDF, default is 'pipeline'
    parse_method="auto",  # The method for parsing PDF, default is 'auto'
    formula_enable=False,  # Enable formula parsing
    table_enable=False,  # Enable table parsing
    server_url=None,  # Server URL for vlm-sglang-client backend
    f_draw_layout_bbox=True,  # Whether to draw layout bounding boxes
    f_draw_span_bbox=True,  # Whether to draw span bounding boxes
    f_dump_md=True,  # Whether to dump markdown files
    f_dump_middle_json=True,  # Whether to dump middle JSON files
    f_dump_model_output=True,  # Whether to dump model output files
    f_dump_orig_pdf=True,  # Whether to dump original PDF files
    f_dump_content_list=True,  # Whether to dump content list files
    f_make_md_mode=MakeMode.MM_MD,  # The mode for making markdown content, default is MM_MD
    start_page_id=0,  # Start page ID for parsing, default is 0
    end_page_id=None,  # End page ID for parsing, default is None (parse all pages until the end of the document)
):

    if backend == "pipeline":
        for idx, pdf_bytes in enumerate(pdf_bytes_list):
            new_pdf_bytes = convert_pdf_bytes_to_bytes_by_pypdfium2(pdf_bytes, start_page_id, end_page_id)
            pdf_bytes_list[idx] = new_pdf_bytes

        infer_results, all_image_lists, all_pdf_docs, lang_list, ocr_enabled_list = pipeline_doc_analyze(pdf_bytes_list, p_lang_list, parse_method=parse_method, formula_enable=formula_enable,table_enable=table_enable)

        for idx, model_list in enumerate(infer_results):
            model_json = copy.deepcopy(model_list)
            pdf_file_name = pdf_file_names[idx]
            local_image_dir, local_md_dir = prepare_env(output_dir, pdf_file_name, parse_method)
            image_writer, md_writer = FileBasedDataWriter(local_image_dir), FileBasedDataWriter(local_md_dir)

            images_list = all_image_lists[idx]
            pdf_doc = all_pdf_docs[idx]
            _lang = lang_list[idx]
            _ocr_enable = ocr_enabled_list[idx]
            middle_json = pipeline_result_to_middle_json(model_list, images_list, pdf_doc, image_writer, _lang, _ocr_enable, formula_enable)

            pdf_info = middle_json["pdf_info"]

            pdf_bytes = pdf_bytes_list[idx]
            if f_draw_layout_bbox:
                draw_layout_bbox(pdf_info, pdf_bytes, local_md_dir, f"{pdf_file_name}_layout.pdf")

            if f_draw_span_bbox:
                draw_span_bbox(pdf_info, pdf_bytes, local_md_dir, f"{pdf_file_name}_span.pdf")

            if f_dump_orig_pdf:
                md_writer.write(
                    f"{pdf_file_name}_origin.pdf",
                    pdf_bytes,
                )

            if f_dump_md:
                image_dir = str(os.path.basename(local_image_dir))
                md_content_str = pipeline_union_make(pdf_info, f_make_md_mode, image_dir)
                md_writer.write_string(
                    f"{pdf_file_name}.md",
                    md_content_str,
                )

            if f_dump_content_list:
                image_dir = str(os.path.basename(local_image_dir))
                content_list = pipeline_union_make(pdf_info, MakeMode.CONTENT_LIST, image_dir)
                md_writer.write_string(
                    f"{pdf_file_name}_content_list.json",
                    json.dumps(content_list, ensure_ascii=False, indent=4),
                )

            if f_dump_middle_json:
                md_writer.write_string(
                    f"{pdf_file_name}_middle.json",
                    json.dumps(middle_json, ensure_ascii=False, indent=4),
                )

            if f_dump_model_output:
                md_writer.write_string(
                    f"{pdf_file_name}_model.json",
                    json.dumps(model_json, ensure_ascii=False, indent=4),
                )

            logger.info(f"local output dir is {local_md_dir}")
    else:
        if backend.startswith("vlm-"):
            backend = backend[4:]

        f_draw_span_bbox = False
        parse_method = "vlm"
        for idx, pdf_bytes in enumerate(pdf_bytes_list):
            pdf_file_name = pdf_file_names[idx]
            pdf_bytes = convert_pdf_bytes_to_bytes_by_pypdfium2(pdf_bytes, start_page_id, end_page_id)
            local_image_dir, local_md_dir = prepare_env(output_dir, pdf_file_name, parse_method)
            image_writer, md_writer = FileBasedDataWriter(local_image_dir), FileBasedDataWriter(local_md_dir)
            middle_json, infer_result = vlm_doc_analyze(pdf_bytes, image_writer=image_writer, backend=backend, server_url=server_url)

            pdf_info = middle_json["pdf_info"]

            if f_draw_layout_bbox:
                draw_layout_bbox(pdf_info, pdf_bytes, local_md_dir, f"{pdf_file_name}_layout.pdf")

            if f_draw_span_bbox:
                draw_span_bbox(pdf_info, pdf_bytes, local_md_dir, f"{pdf_file_name}_span.pdf")

            if f_dump_orig_pdf:
                md_writer.write(
                    f"{pdf_file_name}_origin.pdf",
                    pdf_bytes,
                )

            if f_dump_md:
                image_dir = str(os.path.basename(local_image_dir))
                md_content_str = vlm_union_make(pdf_info, f_make_md_mode, image_dir)
                md_writer.write_string(
                    f"{pdf_file_name}.md",
                    md_content_str,
                )

            if f_dump_content_list:
                image_dir = str(os.path.basename(local_image_dir))
                content_list = vlm_union_make(pdf_info, MakeMode.CONTENT_LIST, image_dir)
                md_writer.write_string(
                    f"{pdf_file_name}_content_list.json",
                    json.dumps(content_list, ensure_ascii=False, indent=4),
                )

            if f_dump_middle_json:
                md_writer.write_string(
                    f"{pdf_file_name}_middle.json",
                    json.dumps(middle_json, ensure_ascii=False, indent=4),
                )

            if f_dump_model_output:
                model_output = ("\n" + "-" * 50 + "\n").join(infer_result)
                md_writer.write_string(
                    f"{pdf_file_name}_model_output.txt",
                    model_output,
                )

            logger.info(f"local output dir is {local_md_dir}")


def mineru_parse_doc(
        path_list: list[Path],
        output_dir,
        lang="ch",
        backend="pipeline",
        method="auto",
        server_url=None,
        start_page_id=0,
        end_page_id=None,
        formula_enable=False,
        table_enable=False,
):
    """
        Parameter description:
        path_list: List of document paths to be parsed, can be PDF or image files.
        output_dir: Output directory for storing parsing results.
        lang: Language option, default is 'ch', optional values include['ch', 'ch_server', 'ch_lite', 'en', 'korean', 'japan', 'chinese_cht', 'ta', 'te', 'ka']。
            Input the languages in the pdf (if known) to improve OCR accuracy.  Optional.
            Adapted only for the case where the backend is set to "pipeline"
        backend: the backend for parsing pdf:
            pipeline: More general.
            vlm-transformers: More general.
            vlm-sglang-engine: Faster(engine).
            vlm-sglang-client: Faster(client).
            without method specified, pipeline will be used by default.
        method: the method for parsing pdf:
            auto: Automatically determine the method based on the file type.
            txt: Use text extraction method.
            ocr: Use OCR method for image-based PDFs.
            Without method specified, 'auto' will be used by default.
            Adapted only for the case where the backend is set to "pipeline".
        server_url: When the backend is `sglang-client`, you need to specify the server_url, for example:`http://127.0.0.1:30000`
        start_page_id: Start page ID for parsing, default is 0
        end_page_id: End page ID for parsing, default is None (parse all pages until the end of the document)
    """
    try:
        file_name_list = []
        pdf_bytes_list = []
        lang_list = []
        for path in path_list:
            file_name = str(Path(path).stem)
            pdf_bytes = read_fn(path)
            file_name_list.append(file_name)
            pdf_bytes_list.append(pdf_bytes)
            lang_list.append(lang)
        do_parse(
            output_dir=output_dir,
            pdf_file_names=file_name_list,
            pdf_bytes_list=pdf_bytes_list,
            p_lang_list=lang_list,
            backend=backend,
            parse_method=method,
            server_url=server_url,
            start_page_id=start_page_id,
            end_page_id=end_page_id,
            formula_enable=formula_enable,
            table_enable=table_enable,
        )
    except Exception as e:
        logger.exception(e)


def parse_pdf(
    pdf_file_path: str,
    output_dir: str = None,
    backend: str = "pipeline",
    method: str = "txt",
    lang: str = "ch",
    formula_enable: bool = False,
    table_enable: bool = False,
    server_url: str = None,
    start_page_id: int = 0,
    end_page_id: int = None,
    model_source: str = "modelscope"
):
    """
    使用MinerU解析PDF文件
    
    Args:
        pdf_file_path: PDF文件路径
        output_dir: 输出目录，如果为None则使用默认目录
        backend: 后端类型，默认为"pipeline"
        method: 解析方法，默认为"txt"
        lang: 语言设置，默认为"ch"
        formula_enable: 是否启用公式解析
        table_enable: 是否启用表格解析
        server_url: 服务器URL（用于vlm-sglang-client后端）
        start_page_id: 开始页面ID
        end_page_id: 结束页面ID
        model_source: 模型源，默认为"modelscope"
    
    Returns:
        dict: content_list.json文件的内容
    """
    try:
        # 设置模型源环境变量
        os.environ['MINERU_MODEL_SOURCE'] = model_source
        
        # 验证文件存在
        pdf_path = Path(pdf_file_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF文件不存在: {pdf_file_path}")
        
        # 设置输出目录
        if output_dir is None:
            output_dir = os.path.join(os.path.dirname(pdf_file_path), "mineru_output")
        
        # 确保输出目录存在
        os.makedirs(output_dir, exist_ok=True)
        
        # 调用MinerU解析函数
        mineru_parse_doc(
            path_list=[pdf_path],
            output_dir=output_dir,
            lang=lang,
            backend=backend,
            method=method,
            server_url=server_url,
            start_page_id=start_page_id,
            end_page_id=end_page_id,
            formula_enable=formula_enable,
            table_enable=table_enable,
        )
        
        # 构建结果文件路径
        file_name = pdf_path.stem
        result_dir = os.path.join(output_dir, file_name, "txt")
        
        # 读取content_list.json文件
        content_list_path = os.path.join(result_dir, f"{file_name}_content_list.json")
        if os.path.exists(content_list_path):
            with open(content_list_path, 'r', encoding='utf-8') as f:
                content_list = json.load(f)
            logger.info(f"成功读取content_list文件: {content_list_path}")
            return content_list
        else:
            logger.warning(f"content_list文件不存在: {content_list_path}")
            return {}
        
    except Exception as e:
        logger.exception(e)
        return {
            "error": str(e),
            "message": f"PDF解析失败: {str(e)}"
        }


class PDFAnalyzer:
    """PDF分析器类，用于兼容现有代码"""
    
    def __init__(self, file_path: str, temp_dir: str):
        self.file_path = file_path
        self.temp_dir = temp_dir

    def analyze_document(self):
        """分析PDF文档，返回两个JSON：基础内容和图片详细信息"""
        # 调用MinerU解析PDF
        content_list = parse_pdf(
            pdf_file_path=self.file_path,
            output_dir=self.temp_dir,
            backend="pipeline",
            method="txt",
            formula_enable=False,
            table_enable=False
        )
        
        # 获取PDF文件名（不带扩展名）作为标题
        title = Path(self.file_path).stem
        
        # 图片保存的目录
        image_dir = os.path.join(self.temp_dir, title, "txt")
        
        # 初始化结果结构
        content = []  # 内容列表
        image_info_list = []  # 图片详细信息列表
        image_index = 0  # 图片索引计数器
        
        # 处理解析结果
        if isinstance(content_list, list):
            for item in content_list:
                if isinstance(item, dict):
                    item_type = item.get("type", "")
                    
                    # 处理文本内容
                    if item_type == "text":
                        # 提取文本内容，忽略text_level等元数据
                        text_content = item.get("text", "")
                        if text_content.strip():  # 忽略空文本
                            content.append({
                                "type": "text",
                                "content": text_content
                            })
                    
                    # 处理图片内容
                    elif item_type == "image":
                        # 获取图片文件名
                        image_filename = item.get("img_path", "")
                        
                        # 构建图片完整路径
                        image_path = os.path.join(image_dir, image_filename)
                        
                        # 创建图片占位符
                        content.append({
                            "type": "image",
                            "name": f"#/pictures/{image_index}",
                            "description": "[待生成]"
                        })
                        
                        # 创建图片详细信息
                        if image_filename and os.path.exists(image_path):
                            try:
                                # 读取图片并转换为base64
                                with open(image_path, "rb") as img_file:
                                    img_data = img_file.read()
                                    base64_data = base64.b64encode(img_data).decode("utf-8")
                                    
                                    # 确定MIME类型
                                    ext = os.path.splitext(image_filename)[1].lower()
                                    mime_type = "image/jpeg"
                                    if ext == ".png":
                                        mime_type = "image/png"
                                    elif ext == ".gif":
                                        mime_type = "image/gif"
                                    
                                    # 添加到图片信息列表
                                    image_info_list.append({
                                        "type": "image",
                                        "name": f"#/pictures/{image_index}",
                                        "uri": f"data:{mime_type};base64,{base64_data}",
                                        "description": "[待生成]"
                                    })
                            except Exception as e:
                                print(f"处理图片失败: {image_path}, 错误: {str(e)}")
                        else:
                            print(f"图片文件不存在: {image_path}")
                        
                        # 增加图片索引
                        image_index += 1
                    
                    
        
        # 构建最终输出结构
        basic_json = {
            "title": title,
            "content": content
        }
        
        return basic_json, image_info_list
        
    # def analyze_document(self):
    #     """分析PDF文档，返回content_list.json的内容，并分离图片信息"""
    #     result = parse_pdf(
    #         pdf_file_path=self.file_path,
    #         output_dir=self.temp_dir,
    #         backend="pipeline",
    #         method="txt",
    #         formula_enable=False,
    #         table_enable=False
    #     )
        
    #     # 分离图片和其他内容
    #     if isinstance(result, list):
    #         basic_json = []
    #         image_info_json = []
            
    #         for item in result:
    #             if isinstance(item, dict):
    #                 if item.get("type") == "image":
    #                     # 只有图片内容放入image_info_json
    #                     image_info_json.append(item)
    #                 else:
    #                     # 其他所有类型（text、table等）都放入basic_json
    #                     basic_json.append(item)
            
    #         return basic_json, image_info_json
        
    #     return result, []



# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))



def test_pdf_parsing():
    """测试PDF解析功能，按照parse_doc的调用方式"""
    
    # 输入文件路径
    input_file = "/home/huyixin/Multimodal-Analysis-dev_download/multimodal_analysis/tmp/KCL LawAgent产品说明文档 (1).pdf"
    
    # 输出目录
    output_dir = "/home/huyixin/Multimodal-Analysis-latest/results"
    
    # 检查输入文件是否存在
    if not os.path.exists(input_file):
        print(f"错误：输入文件不存在 {input_file}")
        return
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    print(f"开始解析PDF文件: {input_file}")
    print(f"输出目录: {output_dir}")
    
    try:
        
        analyzer = PDFAnalyzer(input_file, output_dir)
        
        # 执行文档分析，获取分离后的内容
        basic_json, image_info_json = analyzer.analyze_document()
        
        # 打印结果
        print("\n=== 解析结果 ===")
        print("解析成功！")
        print(f"文本内容数量: {len(basic_json)}")
        print(f"图片信息数量: {len(image_info_json)}")
        
        # 创建保存目录
        save_dir = os.path.join(output_dir, 'txt', "parsed_results")
        os.makedirs(save_dir, exist_ok=True)
        
        # 保存basic_json到文件
        basic_json_file = os.path.join(save_dir, "basic_json.json")
        with open(basic_json_file, 'w', encoding='utf-8') as f:
            json.dump(basic_json, f, ensure_ascii=False, indent=2)
        print(f"basic_json已保存到: {basic_json_file}")
        
        # 保存image_info_json到文件
        image_info_json_file = os.path.join(save_dir, "image_info_json.json")
        with open(image_info_json_file, 'w', encoding='utf-8') as f:
            json.dump(image_info_json, f, ensure_ascii=False, indent=2)
        print(f"image_info_json已保存到: {image_info_json_file}")
        
        # # 显示部分文本内容预览
        # if basic_json:
        #     print("\n=== 部分文本内容预览 ===")
        #     for i, item in enumerate(basic_json[:3]):
        #         if isinstance(item, dict):
        #             text_content = item.get("text", "")[:100] + "..." if len(item.get("text", "")) > 100 else item.get("text", "")
        #             text_level = item.get("text_level", "")
        #             page_idx = item.get("page_idx", 0)
        #             print(f"[{i+1}] 页面: {page_idx}, 层级: {text_level}, 内容: {text_content}")
                
        # # 显示部分其他内容预览（图片、表格、公式等）
        # if image_info_json:
        #     print("\n=== 部分其他内容预览（图片、表格、公式等）===")
        #     for i, item in enumerate(image_info_json[:5]):
        #         item_type = item.get("type", "unknown")
        #         page_idx = item.get("page_idx", 0)
                
        #         if item_type == "image":
        #             img_path = item.get("img_path", "")
        #             caption = item.get("image_caption", [])
        #             print(f"[{i+1}] 类型: {item_type}, 页面: {page_idx}, 路径: {img_path}, 标题: {caption}")
        #         elif item_type == "table":
        #             table_caption = item.get("table_caption", [])
        #             print(f"[{i+1}] 类型: {item_type}, 页面: {page_idx}, 标题: {table_caption}")
        #         elif item_type == "equation":
        #             print(f"[{i+1}] 类型: {item_type}, 页面: {page_idx}")
        #         else:
        #             print(f"[{i+1}] 类型: {item_type}, 页面: {page_idx}")
        
        print(f"\n所有结果已保存到目录: {save_dir}")
        
    except Exception as e:
        print(f"解析过程中发生错误: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_pdf_parsing()

"""
(mineru) stokou@debian01:~/Multimodal-Analysis$ python multimodal_analysis/consumer/parse_funcs/parse_pdf.py 
WARNING:sglang.srt.models.registry:Ignore import error when loading sglang.srt.models.gemma3n_audio. cannot import name 'Gemma3nAudioConfig' from 'transformers' (/home/stokou/.conda/envs/mineru/lib/python3.12/site-packages/transformers/__init__.py)
WARNING:sglang.srt.models.registry:Ignore import error when loading sglang.srt.models.gemma3n_causal. cannot import name 'Gemma3nTextConfig' from 'transformers' (/home/stokou/.conda/envs/mineru/lib/python3.12/site-packages/transformers/__init__.py)
WARNING:sglang.srt.models.registry:Ignore import error when loading sglang.srt.models.gemma3n_mm. cannot import name 'Gemma3nAudioConfig' from 'transformers' (/home/stokou/.conda/envs/mineru/lib/python3.12/site-packages/transformers/__init__.py)
WARNING:sglang.srt.models.registry:Ignore import error when loading sglang.srt.models.torch_native_llama. tensor model parallel group is not initialized
开始解析PDF文件: /home/stokou/Multimodal-Analysis/tests/demo1.pdf
输出目录: /home/stokou/Multimodal-Analysis/tests/output
2025-07-13 21:07:01.955 | INFO     | mineru.backend.pipeline.pipeline_analyze:doc_analyze:124 - Batch 1/1: 13 pages/13 pages
2025-07-13 21:07:01.956 | INFO     | mineru.backend.pipeline.pipeline_analyze:batch_image_analyze:187 - gpu_memory: 79 GB, batch_ratio: 16
2025-07-13 21:07:01.956 | INFO     | mineru.backend.pipeline.model_init:__init__:137 - DocAnalysis init, this may take some times......
Downloading Model from https://www.modelscope.cn to directory: /home/stokou/.cache/modelscope/hub/models/OpenDataLab/PDF-Extract-Kit-1.0
2025-07-13 21:07:04,967 - modelscope - INFO - Target directory already exists, skipping creation.
Downloading Model from https://www.modelscope.cn to directory: /home/stokou/.cache/modelscope/hub/models/OpenDataLab/PDF-Extract-Kit-1.0
2025-07-13 21:07:10,470 - modelscope - INFO - Target directory already exists, skipping creation.
Downloading Model from https://www.modelscope.cn to directory: /home/stokou/.cache/modelscope/hub/models/OpenDataLab/PDF-Extract-Kit-1.0
2025-07-13 21:07:13,176 - modelscope - INFO - Target directory already exists, skipping creation.
2025-07-13 21:07:17.120 | INFO     | mineru.backend.pipeline.model_init:__init__:182 - DocAnalysis init done!
2025-07-13 21:07:17.120 | INFO     | mineru.backend.pipeline.pipeline_analyze:custom_model_init:64 - model init cost: 15.16405725479126
Layout Predict: 100%|█████████████████████████████████████████████████████████████████████████████| 13/13 [00:01<00:00,  9.74it/s]
Downloading Model from https://www.modelscope.cn to directory: /home/stokou/.cache/modelscope/hub/models/OpenDataLab/PDF-Extract-Kit-1.0
2025-07-13 21:07:21,177 - modelscope - INFO - Target directory already exists, skipping creation.
Downloading Model from https://www.modelscope.cn to directory: /home/stokou/.cache/modelscope/hub/models/OpenDataLab/PDF-Extract-Kit-1.0
2025-07-13 21:07:23,997 - modelscope - INFO - Target directory already exists, skipping creation.
OCR-det ch: 100%|█████████████████████████████████████████████████████████████████████████████████| 69/69 [00:03<00:00, 20.10it/s]
Processing pages:   0%|                                                                                    | 0/13 [00:00<?, ?it/s]Downloading Model from https://www.modelscope.cn to directory: /home/stokou/.cache/modelscope/hub/models/OpenDataLab/PDF-Extract-Kit-1.0
2025-07-13 21:07:34,198 - modelscope - INFO - Target directory already exists, skipping creation.
Processing pages: 100%|███████████████████████████████████████████████████████████████████████████| 13/13 [00:05<00:00,  2.51it/s]
OCR-rec Predict: 100%|█████████████████████████████████████████████████████████████████████████████| 7/7 [00:00<00:00, 107.24it/s]
2025-07-13 21:07:37.374 | INFO     | __main__:do_parse:104 - local output dir is /home/stokou/Multimodal-Analysis/tests/output/demo1/txt
2025-07-13 21:07:37.377 | WARNING  | __main__:parse_pdf:300 - content_list文件不存在: /home/stokou/Multimodal-Analysis/tests/output/demo1/demo1_content_list.json

=== 解析结果 ===
解析成功！
结果类型: <class 'dict'>
结果键数量: 0
结果已保存到: /home/stokou/Multimodal-Analysis/tests/output/parsing_results.json
"""
