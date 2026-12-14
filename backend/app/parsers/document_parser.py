"""Local-only text extraction. No model calls, URL fetching, macros or embedded-code execution."""
import io
import json
from pathlib import Path
import sys
import zipfile

MAX_CHARS = 200_000
MAX_PDF_PAGES = 100


class ParseFailure(Exception):
    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable


def validate_binary(raw, kind):
    if kind == 'pdf':
        if not raw.startswith(b'%PDF-'):
            raise ParseFailure('文件内容不是有效的PDF格式')
        return
    if kind != 'docx' or not raw.startswith(b'PK\x03\x04'):
        raise ParseFailure('文件内容不是有效的DOCX格式')
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as package:
            entries = package.infolist()
            names = {item.filename for item in entries}
            if not {'word/document.xml', '[Content_Types].xml'} <= names:
                raise ParseFailure('DOCX缺少必要的正文结构')
            if len(entries) > 2000 or sum(item.file_size for item in entries) > 50*1024*1024:
                raise ParseFailure('DOCX展开内容过大，请精简文件后重试')
            for item in entries:
                if (item.flag_bits & 1 or 'vbaproject' in item.filename.lower()
                        or '..' in item.filename.split('/') or '\\' in item.filename):
                    raise ParseFailure('不支持加密、宏或异常结构的DOCX')
    except zipfile.BadZipFile:
        raise ParseFailure('DOCX压缩结构损坏') from None


def extract(raw, kind):
    validate_binary(raw, kind)
    chunks, total = [], 0

    def add_text(text, location):
        nonlocal total
        total += len(text)
        if total > MAX_CHARS:
            raise ParseFailure('提取正文超过200000字符，请拆分文件')
        if not text.strip():
            return
        for offset in range(0, len(text), 1000):
            chunks.append({'content': text[offset:offset+1000], 'locator': {
                **location, 'start': offset, 'end': min(offset+1000, len(text)), 'order': len(chunks),
            }})

    try:
        if kind == 'pdf':
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw))
            if reader.is_encrypted:
                raise ParseFailure('不支持加密PDF，请上传未加密版本')
            if len(reader.pages) > MAX_PDF_PAGES:
                raise ParseFailure(f'PDF不能超过{MAX_PDF_PAGES}页，请拆分文件')
            for page_number, page in enumerate(reader.pages, 1):
                for paragraph, line in enumerate((page.extract_text() or '').splitlines(), 1):
                    add_text(line, {'page': page_number, 'paragraph': paragraph})
        else:
            from docx import Document
            from docx.table import Table
            from docx.text.paragraph import Paragraph
            document = Document(io.BytesIO(raw))
            paragraph, table_number = 0, 0

            def blocks(container, location, depth=0):
                nonlocal paragraph, table_number
                if depth > 8:
                    raise ParseFailure('DOCX表格嵌套过深，请简化文件')
                for block in container.iter_inner_content():
                    if isinstance(block, Paragraph):
                        paragraph += 1
                        add_text(block.text, {**location, 'paragraph': paragraph})
                    elif isinstance(block, Table):
                        table_number += 1
                        table_id = table_number
                        for row_number, row in enumerate(block.rows, 1):
                            seen = set()
                            for cell_number, cell in enumerate(row.cells, 1):
                                if cell._tc in seen:
                                    continue
                                seen.add(cell._tc)
                                blocks(cell, {'table': table_id, 'row': row_number,
                                              'cell': cell_number}, depth+1)
            blocks(document, {})
    except ParseFailure:
        raise
    except ImportError:
        raise ParseFailure('解析组件未安装，请安装项目依赖后重试', retryable=True) from None
    except Exception:
        raise ParseFailure('文件无法解析，可能已损坏，请检查原文件') from None
    if not chunks:
        raise ParseFailure('未提取到文字；扫描PDF需要先进行OCR，本系统暂不支持OCR')
    return chunks


def main():
    try:
        kind, path = sys.argv[1:3]
        raw = Path(path).read_bytes()
        if len(raw) > 20*1024*1024:
            raise ParseFailure('文件不能超过20MB')
        print(json.dumps({'ok': True, 'chunks': extract(raw, kind)}, ensure_ascii=True))
    except ParseFailure as error:
        print(json.dumps({'ok': False, 'error': str(error), 'retryable': error.retryable}, ensure_ascii=True))
    except Exception:
        print(json.dumps({'ok': False, 'error': '暂时无法读取原文件，请稍后重试', 'retryable': True}))


if __name__ == '__main__':
    main()
