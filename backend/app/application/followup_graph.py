"""One bounded LangGraph run per submitted recording.

Waiting states and prior runs are persisted by the application in PostgreSQL.
There is no sleeping worker and no in-memory-only conversation state.
"""
from typing import TypedDict
from langgraph.graph import StateGraph, START, END


class FollowupState(TypedDict, total=False):
    frames: list[dict]
    target: str
    task: str
    assessments: list[dict]
    decision: dict
    status: str
    question: str


def build_followup_graph(vision, decision_maker):
    def inspect(state):
        frames = state['frames']
        if len(frames) > 8:
            frames = [frames[round(i * (len(frames) - 1) / 7)] for i in range(8)]
        context = {'keyword': state.get('target', 'объект проверки'),
                   'statement': 'Оцени только видимость указанной цели. По кадрам нельзя установить движение или исправность.'}
        return {'assessments': [vision.evaluate(frame['file_key'], frame['requested_timestamp_seconds'], context)
                                for frame in frames]}

    def choose(state):
        facts = {'task': state.get('task'), 'target': state.get('target'),
                 'assessments': [{'timestamp': f['requested_timestamp_seconds'], 'status': f['status'],
                                  'evidence': f['evidence'][:500]} for f in state['assessments']]}
        if not state['assessments']:
            return {'decision': {'action': 'request_more_material', 'reason': 'В дополнительной записи нет кадров.'}}
        return {'decision': decision_maker.decide(facts)}

    def validate(state):
        decision = state['decision']
        if decision.get('action') not in ('request_more_material', 'request_human_review'):
            raise ValueError('Агент выбрал недопустимое действие')
        visible = {f['requested_timestamp_seconds'] for f in state['assessments'] if f['status'] == 'visible'}
        # A model cannot close a question. Even a positive decision needs a human.
        action = decision['action']
        if action == 'request_human_review' and len(visible) < 2:
            action = 'request_more_material'
        return {'decision': {**decision, 'action': action}}

    def ask_more(state):
        return {'status': 'waiting_material',
                'question': state.get('task', 'Покажите объект с другого ракурса.')}

    def human_review(state):
        return {'status': 'needs_review',
                'question': 'Просмотрите видеоответ целиком. Достаточно ли материалов для проверки?'}

    graph = StateGraph(FollowupState)
    graph.add_node('inspect_frames', inspect)
    graph.add_node('choose_action', choose)
    graph.add_node('validate_action', validate)
    graph.add_edge(START, 'inspect_frames')
    graph.add_edge('inspect_frames', 'choose_action')
    graph.add_edge('choose_action', 'validate_action')
    graph.add_node('request_material', ask_more)
    graph.add_node('request_review', human_review)
    graph.add_conditional_edges('validate_action', lambda state: state['decision']['action'],
        {'request_more_material': 'request_material', 'request_human_review': 'request_review'})
    graph.add_edge('request_material', END)
    graph.add_edge('request_review', END)
    return graph.compile()
