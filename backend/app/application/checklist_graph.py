"""One observation, at most two retrievals. No model decision can approve an inspection."""
from typing import TypedDict, Callable

from langgraph.graph import START, END, StateGraph
from pydantic import TypeAdapter

from app.domain.demo_actions import propose_demo_action
from app.domain.task_answers import ResponseKind


class Plan(TypedDict, total=False):
    report: Callable[[str], None]
    observation: dict
    model_id: str
    version: str
    sources: list
    attempts: int
    proposal: dict


def build_checklist_graph(index, writer):
    def search(state):
        state['report']('retrieving_documents')
        obs = state['observation']
        retry = bool(state.get('attempts'))
        query = (obs.get('full_statement') or obs['statement']) if retry else (
            f"{obs.get('target') or ''}. {obs['statement']}")
        hits = index.search(query, state['model_id'], state['version'], 6 if retry else 3)
        sources = {s.section_id: s for s in state.get('sources', [])}
        sources.update({hit.chunk.section_id: hit.chunk for hit in hits})
        return {'sources': list(sources.values()), 'attempts': 2 if retry else 1}

    def plan(state):
        state['report']('generating_checklist')
        obs, sources = state['observation'], state['sources']
        if not sources:
            if state['attempts'] == 1:
                return {'proposal': {'response_kind': 'search'}}
            raise ValueError('Не найдены требования выбранного профиля; сначала проиндексируйте регламент')
        try:
            proposal = propose_demo_action(obs, sources)
        except ValueError:
            if state['attempts'] == 1:
                return {'proposal': {'response_kind': 'search'}}
            raise
        if proposal is None:
            proposal = writer.propose(obs, sources)
        kind = proposal.get('response_kind')
        if kind == 'search':
            if state['attempts'] == 1:
                return {'proposal': proposal}
            raise ValueError('После повторного поиска нет подходящего основания для задания')
        if not kind:
            kind = 'verification'
        return {'proposal': {**proposal, 'response_kind': TypeAdapter(ResponseKind).validate_python(kind)}}

    graph = StateGraph(Plan)
    graph.add_node('search', search)
    graph.add_node('plan', plan)
    graph.add_edge(START, 'search')
    graph.add_edge('search', 'plan')
    graph.add_conditional_edges('plan', lambda s: 'search' if s['proposal']['response_kind'] == 'search' else END)
    return graph.compile()
