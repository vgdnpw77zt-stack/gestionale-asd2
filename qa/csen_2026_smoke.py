"""Quick isolated CSEN content + routing integration smoke test."""
from pathlib import Path
import tempfile, os, sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'site'))
d=tempfile.TemporaryDirectory()
os.environ['SITE_DATA_DIR']=d.name
from app import app
cl=app.test_client()
home=cl.get('/')
assert home.status_code==200,home.status_code
s=home.get_data(as_text=True)
for phrase in ['4</strong><em>ARGENTI','11 podi','11<small>PODI',
 'Internazionali CSEN','Chiara Testa e Virginia D’Angelo','doppio al cerchio aereo',
 'competition-csen','Palagym','Pianeta Forma']:
 assert phrase in s,(phrase,'missing from home')
assert '3</strong><em>ARGENTI' not in s
assert '10<small>PODI' not in s
assert s.count('competition-csen-title')==1
assert s.count('data-hero-video')>=1
assert ("/seed-media/gallery5" in s or "bodymind-competition-double.webp" in s), "Original Competition image missing"
assert 'google-site-verification' in s
assert '/danza-aerea-aprilia' in s
assert '/cerchio-aereo-aprilia' in s
for url in ['/danza-aerea-aprilia','/cerchio-aereo-aprilia','/tessuti-aerei-aprilia','/danza-aerea-ragazze-donne-aprilia','/sitemap.xml','/robots.txt']:
 resp=cl.get(url)
 assert resp.status_code==200,(url,resp.status_code)
assert '11 podi' in s or '11<small>PODI' in s
css=(root/'site/static/atto-unico.css').read_text()
assert '.competition-csen-title' in css and '.competition-csen-names' in css
assert '.achievement-track' in css
print('CSEN_2026_SOURCE_AND_ROUTING_QA_PASS')
d.cleanup()
