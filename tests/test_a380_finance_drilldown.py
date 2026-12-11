"""A380 financial drill-down and date semantics, synthetic SQLite only."""
import importlib.util
import re
import sqlite3
import sys
import types
import unittest
from pathlib import Path
from decimal import Decimal

flask=types.ModuleType('flask')
for key in ('request','redirect','make_response'):setattr(flask,key,None)
sys.modules.setdefault('flask',flask)
asd=types.ModuleType('asd_app');asd.__path__=[]
sys.modules['asd_app']=asd
truth=types.ModuleType('asd_app.bodymind_a237_finance_truth')
truth.payment_active=lambda row: row['stato']=='pagato'
truth.payment_channel=lambda raw:raw if raw in ('contanti','bonifico','carta_pos_sumup','addebito','altro') else 'non_classificato'
truth.snapshot=lambda: {'entrate':'295.00','uscite':'700.00'}
sys.modules[truth.__name__]=truth
manual=types.ModuleType('asd_app.bodymind_a253_manual')
manual.methods=lambda conn:{8:'contanti'}
sys.modules[manual.__name__]=manual
src=Path(__file__).parents[1]/'bootstrap'/'a375_uscite_nav.py'
spec=importlib.util.spec_from_file_location('bm380',src)
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)

class LedgerTests(unittest.TestCase):
    def setUp(self):
        c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row
        c.executescript("""
        CREATE TABLE tesserati(id INTEGER PRIMARY KEY,nome TEXT,cognome TEXT);
        CREATE TABLE pagamenti(id INTEGER PRIMARY KEY,tesserato_id INTEGER,importo NUMERIC,metodo_pagamento TEXT,causale TEXT,mese INTEGER,anno INTEGER,data_pagamento TEXT,stato TEXT);
        CREATE TABLE bodymind_uscite(id INTEGER PRIMARY KEY,data TEXT,descrizione TEXT,importo NUMERIC,metodo TEXT,allegato_nome TEXT);
        CREATE TABLE movimenti(id INTEGER PRIMARY KEY,data TEXT,tipo TEXT,descrizione TEXT,importo NUMERIC,pagamento_id INTEGER,auto_generato INTEGER);
        INSERT INTO tesserati VALUES(1,'Ada','Esempio'),(2,'Bea','Prova'),(3,'Celia','Altro');
        INSERT INTO pagamenti VALUES
          (1,1,70,'bonifico','Mensilità settembre',9,2026,'2026-10-04','pagato'),
          (2,2,50,'contanti','Iscrizione ottobre',10,2026,'2026-10-09','pagato'),
          (3,3,90,'bonifico','Mensilità novembre',11,2026,'2026-11-03','pagato'),
          (4,1,70,'bonifico','Annullato',10,2026,'2026-10-05','annullato'),
          (5,99,60,'bonifico','Senza anagrafica',10,2026,'2026-10-06','pagato');
        INSERT INTO bodymind_uscite VALUES(1,'2026-10-06','Spazi palestra',700,'bonifico','prova.pdf');
        INSERT INTO movimenti VALUES(1,'2026-10-04','entrata','Tecnico',70,1,1),
          (2,'2026-10-04','entrata','Tecnico duplicato',70,1,1),
          (8,'2026-10-05','entrata','Entrata manuale',25,NULL,0),
          (9,'2026-10-06','uscita','Tecnico non classificato',700,NULL,0);
        """)
        c.execute('PRAGMA query_only=ON')
        self.c=c;self.before=c.total_changes
    def tearDown(self):
        self.assertEqual(self.c.total_changes,self.before)
        self.c.close()
    def html(self,month='2026-10',detail='',scope='periodo'):
        return a.owner_bilanci_html(self.c,month,detail,scope)
    def detail(self,html):
        return re.search(r'<section id="bmbl-detail".*?</section>',html,re.S).group(0)
    def test_every_card_and_history_stable(self):
        oct=self.html()
        nov=self.html('2026-11')
        self.assertEqual(oct.count('class="bmbl-card-link"'),19)
        pattern=r'<section id="bmbl-total-history".*?</section>'
        self.assertEqual(re.search(pattern,oct,re.S).group(0),re.search(pattern,nov,re.S).group(0))
    def test_bank_detail_exact_names_and_total(self):
        d=self.detail(self.html(detail='in:bonifico'))
        self.assertIn('130,00 €',d);self.assertIn('2 registrazioni',d)
        self.assertIn('Esempio Ada',d);self.assertIn('Anagrafica non collegata',d)
        self.assertNotIn('Altro Celia',d);self.assertNotIn('Annullato',d)
        self.assertIn('competenza 9/2026',d)
    def test_cash_manual_and_documented_expenses(self):
        cash=self.detail(self.html(detail='in:contanti'))
        self.assertIn('75,00 €',cash);self.assertIn('Prova Bea',cash)
        self.assertIn('Entrata manuale',cash)
        out=self.detail(self.html(detail='out'))
        self.assertIn('700,00 €',out);self.assertIn('1 registrazioni',out)
        self.assertIn('/pagamenti/uscite?modifica=1',out)
        self.assertNotIn('Tecnico non classificato',out)
    def test_net_and_historical(self):
        net=self.detail(self.html(detail='net'))
        self.assertIn('-495,00 €',net)
        hist=self.detail(self.html('2026-11','in:bonifico','storico'))
        self.assertIn('220,00 €',hist);self.assertIn('Altro Celia',hist)
        self.assertIn('3 registrazioni',hist)
    def test_operator_cash_date_and_competence(self):
        op=a._bodymind_operator_named_payments(self.c,'Chi ha pagato con bonifico a ottobre 2026?')
        self.assertEqual(Decimal(op['amount']),Decimal('130'))
        self.assertEqual(op['count'],2)
        self.assertEqual(op['athletes_count'],1)
        self.assertEqual(op['names'][0]['name'],'Ada Esempio')
        self.assertIn('incasso effettivo',op['text'])
        self.assertIn('voce=in:bonifico',op['links'][1]['href'])
        q=a._bodymind_operator_named_payments(self.c,'Chi ha pagato la mensilità di settembre 2026 con bonifico?')
        self.assertEqual(Decimal(q['amount']),Decimal('70'))
        self.assertIn('competenza',q['text'])
        self.assertIsNone(a._bodymind_operator_named_payments(self.c,'Chi non ha pagato con bonifico?'))
        self.assertIsNone(a._bodymind_operator_named_payments(self.c,'Registra chi ha pagato con bonifico'))
    def test_september_competence_recovered_without_fake_cash(self):
        page=self.html('2026-09')
        self.assertIn('Quote registrate per competenza · 1 · 70,00 €',page)
        self.assertIn('Competenza e incasso in mesi diversi · 1 · 70,00 €',page)
        d=self.detail(self.html('2026-09','audit:competenza'))
        self.assertIn('Esempio Ada',d)
        self.assertIn('2026-10-04',d)
        self.assertIn('2026-09',d)
        self.assertIn('0,00 €',self.detail(self.html('2026-09','in')))
    def test_missing_dates_visible(self):
        self.c.execute('PRAGMA query_only=OFF')
        self.c.execute("INSERT INTO pagamenti VALUES(7,2,50,'contanti','Quota settembre',9,2026,NULL,'pagato')")
        self.c.execute('PRAGMA query_only=ON')
        self.before=self.c.total_changes
        d=self.detail(self.html('2026-09','audit:senza_data'))
        self.assertIn('50,00 €',d);self.assertIn('Prova Bea',d)
        self.assertIn('Data non indicata',d)
    def test_dates_sorted_chronologically(self):
        self.assertEqual(a._ledger_payment_date({'id':1},{1:['30/09/2026','02/10/2026']}),'02/10/2026')
    def test_complete_audit_csv(self):
        import csv,io
        data=a.ledger_audit_csv(self.c)
        rows=list(csv.DictReader(io.StringIO(data.lstrip('\ufeff')),delimiter=';'))
        self.assertEqual(len(rows),10)
        self.assertTrue(any(x['Registro']=='Pagamento' and x['Stato contabile']=='Non attivo' for x in rows))
        self.assertTrue(any(x['Nominativo']=='Esempio Ada' and x['Competenza']=='2026-09' for x in rows))
        self.assertTrue(any(x['Registro']=='Uscita' and x['Giustificativo presente']=='Sì' for x in rows))
        self.assertTrue(any(x['Stato contabile']=='Non classificato: verificare' for x in rows))
        self.assertTrue(any(x['Stato contabile']=='Collegato: non sommare' for x in rows))
    def test_strong_unique_expense_match(self):
        movement={'id':5,'tipo':'uscita','data':'09/11/2026','importo':520,'descrizione':'Compenso Testpersona'}
        expense={'id':10,'data':'2026-11-09','importo':520,'descrizione':'Testpersona compenso','metodo':'bonifico'}
        self.assertEqual(a._expense_mirror_matches([movement],[expense]),{5:expense})
        self.assertEqual(a._expense_mirror_matches([movement],[dict(expense,descrizione='Altra persona')]),{})
        self.assertEqual(a._expense_mirror_matches([movement],[expense,dict(expense,id=11)]),{})
        self.assertEqual(a._expense_mirror_matches([movement,dict(movement,id=6)],[expense]),{})
    def test_monthly_diagnostic(self):
        d=a._monthly_finance_diagnostic(self.c)
        oct=d['mesi']['2026-10']
        self.assertEqual(oct['entrate']['bonifico'],'130.00')
        self.assertEqual(oct['entrate']['contanti'],'75.00')
        self.assertEqual(oct['competenza_altra_incassata']['bonifico'],'70.00')
        self.assertEqual(oct['uscite']['bonifico'],'700.00')
        self.assertEqual(d['abbinamenti_forti'],0)
        self.assertNotIn('Ada',str(d))
    def test_unpaginated_detail_preserves_all_rows_and_counts(self):
        self.c.execute('PRAGMA query_only=OFF')
        self.c.execute("INSERT INTO pagamenti VALUES(7,1,70,'contanti','mensile',12,2026,'2026-12-01','pagato')")
        self.c.execute("INSERT INTO pagamenti VALUES(8,2,70,'contanti','mensile',12,2026,'2026-12-02','pagato')")
        self.c.execute("INSERT INTO pagamenti VALUES(9,3,70,'contanti','mensile',12,2026,'2026-12-03','pagato')")
        self.c.execute('PRAGMA query_only=ON')
        self.before=self.c.total_changes
        d=self.detail(self.html('2026-12','in:contanti'))
        self.assertIn('210,00 €',d)
        self.assertIn('3 registrazioni',d)
        self.assertIn('Atlete distinte collegate: <strong>3</strong>',d)
        self.assertIn('3 × 70,00 € = 210,00 €',d)
        self.assertEqual(d.count('class="bmbl-ledger-entry"'),3)
        self.assertNotIn('<table',d)
        for name in ('Esempio Ada','Prova Bea','Altro Celia'):
            self.assertIn(name,d)
    def test_invalid_filter(self):
        self.assertNotIn('id="bmbl-detail"',self.html(detail='in:invalid'))
class LoginTenantTests(unittest.TestCase):
    def test_existing_form_preserved(self):
        original='<form method="post" action="/login"><input type="hidden" name="csrf_token" value="test"><select name="tenant" required><option value="">Seleziona ASD / tenant</option><option value="example">Example ASD</option></select><input name="user"><input type="password" name="password"></form>'
        updated=a.login_tenant_listbox(original)
        self.assertIn('size="2"',updated)
        self.assertIn('name="tenant" required',updated)
        self.assertIn('<option value="example">Example ASD</option>',updated)
        self.assertIn('name="csrf_token" value="test"',updated)
        self.assertIn('action="/login"',updated)
        self.assertNotIn('selected',updated)
        self.assertEqual(updated,a.login_tenant_listbox(updated))
    def test_non_login_unmodified(self):
        original='<form><select name="tenant"><option value="">Choose</option><option value="x">Example</option></select></form>'
        self.assertEqual(original,a.login_tenant_listbox(original))
    def test_only_existing_tenants(self):
        original='<form><select name="tenant" required><option value="">Choose</option></select><input type="password"></form>'
        self.assertEqual(original,a.login_tenant_listbox(original))
if __name__=='__main__':unittest.main()
