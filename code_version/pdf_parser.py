#!/usr/bin/env python3
import os
import json
import argparse
from pathlib import Path
from typing import Dict, List, Union, Optional
from abc import ABC, abstractmethod

from config import settings
from parse_funcs import parse_pdf

class BaseDocumentParser(ABC):
    """基础文档解析器（包含通用逻辑）"""
    def __init__(self):
        # self.supported_extensions = {'.pdf', '.docx', '.xlsx', '.xls'}
        self.supported_extensions = {'.pdf'}
        self.cancel_flag = False
    
    def is_supported(self, file_path: str) -> bool:
        """检查文件是否支持"""
        return Path(file_path).suffix.lower() in self.supported_extensions
    
    def parse_file(self, file_path: str) -> Dict:
        """
        解析单个文件
        返回: json解析结果
        """
        if self.cancel_flag:
            return {"success": False, "error": "Operation cancelled"}
        
        try:
            ext = Path(file_path).suffix.lower()
            
            if ext == '.pdf':
                basic_result, image_result = self.parse_pdf(file_path)
            # elif ext in ('.docx'):
            #     basic_result, image_result = self.parse_word(file_path)
            # elif ext in ('.xlsx', '.xls'):
            #     basic_result, image_result = self.parse_excel(file_path)
            else:
                raise ValueError(f"Unsupported file type: {ext}")
            
            return {
                "success": True,
                "data": basic_result,
                "image_data": image_result,
                "file": os.path.basename(file_path),
                "file_size": os.path.getsize(file_path)
            }
            
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "file": os.path.basename(file_path)
            }
    
    def parse_directory(self, dir_path: str, 
                      progress_callback: Optional[callable] = None) -> Dict[str, Dict]:
        """
        解析目录中的所有支持的文件
        参数:
            dir_path: 目录路径
            progress_callback: 进度回调函数 (current, total)
        返回: {
            "success": bool,
            "processed_files": int,
            "failed_files": int,
            "results": Dict[str, Dict],  # 文件名到结果的映射
            "errors": Dict[str, str]  # 文件名到错误信息的映射
        }
        """
        results = {}
        errors = {}
        file_list = []
        
        # 收集所有支持的文件
        for root, _, files in os.walk(dir_path):
            for file in files:
                file_path = os.path.join(root, file)
                if self.is_supported(file_path):
                    file_list.append(file_path)
        
        total_files = len(file_list)
        processed_files = 0
        failed_files = 0
        
        for i, file_path in enumerate(file_list):
            if self.cancel_flag:
                break
                
            file_name = os.path.basename(file_path)
            result = self.parse_file(file_path)
            
            if result["success"]:
                results[file_name] = result["data"]
            else:
                errors[file_name] = result["error"]
                failed_files += 1
            
            processed_files += 1
            
            if progress_callback:
                progress_callback(processed_files, total_files)
        
        return {
            "success": not self.cancel_flag,
            "processed_files": processed_files,
            "failed_files": failed_files,
            "results": results,
            "errors": errors
        }
    
    def parse_pdf(self, file_path: str) -> Dict:
        """解析PDF文件"""
        analyzer = parse_pdf.PDFAnalyzer(file_path, settings.TEMP_DIR)
        basic_json, image_info_json = analyzer.analyze_document()
        # 返回基础文本内容和图片信息
        return basic_json, image_info_json
    
    # def parse_word(self, file_path: str) -> Dict:
    #     """解析Word文件"""
    #     basic_json, image_info_list = parse_word.word_to_json_basic(
    #         input_path=file_path
    #     )
    #     return basic_json, image_info_list
    
    # def parse_excel(self, file_path: str) -> Dict:
    #     """解析Excel文件"""
    #     json_data, images_list = parse_excel.excel_to_json(file_path)
    #     return json_data, images_list

    def save_results(self, data: Union[Dict, List], output_path: str):
        """保存解析结果为JSON文件"""
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(os.path.join(output_path,"output.json"), 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def cancel(self):
        """取消解析操作"""
        self.cancel_flag = True

def main():
    # 设置命令行参数解析
    parser = argparse.ArgumentParser(description='文档解析工具')
    parser.add_argument('--path', type=str, help='要解析的文件或目录路径')
    parser.add_argument('--output', type=str, default='output', 
                       help='输出结果文件路径 (默认: output)')
    parser.add_argument('--verbose', action='store_true', 
                       help='显示详细输出')
    
    args = parser.parse_args()
    
    # 创建解析器实例
    doc_parser = BaseDocumentParser()
    
    # 定义进度回调
    def progress_callback(current, total):
        if args.verbose:
            print(f"\r进度: {current}/{total}", end="", flush=True)
    
    # 检查输入路径
    input_path = args.path
    if os.path.isfile(input_path):
        if doc_parser.is_supported(input_path):
            print(f"正在解析文件: {input_path}")
            result = doc_parser.parse_file(input_path)
            doc_parser.save_results(result, args.output)
            print(f"结果已保存到: {args.output}")
            
            if args.verbose:
                print("\n解析结果摘要:")
                print(f"文件: {result.get('file')}")
                print(f"状态: {'成功' if result['success'] else '失败'}")
                if not result['success']:
                    print(f"错误: {result.get('error')}")
                else:
                    print(f"数据大小: {len(result['data']) if result['data'] else 0}")
                    print(f"图片数量: {len(result['image_data']) if result['image_data'] else 0}")
        else:
            print(f"错误: 不支持的文件类型 {Path(input_path).suffix}")

    elif os.path.isdir(input_path):
        print(f"正在解析目录: {input_path}")
        results = doc_parser.parse_directory(input_path, progress_callback)
        doc_parser.save_results(results, args.output)
        print(f"\n结果已保存到: {args.output}")
        
        if args.verbose:
            print("\n解析结果摘要:")
            print(f"处理文件总数: {results['processed_files']}")
            print(f"成功文件数: {results['processed_files'] - results['failed_files']}")
            print(f"失败文件数: {results['failed_files']}")
            if results['failed_files'] > 0:
                print("\n失败文件详情:")
                for file, error in results['errors'].items():
                    print(f"- {file}: {error}")
    else:
        print(f"错误: 路径不存在 {input_path}")

if __name__ == '__main__':
    main()