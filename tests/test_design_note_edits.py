import json

from boxz.chat.conversation import ConversationState
from boxz.chat.conversation_engine import ConversationEngine
from boxz.plan.integration import PlannerAdapter


def test_replace_note_is_auditable_invalidates_confirmation_and_blocks_build(tmp_path):
    engine = ConversationEngine(planner=PlannerAdapter(workspace=tmp_path))
    engine.handle('A game where the player shoots blocks. Each bullet does one damage.')
    engine.handle('Actually, each bullet does two damage.')
    shown = engine.handle('show game specification')
    assert 'note-1' in shown.text and 'note-2' in shown.text
    engine.handle('confirm game specification')
    assert engine.state.design.confirmed_revision == 2
    reply = engine.handle('replace design note 2 with Each bullet does three damage.')
    assert reply.design_notebook['revision'] == 3
    assert reply.design_notebook['notes'][1]['withdrawn_by'] == 3
    assert reply.design_notebook['notes'][1]['text'].endswith('two damage.')
    assert reply.design_notebook['notes'][2]['text'] == 'Each bullet does three damage.'
    assert reply.design_notebook['confirmed_revision'] is None
    shown = engine.handle('show game specification')
    assert 'two damage' not in shown.text and 'three damage' in shown.text
    assert shown.game_specification['current_attributes'][0]['value'] == 3
    answer = engine.handle('What is the bullet damage in the game?')
    assert 'two damage' not in answer.text and 'three damage' in answer.text
    result = engine.handle('build it')
    assert result.reply.outcome == 'unsupported' and result.reply.run is None
    assert not list(tmp_path.iterdir())


def test_removal_restores_previous_value_and_keeps_history_across_roundtrip():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where each bullet does one damage.')
    engine.handle('Each bullet does two damage.')
    engine.handle('remove note-2')
    spec = engine.handle('show game specification').game_specification
    assert [a['value'] for a in spec['current_attributes']] == [1]
    assert spec['history'][0]['value'] == 2 and spec['history'][0]['withdrawn']
    restored = ConversationState.from_dict(json.loads(json.dumps(engine.state.to_dict())))
    assert restored.design.to_dict() == engine.state.design.to_dict()
    engine.handle('remove design note 1')
    assert engine.state.design.active  # Preserve the custom-build guard, even with no active notes.
    result = engine.handle('build it')
    assert result.reply.outcome == 'unsupported'
    assert not result.game_specification['requirements']


def test_bad_edits_do_not_change_or_become_notes_and_new_game_text_does_not_reset():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where a chef cooks meals for customers.')
    before = engine.state.design.to_dict()
    assert 'nothing changed' in engine.handle('remove note 89').text
    assert engine.state.design.to_dict() == before
    assert 'nothing changed' in engine.handle('replace note 1').text
    assert engine.state.design.to_dict() == before
    engine.handle('replace note 1 with Start a new game where a chef cooks food.')
    assert len(engine.state.design.notes) == 2
    assert engine.state.design.notes[0]['withdrawn']
    assert 'chef' in engine.state.design.notes[1]['text']


def test_withdrawn_building_defense_does_not_leak_into_planner_reply():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where a player defends a building from enemy men.')
    engine.handle('replace note 1 with A game where a chef cooks meals.')
    result = engine.handle('build it')
    assert 'protecting a building' not in result.reply.text
    assert result.reply.outcome == 'unsupported'


def test_app_edits_notes_without_producing_artifacts(tmp_path, monkeypatch):
    import threading
    from boxz.app.server import BoxzApp
    from boxz.chat.engine import ChatEngine
    from boxz.config import ModelConfig
    from boxz.model.transformer import build_model
    from boxz.tokenizer.bpe import BPETokenizer

    tok = BPETokenizer().train('hello world game player blocks bullet damage ' * 80, vocab_size=300)
    cfg = ModelConfig(vocab_size=tok.vocab_size, n_layer=1, n_head=2,
                      d_model=16, d_ff=32, context_length=128)
    app = BoxzApp.__new__(BoxzApp)
    app.engine = ChatEngine(build_model(cfg, seed=0), tok, use_conversation=True, max_context_tokens=96)
    monkeypatch.chdir(tmp_path)
    app.lock = threading.Lock()
    app.artifacts = {}
    app.pending_format = None
    app.output_format = None
    app.format_request = ''
    app.chat({'message': 'A game where a player shoots blocks.'})
    result = app.chat({'message': 'replace note 1 with A game where a chef cooks meals.'})
    assert 'Replaced note-1' in result['text']
    review = app.chat({'message': 'show game specification'})
    assert 'chef cooks meals' in review['text']
    assert 'shoots blocks' not in review['text']
    assert not list(tmp_path.glob('projects/**/*'))
    new = app.chat({'message': 'replace note 2 with Build a game where a chef serves food.'})
    assert 'Replaced note-2' in new['text'] and 'format_choice' not in new
    assert not list(tmp_path.glob('projects/**/*'))


def test_note_history_is_visible_but_not_an_active_requirement():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where the player shoots blocks.')
    engine.handle('replace note 1 with A game where a chef cooks meals.')
    before = engine.state.design.to_dict()
    history = engine.handle('show design history')
    assert 'note-1' in history.text and 'shoots blocks' in history.text
    assert history.game_specification['note_history'][0]['withdrawn_by'] == 2
    assert engine.state.design.to_dict() == before
    assert all('shoots blocks' not in r['text'] for r in history.game_specification['requirements'])
    assert engine.handle('build it').reply.outcome == 'unsupported'


def test_replacement_interprets_new_text_without_preserving_old_candidates():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where the player shoots blocks.')
    original = engine.state.design.notes[0]
    assert original['definition_candidates']
    engine.handle('replace note 1 with Each bullet does three damage.')
    replacement = engine.state.design.notes[-1]
    assert replacement['definition_candidates']
    assert any('bullet' in m['phrase'] for m in replacement['mentions'])
    assert not any('block' in m['phrase'] for m in replacement['mentions'])
    assert replacement['suggestions_status'] == 'unverified'
    assert 'bullet' in engine.handle('show game specification').text


def test_attribute_withdrawal_revision_is_stable_after_subsequent_edits():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where each bullet does one damage.')
    engine.handle('Each bullet does two damage.')
    engine.handle('remove note 2')
    engine.handle('replace note 1 with Each bullet does three damage.')
    attributes = engine.state.design.attributes
    assert next(a for a in attributes if a['value'] == 2)['withdrawn_by'] == 3
    assert next(a for a in attributes if a['value'] == 1)['withdrawn_by'] == 4
    assert next(a for a in attributes if a['value'] == 3)['current']


def test_design_questions_retrieve_older_relevant_notes_instead_of_just_latest_five():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where a chef cooks meals for customers.')
    engine.handle('Customers wait by the entrance.')
    engine.handle('The tables are blue.')
    engine.handle('The kitchen has windows.')
    engine.handle('The floor is wooden.')
    engine.handle('The music is quiet.')
    engine.handle('The door is yellow.')
    answer = engine.handle('What do the customers do?')
    assert 'note-1' in answer.text and 'chef cooks' in answer.text
    assert 'note-2' in answer.text and 'wait' in answer.text
    assert 'word matches' in answer.text
    assert 'yellow' not in answer.text


def test_question_retrieval_never_uses_withdrawn_notes():
    engine = ConversationEngine(planner=PlannerAdapter())
    engine.handle('A game where a chef cooks meals for customers.')
    engine.handle('replace note 1 with A game where a player collects stars.')
    answer = engine.handle('What is the game about?')
    assert 'collects stars' in answer.text
    assert 'chef' not in answer.text
