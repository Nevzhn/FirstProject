"""python -m app.cli.index_documents /data/documents/DEMO-HINGE-01_v1.md"""
import argparse
from pathlib import Path

from app.application.documentation import IndexDocumentation
from app.bootstrap import build_documentation_index
from app.infrastructure.retrieval.markdown import load_regulation


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('document', type=Path)
    args = parser.parse_args()
    chunks = load_regulation(args.document)
    count = IndexDocumentation(build_documentation_index())(chunks)
    print(f'Проиндексировано разделов: {count}; модель: {chunks[0].model_id}; версия: {chunks[0].document_version}')


if __name__ == '__main__':
    main()
