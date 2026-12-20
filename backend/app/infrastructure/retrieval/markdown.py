"""Parser for our small controlled demo Markdown format, not a general document converter."""
import re
from pathlib import Path

from app.domain.documentation import DocumentChunk


def load_regulation(path: Path) -> list[DocumentChunk]:
    source = path.read_text(encoding='utf-8')
    def metadata(label):
        match = re.search(rf'^{label}:\s*(\S+)\s*$', source, flags=re.MULTILINE)
        if match is None:
            raise ValueError(f'В документе отсутствует поле {label}')
        return match.group(1)
    document_id, version, model_id = metadata('Документ'), metadata('Версия'), metadata('Модель')
    sections = re.split(r'^##\s+', source, flags=re.MULTILINE)[1:]
    result = []
    for section in sections:
        heading, _, body = section.partition('\n')
        match = re.fullmatch(r'(DEMO-\d+)\s+—\s+(.+)', heading.strip())
        if not match or not body.strip():
            raise ValueError('Ожидается раздел «## DEMO-NN — Название» с непустым текстом')
        section_id, title = match.groups()
        text = f'{heading.strip()}\n{body.strip()}'
        result.append(DocumentChunk(document_id, version, model_id, section_id, title, text, path.name))
    if not result:
        raise ValueError('Нет разделов для индексации')
    return result
