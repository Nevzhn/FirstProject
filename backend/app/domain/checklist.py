from app.domain.event_observations import event_kind, target_group

DEMO_PROFILE = 'DEMO-HINGE-01@1.0'


def validate_profile(profile: str | None) -> None:
    if profile is not None and profile != DEMO_PROFILE:
        raise ValueError(f'Поддерживается только учебный профиль {DEMO_PROFILE}')


def observations_for_checklist(result, limit: int = 8) -> tuple[list[dict], bool]:
    observations = []
    events = result.event_observations or []
    if events:
        grouped = {}
        for event in events:
            key = (target_group(event.get('keyword', '')), event['statement'], event['statement_start_seconds'], event['statement_end_seconds'])
            if key not in grouped:
                grouped[key] = {**event, 'frame_assessments': list(event['frame_assessments']), 'event_ids': [event['event_id']]}
            else:
                grouped[key]['event_ids'].append(event['event_id'])
                grouped[key]['frame_assessments'].extend(event['frame_assessments'])
        for event in grouped.values():
            unique_frames = {f['file_key']: f for f in event['frame_assessments']}
            center = event.get('start_seconds', event['statement_start_seconds'])
            frames = sorted(unique_frames.values(), key=lambda f: (f['status'] != 'visible',
                            abs(f['requested_timestamp_seconds'] - center) if center is not None else 0))[:3]
            observations.append({'id': event['event_id'], 'event_ids': event['event_ids'],
                                 'statement_kind': event.get('statement_kind', 'unclassified'),
                                 'full_statement': event.get('full_statement', event['statement']),
                                 'target': event.get('keyword'), 'event_kind': event_kind(event.get('keyword', '')), 'statement': event['statement'],
                                 'start_seconds': event['statement_start_seconds'],
                                 'end_seconds': event['statement_end_seconds'],
                                 'visual_status': event['status'],
                                 'frame_evidence': [{'file_key': f['file_key'], 'timestamp': f['requested_timestamp_seconds'],
                                                     'status': f['status'], 'evidence': f['evidence'][:300]} for f in frames]})
    else:
        for i, segment in enumerate((result.transcription or {}).get('segments', [])):
            observations.append({'id': f'speech_{i:04d}', 'statement': segment['text'],
                                 'start_seconds': segment['start_seconds'], 'end_seconds': segment['end_seconds'],
                                 'visual_status': 'not_assessed', 'frame_evidence': []})
        if not observations:
            observations = [{'id': f'frame_{i:04d}', 'statement': frame['description'],
                             'visual_status': 'model_description',
                             'frame_evidence': [{'file_key': frame['file_key'], 'timestamp': frame['requested_timestamp_seconds']}]} for i, frame in enumerate(result.visual_observations or [])]
    return observations[:limit], len(observations) > limit
