import io
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient
from clinassist.api import app
from clinassist import htr

def test_handwritten_route(monkeypatch):
    monkeypatch.setattr(htr,'recognize',lambda img:'Tab X 500 mg BD for 5 days')
    b=io.BytesIO(); Image.new('RGB',(100,100),'white').save(b,'PNG')
    r=TestClient(app).post('/api/extract-file',data={'mode':'handwritten'},files={'file':('sample.png',b.getvalue())})
    assert r.status_code==200
    assert r.json()['mode']=='handwritten'
    assert r.json()['pages'][0]['text']=='Tab X 500 mg BD for 5 days'

def test_line_segmentation():
    import pytest
    pytest.importorskip('cv2')
    img=Image.new('RGB',(500,200),'white'); d=ImageDraw.Draw(img)
    for y in (20, 100):                                   # word-like strokes (short blobs with gaps), not one solid ruling bar
        for x in range(20, 200, 24): d.rectangle((x, y, x + 14, y + 16), fill='black')
    assert len(htr.lines(img))==2


def test_segmentation_ignores_form_border_and_ruling():
    import pytest
    pytest.importorskip('cv2')
    img = Image.new('RGB', (1500, 900), 'white'); d = ImageDraw.Draw(img)
    d.rectangle((20, 20, 1480, 880), outline='black', width=3)           # form border used to glue all lines into one
    for i in range(5):
        y = 100 + i * 150
        d.line((0, y + 60, 1500, y + 60), fill=(120, 120, 200), width=2)  # ruled paper
        d.rectangle((80, y, 900, y + 40), fill='black')
    assert len(htr.lines(img)) == 5
