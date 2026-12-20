"""Evaluate retrieval only; expected_fact is not automatically checked."""
import argparse
import json
from pathlib import Path

from app.application.documentation import SearchDocumentation
from app.bootstrap import build_documentation_index


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('questions', type=Path)
    parser.add_argument('--model-id', required=True)
    parser.add_argument('--document-version', required=True)
    parser.add_argument('--limit', type=int, default=3)
    args = parser.parse_args()
    questions = json.loads(args.questions.read_text(encoding='utf-8'))
    search = SearchDocumentation(build_documentation_index())
    rows = []
    for question in questions:
        hits = search(question['query'], args.model_id, args.document_version, args.limit)
        retrieved = [hit.chunk.section_id for hit in hits]
        relevant = set(question['relevant_sections'])
        recall = len(set(retrieved) & relevant) / len(relevant)
        rows.append({'query': question['query'], 'retrieved': retrieved, 'expected': sorted(relevant), 'recall': recall})
    print(json.dumps({'limit': args.limit, 'mean_recall': sum(row['recall'] for row in rows) / len(rows), 'questions': rows}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
