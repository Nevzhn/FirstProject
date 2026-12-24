from copy import deepcopy

from app.domain.checklist_view import group_checklist, checklist_summary


def example():
    item = {'action': 'Покажите крепление с другого ракурса.', 'status': 'недостаточно данных',
            'reason': 'Не удалось рассмотреть.', 'generator_model': 'demo-policy-v1',
            'proposal_origin': 'demo_policy', 'requirement_quote': 'Запросить другой ракурс.',
            'source': {'document_id': 'DEMO', 'document_version': '1.0', 'model_id': 'HINGE',
                       'section_id': '04', 'text': 'Источник'},
            'observation': {'id': 'event_0', 'start_seconds': 10, 'end_seconds': 12,
                            'frame_evidence': [{'file_key': 'frame_a'}]}}
    second = deepcopy(item)
    second['observation'] = {'id': 'event_1', 'start_seconds': 20, 'end_seconds': 25,
                             'frame_evidence': [{'file_key': 'frame_b'}]}
    return {'mode': 'rag_demo', 'items': [item, second], 'observations_truncated': False}


def test_grouping_preserves_all_original_evidence_without_mutation():
    data = example()
    original = deepcopy(data)
    grouped = group_checklist(data)
    assert len(grouped['items']) == 1
    details = grouped['items'][0]['details']
    assert [d['observation']['id'] for d in details] == ['event_0', 'event_1']
    assert details[1]['observation']['frame_evidence'][0]['file_key'] == 'frame_b'
    assert group_checklist(grouped) == grouped
    assert data == original


def test_summary_is_compact_and_retains_all_time_ranges():
    summary = checklist_summary('test', example(), '')
    assert len(summary['tasks']) == 1
    assert summary['tasks'][0]['observation_count'] == 2
    assert summary['tasks'][0]['time_ranges'] == [
        {'start_seconds': 10, 'end_seconds': 12}, {'start_seconds': 20, 'end_seconds': 25}]
    assert 'frame_evidence' not in str(summary)
    assert summary['details_url'] == '/inspections/test/checklist'


def test_different_sources_and_actions_are_not_merged():
    data = example()
    data['items'][1]['source']['document_version'] = '2.0'
    assert len(group_checklist(data)['items']) == 2


def test_summary_handles_missing_profile_and_legacy_results():
    assert checklist_summary('test', None, 'Старый результат')['message'] == 'Старый результат'
    data = {'mode': 'missing_profile', 'items': [], 'observations_truncated': False}
    assert 'профиль' in checklist_summary('test', data, '')['message']


def test_closed_followup_updates_task_but_does_not_hide_unresolved_work():
    from app.domain.checklist_view import add_followups_to_summary
    data = example()
    second = deepcopy(data['items'][0])
    second['action'] = 'Прослушайте звук'
    second['source']['section_id'] = '06'
    data['items'].append(second)
    summary = checklist_summary('parent', data, '')
    original = deepcopy(summary)
    state = {'id': 'question', 'inspection_id': 'parent', 'task_key': summary['tasks'][0]['task_key'],
             'task_number': 1, 'status': 'closed', 'latest_material_id': 'video', 'question': 'Подтверждено',
             'history': [{'human_review': True, 'comment': 'Винты хорошо видны', 'at': '2026-12-16'}]}
    result = add_followups_to_summary(summary, [state])
    assert result['tasks'][0]['resolved'] is True
    assert result['tasks'][0]['status'] == 'Материалы подтверждены человеком'
    assert result['tasks'][0]['initial_status'] == 'недостаточно данных'
    assert result['tasks'][0]['confirmation']['material_id'] == 'video'
    assert result['tasks'][1]['resolved'] is False
    assert result['tasks'][1]['response_supported'] is False
    assert result['progress'] == {'total': 2, 'resolved': 1, 'unresolved': 1,
                                  'awaiting_user': 0, 'processing': 0, 'unsupported': 1}
    assert result['requires_your_response'] is False
    assert result['all_tasks_resolved'] is False
    assert 'Осталось: 1' in result['message']
    assert summary == original
    # Association follows task identity, not its position in a list.
    summary['tasks'].reverse()
    assert add_followups_to_summary(summary, [state])['tasks'][1]['resolved'] is True
    state['history'] = []
    assert not any(t['resolved'] for t in add_followups_to_summary(summary, [state])['tasks'])
