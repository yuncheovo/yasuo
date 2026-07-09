import zipfile
import math
from pathlib import Path


MIN_FILES_PER_ZIP = 100
MAX_FILES_PER_ZIP = 65535  # ZIP 格式单包条目上限（16 位计数）
DEFAULT_FILES_PER_ZIP = 5000


def compute_batch_sizes(total_files: int, files_per_zip: int) -> list[int]:
    """
    计算每个压缩包应包含的文件数。
    若会产生 3 个及以上压缩包，且最后一个尾包明显偏小，则合并为更少压缩包并均分，
    避免出现 part_003 只有几百个文件的情况（如 10740 个 → 2 包各 5370，而非 5000+5000+740）。
    """
    if total_files <= 0:
        return []

    total_zips = math.ceil(total_files / files_per_zip)
    remainder = total_files % files_per_zip

    if remainder == 0:
        return [files_per_zip] * total_zips

    small_tail_ratio = 0.25
    max_overflow_ratio = 1.10

    if total_zips >= 3 and remainder < files_per_zip * small_tail_ratio:
        fewer_zips = total_zips - 1
        per_zip = math.ceil(total_files / fewer_zips)
        max_allowed = min(
            math.ceil(files_per_zip * max_overflow_ratio),
            MAX_FILES_PER_ZIP,
        )
        if per_zip <= max_allowed:
            base = total_files // fewer_zips
            extra = total_files % fewer_zips
            return [base + (1 if i < extra else 0) for i in range(fewer_zips)]

    return [
        min(files_per_zip, total_files - i * files_per_zip)
        for i in range(total_zips)
    ]


def batch_compress_txt(source_folder, output_folder, files_per_zip=DEFAULT_FILES_PER_ZIP):
    """
    将指定文件夹中的 txt 文件按数量分批压缩成多个 zip 包
    :param source_folder: 存放 10w 个 txt 文件的源文件夹路径
    :param output_folder: 压缩后 zip 文件的输出文件夹路径
    :param files_per_zip: 每个压缩包包含的文件数量，默认为 5000，最大 65535
    """
    # 将路径转换为 Path 对象，方便操作
    source_path = Path(source_folder)
    output_path = Path(output_folder)
    
    # 确保输出目录存在，不存在则自动创建
    output_path.mkdir(parents=True, exist_ok=True)
    
    # 获取源文件夹下所有的 .txt 文件（只获取文件，不获取子文件夹）
    txt_files = [f for f in source_path.iterdir() if f.is_file() and f.suffix.lower() == '.txt']
    
    if not txt_files:
        print("源文件夹中没有找到任何 txt 文件！")
        return

    total_files = len(txt_files)
    batch_sizes = compute_batch_sizes(total_files, files_per_zip)
    total_zips = len(batch_sizes)

    size_desc = "+".join(str(n) for n in batch_sizes)
    print(
        f"共找到 {total_files} 个 txt 文件，每包上限 {files_per_zip}，"
        f"分为 {total_zips} 个压缩包（{size_desc}）。"
    )

    start_idx = 0
    for i, batch_size in enumerate(batch_sizes):
        batch_files = txt_files[start_idx : start_idx + batch_size]
        start_idx += batch_size
        
        # 定义当前压缩包的名称，例如 part_001.zip
        zip_name = f"part_{i+1:03d}.zip"
        zip_path = output_path / zip_name
        
        # 创建压缩包并写入文件
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for file in batch_files:
                # arcname=file.name 表示在压缩包内只保留文件名，不包含原文件夹的复杂路径
                zf.write(file, arcname=file.name)
        
        print(f"已生成压缩包：{zip_name} (包含 {len(batch_files)} 个文件)")

    print("所有文件压缩完成！")

if __name__ == "__main__":
    # 在这里修改你的实际文件夹路径
    SOURCE_DIR = r"D:\你的文件夹\10w_txt_files"  # 替换为你的源文件夹路径
    OUTPUT_DIR = r"D:\你的文件夹\output_zips"  # 替换为你想保存压缩包的输出路径
    BATCH_SIZE = DEFAULT_FILES_PER_ZIP  # 设置每个压缩包包含的文件数量
    
    batch_compress_txt(SOURCE_DIR, OUTPUT_DIR, BATCH_SIZE)