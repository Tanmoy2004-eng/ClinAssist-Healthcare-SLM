from fastapi.testclient import TestClient
from clinassist import api, config
from clinassist.storage import Store


def test_document_and_review(monkeypatch, tmp_path):
    monkeypatch.setattr(config, 'QUEUE_ENABLED', True)
    s = Store(tmp_path / 'review.sqlite', passphrase='test key')
    monkeypatch.setattr(api, '_store', s)
    s.create_user('reviewer', 'secret', 'reviewer')
    c = TestClient(api.app)
    text = 'Patient: Example\nDiagnosis: fever\nMedicines:\nTab X 500 mg BD\nAdvice: Drink water\nVitals:\nBP 120/80'
    out = c.post('/api/explain', json={'text': text, 'document': True}).json()
    assert [r['original_text'] for r in out['results']] == ['Tab X 500 mg BD', 'Drink water']
    ticket = out['results'][1]['review_ticket']
    assert c.post('/api/review-progress', json={'tickets':[ticket,'unknown']}).json() == {ticket:'pending'}
    item = s.queue()[0]['id']
    assert c.post(f'/api/review/{item}', json={'action':'approve'}).status_code == 401
    token = c.post('/api/login', json={'username':'reviewer','password':'secret'}).json()['token']
    assert c.post(f'/api/review/{item}', json={'action':'approve'}, headers={'Authorization':'Bearer '+token}).status_code == 200
    assert c.post('/api/review-progress', json={'tickets':[ticket]}).json() == {ticket:'approved'}
