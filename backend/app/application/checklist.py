from dataclasses import asdict, replace

from app.application.ports import DocumentationIndex, ChecklistWriter
from app.domain.checklist import validate_profile, observations_for_checklist
from app.application.checklist_graph import build_checklist_graph
from app.domain.checklist_view import group_checklist, checklist_text


class BuildChecklist:
    def __init__(self, index: DocumentationIndex, writer: ChecklistWriter):
        self.graph = build_checklist_graph(index, writer)

    def __call__(self, result, profile: str | None, report=lambda stage: None):
        validate_profile(profile)
        if profile is None:
            return replace(result, text='Профиль документации не выбран. Материалы обработаны; для чек-листа выберите учебный профиль DEMO-HINGE-01@1.0.',
                           checklist_data={'mode': 'missing_profile', 'profile': None, 'items': [], 'observations_truncated': False})
        model_id, version = profile.split('@')
        observations, truncated = observations_for_checklist(result)
        if not observations:
            observations = [{'id': 'missing_materials', 'statement': 'Недостаточно материалов для проверки. Как запросить недостающие данные?',
                             'visual_status': 'not_assessed', 'frame_evidence': []}]
        items = []
        for observation in observations:
            plan = self.graph.invoke({'observation': observation, 'model_id': model_id, 'version': version, 'report': report},
                                     config={'recursion_limit': 6})
            proposal, sources = plan['proposal'], plan['sources']
            allowed = {source.section_id: source for source in sources}
            if proposal.get('source_section_id') not in allowed:
                raise ValueError('Модель сослалась на пункт, которого не было в найденных источниках')
            if proposal.get('status') not in ('требуется проверка', 'недостаточно данных'):
                raise ValueError('Модель не может подтверждать ручную проверку')
            items.append({'observation': observation, 'status': proposal['status'], 'action': proposal['action'],
                          'reason': proposal['reason'], 'source': asdict(allowed[proposal['source_section_id']]),
                          'generator_model': proposal['model'], 'response_kind': proposal['response_kind'],
                          'proposal_origin': proposal.get('proposal_origin', 'llm'),
                          'requirement_quote': proposal.get('requirement_quote')})
        data = {'generation_review_required': True, 'mode': 'rag_demo', 'profile': profile, 'items': items, 'observations_truncated': truncated}
        data = group_checklist(data)
        return replace(result, text=checklist_text(data), checklist_data=data)
