"""A375: restore admin Uscite and shared SumUp; show unresolved ledger items, read-only."""
import re
from decimal import Decimal
from html import escape as e
from flask import request, redirect, make_response

SUMUP='/impostazioni/sumup-libero'
OUT='/pagamenti/uscite'
CHECK='/contabilita/verifica'


def euro(v):
    try:return f'{Decimal(str(v or 0)):.2f}'.replace('.',',')+' €'
    except Exception:return '—'


def login_tenant_listbox(page):
    """Render the existing tenant options inline, not in an OS popup.
    Keep the original form, option values, field name, validation and CSRF.
    No preselection, login bypass, tenant enumeration or new endpoint.
    """
    def form_patch(form_match):
        form=form_match.group(0)
        if not re.search(r'<input\b[^>]*\btype\s*=\s*(?:"password"|\'password\'|password\b)',form,re.I):
            return form
        def select_patch(match):
            opening, options, closing=match.groups()
            if not (re.search(r'\b(?:name|id)\s*=\s*["\']?[\w-]*tenant[\w-]*',opening,re.I)
                    or re.search(r'Seleziona\s+ASD\s*/\s*tenant',options,re.I)):
                return match.group(0)
            if re.search(r'\bmultiple(?:\s|=|>)',opening,re.I) or 'data-bm383' in opening:
                return match.group(0)
            count=len(re.findall(r'<option\b',options,re.I))
            if count<2:return match.group(0)
            opening=re.sub(r'\s+size\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s>]+)','',opening,flags=re.I)
            # Inline listbox works on streamed Chromium without native dropdown overlays.
            style='height:auto!important;min-height:84px!important;max-height:220px!important;appearance:auto!important;overflow-y:auto!important;'
            existing=re.search(r'\bstyle\s*=\s*(["\'])(.*?)\1',opening,re.I|re.S)
            if existing:
                opening=opening[:existing.start(2)]+existing.group(2).rstrip(';')+';'+style+opening[existing.end(2):]
            else:
                opening=opening[:-1]+' style="'+style+'">'
            opening=opening[:-1]+' size="'+str(min(count,5))+'" data-bm383="tenant-inline">'
            return '<p style="font-size:13px;margin:6px 0;color:inherit">Seleziona la tua ASD direttamente nell’elenco:</p>'+opening+options+closing
        return re.sub(r'(<select\b[^>]*>)(.*?)(</select\s*>)',select_patch,form,flags=re.I|re.S)
    return re.sub(r'<form\b[^>]*>.*?</form\s*>',form_patch,page,flags=re.I|re.S)


def nav_html(page,path):
    # Only the navigation inside the original, authenticated administrator shell.
    match=re.search(r'<aside\b[^>]*\bid=["\']app-sidebar["\'][^>]*>',page,re.I)
    if not match:return page
    end=page.find('</aside>',match.end())
    if end<0:return page
    chunk=page[match.end():end]
    chunk=re.sub(r'href=(["\'])/impostazioni/pagamenti-online\1',
                 lambda x:'href='+x.group(1)+SUMUP+x.group(1),chunk,flags=re.I)
    chunk=chunk.replace('Impostazioni SumUp e pagamenti online','SumUp · Link unico')
    chunk=chunk.replace('link individuali SumUp','link condiviso SumUp')
    if 'bm375-out-menu' not in chunk:
        target=re.search(r'<a\b[^>]*\bhref=["\']/ricevute["\']',chunk,re.I)
        links=('<a class="bm375-out-menu" href="/pagamenti/uscite" style="display:block;padding:11px 14px;'
               'margin:4px;border-radius:10px;background:#174762;border:1px solid #6ca5bb;'
               'font-weight:800;color:#eff9ff;text-decoration:none">🧾 Uscite · Giustificativi</a>'
               )
        chunk=chunk[:target.start()]+links+chunk[target.start():] if target else links+chunk
    page=page[:match.end()]+chunk+page[end:]
    if path in ('/','/pagamenti','/quote-incassi') and 'id="bm375-shortcuts"' not in page:
        bar=('<nav id="bm375-shortcuts" style="display:flex;gap:9px;flex-wrap:wrap;'
             'padding:14px;border-radius:14px;background:#153d58;border:1px solid #5792b0;margin:12px 0">'
             '<a href="/pagamenti/uscite" style="color:white;padding:9px">🧾 Uscite e allegati</a>'
             '<a href="/impostazioni/sumup-libero" style="color:white;padding:9px">🔗 SumUp unico</a></nav>')
        m=re.search(r'<main\b[^>]*class=["\'][^"\']*\bcontent\b[^"\']*["\'][^>]*>',page,re.I)
        if m:page=page[:m.end()]+bar+page[m.end():]
    return page


def pending_movements(conn):
    from asd_app.bodymind_a253_manual import methods
    mapped=methods(conn)
    return [dict(x) for x in conn.execute(
        """SELECT id,data,tipo,descrizione,importo,COALESCE(auto_generato,0) AS auto_generato
        FROM movimenti WHERE pagamento_id IS NULL AND tipo IN ('uscita','entrata')
        ORDER BY id DESC""")
        if int(x['id']) not in mapped or int(x['auto_generato'])!=0]


def _expense_mirror_matches(movements, expenses):
    """Match excluded ledger rows only, never add or delete cash movements."""
    from collections import Counter
    import unicodedata
    def tokens(value):
        norm=unicodedata.normalize('NFKD',str(value or '').casefold())
        norm=''.join(c for c in norm if not unicodedata.combining(c))
        stop={'uscita','spesa','compenso','bonifico','pagamento','collaboratore','collaboratrice','sportivo','sportiva','mese','mensile','affitto','ottobre','novembre','settembre','dicembre','registrazione','movimento','tecnico','rimborso','saldo'}
        return {x for x in re.findall(r'[a-z]{3,}',norm) if x not in stop}
    def key(x):
        date=_ledger_date_key(x.get('data'))
        return date,Decimal(str(x.get('importo') or 0)).quantize(Decimal('0.01'))
    eligible=[m for m in movements if str(m.get('tipo') or '').lower() in ('uscita','spesa','expense') and key(m)[0][2]>0 and key(m)[1]>0]
    counts=Counter(key(m) for m in eligible)
    results={}
    for m in eligible:
        k=key(m)
        candidates=[x for x in expenses if key(x)==k]
        if counts[k]!=1 or len(candidates)!=1:continue
        x=candidates[0]
        if not (tokens(m.get('descrizione')) & tokens(x.get('descrizione'))):continue
        if not x.get('metodo'):continue
        results[int(m['id'])]=x
    return results


def _monthly_finance_diagnostic(conn):
    """Anonymous monthly totals; never logs names, descriptions, IDs or receipts."""
    from collections import defaultdict, Counter
    from asd_app.bodymind_a237_finance_truth import payment_active,payment_channel
    from asd_app.bodymind_a253_manual import methods
    def amt(x):return Decimal(str(x.get('importo') or 0)).quantize(Decimal('0.01'))
    def method(x):return payment_channel(x.get('metodo_pagamento',x.get('metodo')))
    def cat(x):
        c=str(x.get('causale') or x.get('descrizione') or '').casefold()
        if 'iscri' in c or 'tesserament' in c:return 'iscrizione'
        if 'mensil' in c or 'quota' in c or 'retta' in c:return 'quota'
        return 'altro'
    periods={}
    linked=_ledger_linked_dates(conn)
    payments=[dict(x) for x in conn.execute('SELECT * FROM pagamenti') if payment_active(dict(x))]
    expenses=[dict(x) for x in conn.execute('SELECT * FROM bodymind_uscite') if amt(dict(x))>0]
    mapped=methods(conn)
    pending=pending_movements(conn)
    mirrors=_expense_mirror_matches(pending,expenses)
    manual=[]
    for row in conn.execute('SELECT * FROM movimenti WHERE pagamento_id IS NULL'):
        m=dict(row)
        if int(m.get('auto_generato') or 0) or int(m['id']) not in mapped:continue
        manual.append(dict(m,metodo=mapped[int(m['id'])]))
    def add(bucket,key,amount):
        bucket[key]=bucket.get(key,Decimal('0'))+amount
    for month in ('2026-09','2026-10','2026-11'):
        cash={};competence={};out={};manual_in={};shift_in={};shift_out={};duplicates={}
        dup=defaultdict(list)
        for p in payments:
            paid=_ledger_month(_ledger_payment_date(p,linked))
            comp=_ledger_competence(p)
            ch=method(p)
            if paid==month:
                add(cash,ch,amt(p));add(cash,ch+':'+cat(p),amt(p))
                if comp and comp!=paid:add(shift_in,ch,amt(p))
                if p.get('tesserato_id') and comp:
                    dup[(p.get('tesserato_id'),comp,cat(p),ch,amt(p))].append(p)
            if comp==month:
                add(competence,ch,amt(p))
                if paid!=comp:add(shift_out,ch,amt(p))
        for group in dup.values():
            if len(group)>1:
                add(duplicates,method(group[0]),sum((amt(x) for x in group[1:]),Decimal('0')))
        for x in expenses:
            if _ledger_month(x.get('data'))==month:add(out,method(x),amt(x))
        for m in manual:
            if _ledger_month(m.get('data'))!=month:continue
            kind=str(m.get('tipo') or '').lower()
            if kind in ('entrata','incasso','income'):
                add(cash,method(m),amt(m));add(manual_in,method(m),amt(m))
            elif kind in ('uscita','spesa','expense'):add(out,method(m),amt(m))
        periods[month]={k:{a:str(b) for a,b in v.items()} for k,v in
            [('entrate',cash),('competenza',competence),('uscite',out),('manuali_entrata',manual_in),('competenza_altra_incassata',shift_in),('competenza_incassata_altrove_o_senza_data',shift_out),('possibili_doppi',duplicates)]}
    return {'mesi':periods,'movimenti_in_verifica':len(pending),
            'abbinamenti_forti':len(mirrors),
            'totale_abbinato':str(sum((amt(x) for x in mirrors.values()),Decimal('0'))),
            'abbinati_bonifico':sum(payment_channel(x.get('metodo'))=='bonifico' for x in mirrors.values())}


def review_html(conn):
    missing=pending_movements(conn)
    expenses=[dict(x) for x in conn.execute(
       """SELECT id,data,descrizione,importo,metodo,allegato_nome FROM bodymind_uscite
       ORDER BY data DESC,id DESC LIMIT 300""")]
    total=sum((Decimal(str(x['importo'] or 0)) for x in expenses),Decimal('0'))
    mirrors=_expense_mirror_matches(missing,expenses)
    matched_rows=[]
    for m in missing:
        if int(m['id']) not in mirrors:continue
        x=mirrors[int(m['id'])]
        matched_rows.append('<li>'+e(str(m.get('data') or ''))+' · '+e(str(m.get('descrizione') or ''))+' · '+euro(m.get('importo'))+
            ' — <a href="/pagamenti/uscite?modifica='+str(int(x['id']))+'">Uscita già registrata #'+str(int(x['id']))+
            '</a> · '+e(str(x.get('metodo') or ''))+'</li>')
    missing=[m for m in missing if int(m['id']) not in mirrors]
    rows=[]
    duplicate_count=0
    for x in missing:
        duplicates=[y for y in expenses
                    if x['tipo']=='uscita' and y['data']==x['data']
                    and Decimal(str(x['importo'] or 0))==Decimal(str(y['importo'] or 0))]
        if duplicates: duplicate_count+=1
        detail=('Possibile duplicato tecnico del gestionale, NON un nuovo bonifico: '+', '.join(
               f'<a href="/pagamenti/uscite?modifica={int(y["id"])}">uscita #{int(y["id"])}</a>'
               for y in duplicates)+'. Non registrare nuovamente il pagamento.' ) if duplicates else 'Verificare metodo e prova del movimento'
        rows.append('<tr><td>#'+str(x['id'])+'</td><td>'+e(str(x['data']))+'</td>'
                    '<td>'+e(str(x['descrizione']))+'</td><td>'+euro(x['importo'])+'</td>'
                    '<td>'+detail+'</td></tr>')
    expense_rows=[]
    for x in expenses:
        expense_rows.append('<tr><td>'+e(str(x['data']))+'</td>'
          '<td>'+e(str(x['descrizione']))+'</td><td>'+euro(x['importo'])+'</td>'
          '<td>'+('Sì' if x['allegato_nome'] else 'No')+'</td>'
          f'<td><a href="/pagamenti/uscite?modifica={int(x["id"])}">Apri</a></td></tr>')
    table_css=('style="border-collapse:collapse;width:100%;min-width:680px"')
    td_css='<style>.bm375wrap{max-width:1100px;margin:18px auto 60px;padding:16px;color:#edf4fd}.bm375wrap h1,.bm375wrap h2{color:#fff}.bm375wrap p{line-height:1.6}.bm375wrap a{color:#aff1ff}.bm375wrap section{padding:20px;border-radius:15px;border:1px solid #5b809f;background:#14314b;margin:14px 0}.bm375wrap td,.bm375wrap th{border-bottom:1px solid #426b8b;padding:12px;text-align:left}.bm375wrap .scroll{overflow-x:auto}.bm375wrap .notice{color:#ffe4b3}</style>'
    return (td_css+'<main class="bm375wrap"><h1>Uscite · Verifica contabile</h1>'
      '<p><a href="/pagamenti/uscite">Apri registro Uscite e giustificativi</a> · '
      '<a href="/impostazioni/sumup-libero">SumUp link unico</a></p>'
      f'<section><h2>Uscite presenti: {len(expenses)}</h2><p>Totale delle uscite registrate: <strong>{euro(total)}</strong>. '
      'Gli importi dei movimenti in verifica non vengono aggiunti a questo totale.</p>'
      '<div class="scroll"><table '+table_css+'><thead><tr><th>Data</th><th>Descrizione</th>'
      '<th>Importo</th><th>Allegato</th><th>Apri</th></tr></thead><tbody>'
      +''.join(expense_rows)+'</tbody></table></div></section>'
      f'<section><h2>Movimenti da verificare: {len(missing)}</h2>'
      +((f'<p class="notice">{duplicate_count} movimento/i già presente/i come uscita, dello stesso giorno e importo. '
           'È una possibile doppia registrazione prodotta dai moduli del gestionale: '
           '<strong>non devi eseguire né registrare altri bonifici</strong>. '
           'Il movimento tecnico va verificato e rettificato mantenendo la traccia originale.</p>')
         if missing and duplicate_count==len(missing) else
        '<p class="notice">Questi movimenti non hanno un metodo contabile verificato. '
        'Prima di riconciliarli confronta conto corrente, giustificativo e registro Uscite. '
        'Non registrare nuovamente un pagamento già presente.</p>' if missing else
        '<p>Nessun movimento manuale in attesa nella verifica corrente.</p>')
      +('<div class="scroll"><table '+table_css+'><thead><tr><th>Movimento</th><th>Data</th>'
        '<th>Descrizione</th><th>Importo</th><th>Verifica</th></tr></thead><tbody>'
        +''.join(rows)+'</tbody></table></div>' if missing else '')
      +'</section><section><h2>Scritture tecniche abbinate: '+str(len(mirrors))+'</h2>'
      +('<p>Abbinamento univoco per giorno, importo e descrizione compatibile. L’uscita documentata è conteggiata una sola volta; la prima nota originale resta conservata. Non certifica la banca.</p><ul>'+''.join(matched_rows)+'</ul>' if matched_rows else '<p>Nessun abbinamento univoco.</p>')
      +'</section><section><h2>Controllo tecnico facoltativo</h2>'
      '<p>Le uscite già documentate non richiedono un secondo pagamento né una nuova riconciliazione '
      'per essere conteggiate. Eventuali scritture tecniche restano visibili ai fini di audit, '
      'senza essere sommate una seconda volta alle uscite registrate. '
      'Questo controllo non cancella, modifica o convalida alcun movimento.</p>'
      '</section></main>')



def _audit_channel_readonly(conn):
    """Aggregate-only fiscal audit; no personal details, no SQL writes."""
    import json
    from collections import Counter, defaultdict
    from decimal import Decimal
    from asd_app.bodymind_a237_finance_truth import snapshot, payment_channel, payment_active
    from asd_app.bodymind_a253_manual import methods

    def v(x):return Decimal(str(x if x is not None else 0)).quantize(Decimal('0.01'))
    def sumstr(rows):return str(sum((v(r.get('importo')) for r in rows),Decimal('0.00')))
    ps=[dict(x) for x in conn.execute('SELECT * FROM pagamenti')]
    es=[dict(x) for x in conn.execute('SELECT * FROM bodymind_uscite')]
    ms=[dict(x) for x in conn.execute('SELECT * FROM movimenti')]
    active=[x for x in ps if payment_active(x)]
    remap=methods(conn)
    manual_in=[];manual_out=[]; unclassified=[]
    for m in ms:
        if m.get('pagamento_id') is not None or int(m.get('auto_generato') or 0):
            continue
        typ=str(m.get('tipo') or '').casefold()
        if typ not in ('entrata','incasso','income','uscita','spesa','expense'):continue
        if int(m['id']) not in remap:
            if v(m['importo']):unclassified.append(m)
            continue
        m=dict(m,metodo=remap[int(m['id'])])
        (manual_in if typ in ('entrata','incasso','income') else manual_out).append(m)
    methods_names=('contanti','bonifico','carta_pos_sumup','addebito','altro','non_classificato')
    report={}
    for name in methods_names:
        pays=[x for x in active if payment_channel(x.get('metodo_pagamento'))==name]
        expense=[x for x in es if v(x.get('importo'))>0 and payment_channel(x.get('metodo'))==name]
        manually_in=[x for x in manual_in if payment_channel(x.get('metodo'))==name]
        manually_out=[x for x in manual_out if payment_channel(x.get('metodo'))==name]
        report[name]={'pagamenti_n':len(pays),'pagamenti_euro':sumstr(pays),
                      'manuali_entrata_n':len(manually_in),'manuali_entrata_euro':sumstr(manually_in),
                      'uscite_n':len(expense),'uscite_euro':sumstr(expense),
                      'manuali_uscita_n':len(manually_out),'manuali_uscita_euro':sumstr(manually_out)}
    try:
        truth=snapshot()
        canonical={'status':'OK','entrate':str(truth['entrate']),'uscite':str(truth['uscite']),
                   'per_metodo':{k:{'entrate':str(truth['entrate_per_metodo'][k]),'uscite':str(truth['uscite_per_metodo'][k]),
                                    'n_incassi':truth['movimenti_per_metodo'][k]} for k in methods_names},
                   'da_verificare':str(truth['da_verificare_senza_correlazione']),
                   'non_classificati':truth['movimenti_non_classificati'],
                   'ricevute_anomale':truth['anomalie_ricevute']}
    except Exception as exc:
        canonical={'status':'BLOCK','reason':type(exc).__name__+': '+str(exc)[:160]}
    channel_mismatches=[]
    if canonical['status']=='OK':
        for name in methods_names:
            r=report[name]; ca=canonical['per_metodo'][name]
            recorded_in=v(r['pagamenti_euro'])+v(r['manuali_entrata_euro'])
            recorded_out=v(r['uscite_euro'])+v(r['manuali_uscita_euro'])
            if recorded_in!=v(ca['entrate']) or recorded_out!=v(ca['uscite']):
                channel_mismatches.append(name+':amount')
            if r['pagamenti_n']+r['manuali_entrata_n']!=int(ca['n_incassi']):
                channel_mismatches.append(name+':count')
    expense_match=[]
    for m in unclassified:
        hits=[int(x['id']) for x in es if v(x.get('importo'))==v(m['importo']) and
               str(x.get('data') or '')==str(m.get('data') or '')]
        expense_match.append({'movement_id':int(m['id']),'amount':str(v(m['importo'])),
                              'matches_expense_ids':hits})
    all_tables=[str(x['name']) for x in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    cash_tables=[name for name in all_tables if any(t in name.casefold() for t in
                  ('cassa','banca','cash','bank','trasfer','versament','preliev','saldo','deposit'))]
    doc={'status':'AGGREGATE_READONLY','canonical':canonical,'channels':report,
         'movimenti_non_mappati':len(unclassified),'unclassified_expense_crosscheck':expense_match,
         'possible_cash_transfer_tables':cash_tables,'income_mapped':len(manual_in),
         'expense_mapped':len(manual_out),'mismatches':channel_mismatches}
    print('BODYMIND CASH CHANNEL AUDIT '+json.dumps({
          'canonical':canonical['status'],'channels_ok':not channel_mismatches,
          'unknown_technical_count':len(unclassified),
          'unknown_matched_expenses':sum(bool(x['matches_expense_ids']) for x in expense_match),
          'cash_transfer_tables':len(cash_tables)},ensure_ascii=False),flush=True)
    return doc


def _ledger_month(raw):
    s=str(raw or '').strip()
    a=re.match(r'^(\d{4})[-/](0[1-9]|1[0-2])(?:[-/]|T| |$)',s)
    if a:return a.group(1)+'-'+a.group(2)
    b=re.match(r'^\d{2}/(0[1-9]|1[0-2])/(\d{4})(?: |$)',s)
    return b.group(2)+'-'+b.group(1) if b else None


def _ledger_date_key(raw):
    s=str(raw or '').strip()
    a=re.match(r'^(\d{4})[-/](\d{2})[-/](\d{2})',s)
    if a:return tuple(int(x) for x in a.groups())
    b=re.match(r'^(\d{2})/(\d{2})/(\d{4})',s)
    if b:return (int(b.group(3)),int(b.group(2)),int(b.group(1)))
    month=_ledger_month(s)
    return (int(month[:4]),int(month[5:]),0) if month else (0,0,0)


def _ledger_competence(payment):
    try:
        month=int(payment.get('mese') or 0)
        year=int(payment.get('anno') or 0)
        return f'{year:04d}-{month:02d}' if 1<=month<=12 and 1900<=year<=2200 else None
    except (ValueError,TypeError):
        return None


def _ledger_payment_date(payment, linked):
    dates=linked.get(int(payment['id'])) or []
    if dates:return max(dates,key=_ledger_date_key)
    for field in ('data_pagamento','data_incasso','paid_at','data'):
        if _ledger_month(payment.get(field)):return str(payment[field])
    return None


def _ledger_linked_dates(conn):
    from collections import defaultdict
    linked=defaultdict(list)
    for row in conn.execute('SELECT pagamento_id,tipo,data FROM movimenti WHERE pagamento_id IS NOT NULL'):
        if str(row['tipo'] or '').strip().lower() in ('entrata','incasso','income') and _ledger_month(row['data']):
            linked[int(row['pagamento_id'])].append(str(row['data']))
    return linked


def _ledger_person(payment, athletes):
    person=athletes.get(int(payment.get('tesserato_id') or 0),{})
    return ' '.join(str(person.get(k) or '').strip() for k in ('cognome','nome')).strip() or 'Anagrafica non collegata'


def ledger_audit_csv(conn):
    """Authenticated owner download; no persistence or external logging."""
    import csv
    import io
    from asd_app.bodymind_a237_finance_truth import payment_active,payment_channel
    from asd_app.bodymind_a253_manual import methods
    output=io.StringIO(newline='')
    writer=csv.writer(output,delimiter=';')
    writer.writerow(['Registro','ID','Stato contabile','Data incasso / movimento','Competenza','Nominativo','Causale','Metodo originale','Canale','Importo','Pagamento collegato','Date prima nota','Data originale pagamento','Giustificativo presente'])
    def clean(value):
        if value is None:return ''
        if isinstance(value,str):
            if value.lstrip().startswith(('=','+','-','@','\t','\r','\n')):return "'"+value
            return value
        return value
    def emit(*values):
        writer.writerow([clean(v) for v in values])
    def amount(value):
        return str(Decimal(str(value or 0)).quantize(Decimal('0.01'))).replace('.',',')
    athletes={int(r['id']):dict(r) for r in conn.execute('SELECT id,nome,cognome FROM tesserati')}
    linked=_ledger_linked_dates(conn)
    for row in conn.execute('SELECT * FROM pagamenti ORDER BY id'):
        p=dict(row);method=p.get('metodo_pagamento',p.get('metodo'))
        emit('Pagamento',p['id'],'Attivo' if payment_active(p) else 'Non attivo',_ledger_payment_date(p,linked),
            _ledger_competence(p),_ledger_person(p,athletes),p.get('causale'),method,payment_channel(method),amount(p.get('importo')),
            '',', '.join(linked.get(int(p['id']),[])),' · '.join(k+': '+str(p[k]) for k in ('data_pagamento','data_incasso','paid_at','data') if p.get(k)),'')
    for row in conn.execute('SELECT * FROM bodymind_uscite ORDER BY id'):
        p=dict(row);method=p.get('metodo')
        emit('Uscita',p['id'],'Registrata',p.get('data'),'','',p.get('descrizione'),method,payment_channel(method),amount(p.get('importo')),'','','','Sì' if p.get('allegato_nome') else 'No')
    mapped=methods(conn)
    for row in conn.execute('SELECT * FROM movimenti ORDER BY id'):
        p=dict(row);method=mapped.get(int(p['id']))
        status='Collegato: non sommare' if p.get('pagamento_id') is not None else 'Tecnico: non sommare' if int(p.get('auto_generato') or 0) else 'Manuale classificato' if int(p['id']) in mapped else 'Non classificato: verificare'
        emit('Prima nota '+str(p.get('tipo') or ''),p['id'],status,p.get('data'),'','',p.get('descrizione'),method,payment_channel(method),amount(p.get('importo')),p.get('pagamento_id'),'','','')
    return '\ufeff'+output.getvalue()


def owner_bilanci_html(conn, selected_month, selected_detail='', selected_scope='periodo'):
    """Read-only Owner view of the EXISTING payments, expenses and A253 manual ledger.

    Uses the real ledger dates and original payment-activity classifier. Separately
    labelled bank/cash *flows* are never misrepresented as available balances.
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from html import escape as h
    from collections import defaultdict
    from decimal import Decimal
    from asd_app.bodymind_a237_finance_truth import payment_active, payment_channel
    from asd_app.bodymind_a253_manual import methods as a253_methods

    ZERO = Decimal('0.00')
    period = selected_month if (selected_month == 'tutto' or
         re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])', selected_month or '')) else datetime.now(ZoneInfo('Europe/Rome')).strftime('%Y-%m')
    def val(raw):
        d=Decimal(str(raw if raw is not None else 0))
        if not d.is_finite():
            raise ValueError('Importo non valido nel registro')
        return d.quantize(Decimal('0.01'))
    def money(raw):
        return f'{val(raw):,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')+' €'
    ym=_ledger_month
    def in_period(date):
        return period=='tutto' or ym(date)==period
    def fmt_date(value):
        return h(str(value or 'Data non indicata'))
    def channel(raw):
        c=payment_channel(raw)
        return c if c in ('contanti','bonifico','carta_pos_sumup','addebito','altro','non_classificato') else 'non_classificato'
    from urllib.parse import urlencode
    def detail_url(key,scope='periodo'):
        return '/owner/bilanci?'+urlencode({'mese':'tutto' if scope=='storico' else period,'voce':key,'ambito':scope})+'#bmbl-detail'
    def card(title,amount,note,key,scope='periodo'):
        return ('<article class="bmbl-card"><span>'+h(title)+'</span><strong>'+money(amount)+
                '</strong><small>'+h(note)+'</small><a class="bmbl-card-link" href="'+h(detail_url(key,scope),quote=True)+
                '" aria-label="'+h('Dettaglio '+title,quote=True)+'">Apri dettaglio ›</a></article>')

    # Original source records. SQL SELECT only; the original payment engine decides active status.
    ps=[dict(r) for r in conn.execute('SELECT * FROM pagamenti ORDER BY id DESC')]
    es=[dict(r) for r in conn.execute('SELECT * FROM bodymind_uscite ORDER BY data DESC,id DESC')]
    ms=[dict(r) for r in conn.execute('SELECT id,data,tipo,descrizione,importo,pagamento_id,auto_generato FROM movimenti ORDER BY id DESC')]
    classified=a253_methods(conn)
    linked=_ledger_linked_dates(conn)
    athletes={int(r['id']):dict(r) for r in conn.execute('SELECT id,nome,cognome FROM tesserati')}
    def pay_date(p):
        return _ledger_payment_date(p,linked)

    valid_pay=[p for p in ps if payment_active(p)]
    dated_pay=[p for p in valid_pay if in_period(pay_date(p))]
    expenses=[x for x in es if val(x.get('importo'))>0]
    dated_exp=[x for x in expenses if in_period(x.get('data'))]
    missing_pay=sum(1 for x in valid_pay if not ym(pay_date(x)))
    missing_exp=sum(1 for x in expenses if not ym(x.get('data')))
    # A253-classified manual movements are separate from payments. Without that
    # marker, an orphan ledger movement is NOT automatically a new incasso/spesa.
    manual_income=[]; manual_out=[]; unclassified=[]
    for m in ms:
        if m['pagamento_id'] is not None or int(m['auto_generato'] or 0)!=0:
            continue
        t=str(m['tipo'] or '').strip().lower()
        if t not in ('entrata','incasso','income','uscita','spesa','expense'):
            continue
        if int(m['id']) not in classified:
            if val(m['importo'])!=0:unclassified.append(m)
            continue
        m=dict(m,metodo=classified[int(m['id'])])
        if t in ('entrata','incasso','income'):manual_income.append(m)
        else:manual_out.append(m)
    # A manually classified expense with the same date+amount as a documented
    # expense is NOT added again. The coincidence is shown for auditing.
    expense_keys={(ym(x.get('data')),val(x['importo'])) for x in expenses}
    manual_duplicates=[m for m in manual_out
                       if (ym(m['data']),val(m['importo'])) in expense_keys]
    # A253 is authoritative for manual transactions. Coincidence alone is NOT proof
    # of duplication: preserve each classified movement, and flag lookalikes for audit.
    distinct_manual_out=list(manual_out)
    entered_man_in=[m for m in manual_income if in_period(m['data'])]
    entered_man_out=[m for m in distinct_manual_out if in_period(m['data'])]
    incoming=dated_pay+entered_man_in
    outgoing=dated_exp+entered_man_out
    def inflow_method(p):
        return channel(p.get('metodo_pagamento') if 'metodo_pagamento' in p else p.get('metodo'))
    def outflow_method(x):
        return channel(x.get('metodo'))
    income=sum((val(p.get('importo')) for p in incoming),ZERO)
    expense=sum((val(x.get('importo')) for x in outgoing),ZERO)
    in_channels={k:ZERO for k in ('contanti','bonifico','carta_pos_sumup','addebito','altro','non_classificato')}
    out_channels={k:ZERO for k in in_channels}
    in_counts={k:0 for k in in_channels}
    out_counts={k:0 for k in in_channels}
    for p in incoming:
        k=inflow_method(p);in_channels[k]+=val(p.get('importo'));in_counts[k]+=1
    for x in outgoing:
        k=outflow_method(x);out_channels[k]+=val(x.get('importo'));out_counts[k]+=1
    total_pay=sum((val(p.get('importo')) for p in valid_pay),ZERO)
    total_man=sum((val(p.get('importo')) for p in manual_income),ZERO)
    total_exp=sum((val(x.get('importo')) for x in expenses),ZERO)
    total_extra=sum((val(x.get('importo')) for x in distinct_manual_out),ZERO)

    # Compare against the canonical finance snapshot when it can be evaluated.
    # A stale technical movement must not replace true payments with bogus zeros.
    canonical_status='Controllo di coerenza tra registri'
    if period=='tutto':
        try:
            from asd_app.bodymind_a237_finance_truth import snapshot
            truth=snapshot()
            if val(truth['entrate'])==income and val(truth['uscite'])==expense:
                canonical_status='Totali coerenti con il motore contabile A237'
            else:
                canonical_status='Totali del registro da confrontare con il motore A237'
        except (ValueError,RuntimeError,KeyError,TypeError,ImportError) as exc:
            canonical_status='Registri visibili; controllo tecnico A237 ancora da risolvere'
    missing_note=''
    if period!='tutto' and (missing_pay or missing_exp):
        missing_note=('<p class="bmbl-notice">Nel mese sono riportate soltanto le operazioni con data registrata. '
                      +h(str(missing_pay))+' pagamenti e '+h(str(missing_exp))+
                      ' uscite non hanno una data riconosciuta: sono comunque inclusi nei totali storici.</p>')
    header_cards=(
        card('Entrate registrate',income,'Tutti gli incassi attivi del periodo','in')+
        card('Uscite registrate',expense,'Uscite effettivamente registrate','out')+
        card('Risultato del periodo',income-expense,'Entrate meno uscite: non è un saldo bancario','net')+
        card('Contanti incassati',in_channels['contanti'],str(in_counts['contanti'])+' pagamenti registrati','in:contanti')+
        card('Contanti usciti',out_channels['contanti'],str(out_counts['contanti'])+' uscite registrate','out:contanti')+
        card('Bonifici ricevuti',in_channels['bonifico'],str(in_counts['bonifico'])+' incassi registrati','in:bonifico')+
        card('Bonifici in uscita',out_channels['bonifico'],str(out_counts['bonifico'])+' pagamenti registrati','out:bonifico')+
        card('Carta / POS / SumUp',in_channels['carta_pos_sumup'],str(in_counts['carta_pos_sumup'])+' incassi: circuito specifico non sempre distinto','in:carta_pos_sumup'))
    methods_table=[]
    for key,label in [('contanti','Contanti'),('bonifico','Bonifici'),('carta_pos_sumup','Carta / POS / SumUp'),('addebito','Addebiti'),('altro','Altro'),('non_classificato','Metodo non classificato')]:
        methods_table.append('<tr><td>'+h(label)+'</td><td>'+str(in_counts[key])+'</td><td><a href="'+h(detail_url('in:'+key),quote=True)+'">'+money(in_channels[key])+
            '</a></td><td>'+str(out_counts[key])+'</td><td><a href="'+h(detail_url('out:'+key),quote=True)+'">'+money(out_channels[key])+'</a></td><td><a href="'+h(detail_url('net:'+key),quote=True)+'">'+money(in_channels[key]-out_channels[key])+'</a></td></tr>')
    cash_box=('<section id="bmbl-cassa"><h2>Contanti: incassi e cassa fisica</h2>'
       '<p>Pagamenti registrati in contanti: <strong>'+str(in_counts['contanti'])+' per '+money(in_channels['contanti'])+'</strong>. '
       'Uscite in contanti registrate: <strong>'+str(out_counts['contanti'])+' per '+money(out_channels['contanti'])+'</strong>.</p>'
       '<p>Flusso contabile netto dei contanti nel periodo: <strong>'+money(in_channels['contanti']-out_channels['contanti'])+'</strong>. '
       'Questa differenza NON è il denaro che si trova fisicamente in cassa.</p>'
       '<p><strong>Giacenza fisica: non verificata.</strong> Per confrontarla servono la conta effettiva, '
       'la giacenza iniziale, eventuali versamenti contanti sul conto, prelievi e uscite non ancora annotate. '
       'I trasferimenti tra cassa e banca non sono nuovi ricavi o nuove spese.</p>'
       '<p class="bmbl-dim">Non sono state create operazioni, né spostati importi tra contanti e bonifici.</p></section>')
    def payment_rows():
        rows=[]
        for p in dated_pay:
            rows.append('<tr><td>'+fmt_date(pay_date(p))+'</td><td>#'+str(int(p['id']))+
                        ' · '+h(_ledger_person(p,athletes))+' · '+h(str(p.get('causale') or 'Pagamento'))+'</td><td>'+
                        h(str(p.get('metodo_pagamento') or '—'))+'</td><td>'+money(p['importo'])+'</td></tr>')
        for m in entered_man_in:
            rows.append('<tr><td>'+fmt_date(m['data'])+'</td><td>Entrata manuale #'+str(int(m['id']))+
                        ' · '+h(str(m.get('descrizione') or ''))+'</td><td>'+
                        h(str(m.get('metodo') or '—'))+'</td><td>'+money(m['importo'])+'</td></tr>')
        return ''.join(rows)
    def expense_rows():
        rows=[]
        for x in dated_exp:
            rows.append('<tr><td>'+fmt_date(x.get('data'))+'</td><td>'+
                       h(str(x.get('descrizione') or 'Uscita'))+'</td><td>'+
                       h(str(x.get('metodo') or '—'))+'</td><td>'+money(x['importo'])+
                       '</td><td><a href="/pagamenti/uscite?modifica='+str(int(x['id']))+'">#'+str(int(x['id']))+'</a></td></tr>')
        for m in entered_man_out:
            rows.append('<tr><td>'+fmt_date(m.get('data'))+'</td><td>Uscita manuale · '+
                       h(str(m.get('descrizione') or ''))+'</td><td>'+h(str(m.get('metodo') or '—'))+
                       '</td><td>'+money(m['importo'])+'</td><td>Movimento #'+str(int(m['id']))+'</td></tr>')
        return ''.join(rows)

    # Lifetime summary is computed from the SAME existing authenticated payment
    # classifier and original expense/manual registers, independently of period.
    life_in={k:ZERO for k in in_channels}
    life_out={k:ZERO for k in out_channels}
    life_in_count={k:0 for k in life_in}
    life_out_count={k:0 for k in life_out}
    for item in valid_pay+manual_income:
        kind=inflow_method(item)
        life_in[kind]+=val(item.get('importo'))
        life_in_count[kind]+=1
    for item in expenses+distinct_manual_out:
        kind=outflow_method(item)
        life_out[kind]+=val(item.get('importo'))
        life_out_count[kind]+=1
    life_income=sum(life_in.values(),ZERO)
    life_expense=sum(life_out.values(),ZERO)
    if (life_income!=total_pay+total_man or life_expense!=total_exp+total_extra):
        raise RuntimeError('Totali storici incoerenti con le registrazioni originali')
    misc=('addebito','altro','non_classificato')
    def misc_amount(src):return sum((src[key] for key in misc),ZERO)
    def misc_count(src):return sum(src[key] for key in misc)
    def life_card(label, amount, count, item_name,key):
        return card(label,amount,str(count)+' '+item_name+' registrati',key,'storico')
    lifetime_summary=(
        '<section id="bmbl-total-history" aria-label="Bilancio totale storico">'
        '<h2>Bilancio totale — dall’inizio delle registrazioni</h2>'
        '<p>Riepilogo complessivo sempre visibile, indipendente dal mese selezionato. '
        'Include soltanto registrazioni attive e movimenti manuali classificati, '
        'senza sommare due volte le scritture tecniche.</p>'
        '<h3>Entrate totali per metodo</h3><div class="bmbl-grid">'
        +life_card('Contanti incassati · totale',life_in['contanti'],life_in_count['contanti'],'incassi','in:contanti')
        +life_card('Bonifici incassati · totale',life_in['bonifico'],life_in_count['bonifico'],'incassi','in:bonifico')
        +life_card('Carta / POS / SumUp · totale',life_in['carta_pos_sumup'],life_in_count['carta_pos_sumup'],'incassi','in:carta_pos_sumup')
        +life_card('Altri metodi · totale',misc_amount(life_in),misc_count(life_in_count),'incassi','in:misc')
        +'</div><h3>Uscite totali per metodo</h3><div class="bmbl-grid">'
        +life_card('Bonifici in uscita · totale',life_out['bonifico'],life_out_count['bonifico'],'uscite','out:bonifico')
        +life_card('Contanti in uscita · totale',life_out['contanti'],life_out_count['contanti'],'uscite','out:contanti')
        +life_card('Carta / POS / SumUp · uscite',life_out['carta_pos_sumup'],life_out_count['carta_pos_sumup'],'uscite','out:carta_pos_sumup')
        +life_card('Altri metodi · uscite',misc_amount(life_out),misc_count(life_out_count),'uscite','out:misc')
        +'</div><h3>Totali complessivi</h3><div class="bmbl-grid">'
        +card('Entrate complessive',life_income,'Tutti gli incassi attivi registrati','in','storico')
        +card('Uscite complessive',life_expense,'Tutte le uscite registrate','out','storico')
        +card('Risultato complessivo',life_income-life_expense,'Entrate meno uscite: non equivale a un saldo bancario','net','storico')
        +'</div><p class="bmbl-dim">Gli incassi Carta/POS/SumUp sono una categoria aggregata; '
        'non attribuiamo l’intera cifra al solo circuito SumUp. '
        'Il contante incassato non certifica la giacenza fisica: eventuali versamenti e '
        'trasferimenti tra cassa e banca richiedono verifica separata.</p></section>')
    # Drill-down: reuse the very same included rows and classifier as the card.
    detail_html=''
    detail_parts=str(selected_detail or '').split(':',1)
    direction=detail_parts[0]
    detail_channel=detail_parts[1] if len(detail_parts)==2 else ''
    if direction in ('in','out','net') and detail_channel in ('',*in_channels,'misc'):
        historical=selected_scope=='storico'
        pays=valid_pay if historical else dated_pay
        manual_i=manual_income if historical else entered_man_in
        exp=expenses if historical else dated_exp
        manual_o=distinct_manual_out if historical else entered_man_out
        def match(method):
            return not detail_channel or (method in misc if detail_channel=='misc' else method==detail_channel)
        rows=[]
        def record(kind,source,record,date,method,person,reason,reference):
            if not match(method):return
            amount=val(record.get('importo'))
            rows.append((str(date or ''),kind,amount,
                '<article class="bmbl-ledger-entry" data-record-id="'+str(int(record['id']))+'"><div class="bmbl-ledger-head"><strong>'+h(person if person!='—' else str(reason or source))+
                '</strong><strong>'+money(amount)+'</strong></div><div>'+fmt_date(date)+' · '+h(method)+'</div><div>'+h(str(reason or '—'))+
                '</div><small>'+h(kind)+' · '+h(source)+' #'+str(int(record['id']))+' · '+reference+'</small></article>', 
                int(record.get('tesserato_id') or 0) if source=='Pagamento' and int(record.get('tesserato_id') or 0) in athletes else 0,
                str(reason or '').casefold()))
        if direction in ('in','net'):
            for p in pays:
                competence=(str(p.get('mese') or '')+'/'+str(p.get('anno') or '')) if p.get('mese') and p.get('anno') else '—'
                record('Entrata','Pagamento',p,pay_date(p),inflow_method(p),_ledger_person(p,athletes),
                    str(p.get('causale') or 'Pagamento')+' · competenza '+competence,'ID #'+str(int(p['id'])))
            for m in manual_i:
                record('Entrata','Movimento manuale',m,m.get('data'),inflow_method(m),'—',m.get('descrizione'),'ID #'+str(int(m['id'])))
        if direction in ('out','net'):
            for x in exp:
                record('Uscita','Uscita documentata',x,x.get('data'),outflow_method(x),'—',x.get('descrizione'),
                    '<a href="/pagamenti/uscite?modifica='+str(int(x['id']))+'">Apri uscita e giustificativo</a>')
            for m in manual_o:
                record('Uscita','Movimento manuale',m,m.get('data'),outflow_method(m),'—',m.get('descrizione'),'ID #'+str(int(m['id'])))
        rows.sort(key=lambda x:_ledger_date_key(x[0]),reverse=True)
        from collections import Counter
        distinct_people=len({x[4] for x in rows if x[4] and x[1]=='Entrata'})
        denominations=Counter((('Iscrizioni' if 'iscri' in x[5] or 'tesserament' in x[5] else 'Mensilità' if any(k in x[5] for k in ('mensil','quota','retta')) else 'Altri incassi'),x[2]) for x in rows if x[1]=='Entrata')
        breakdown=''.join('<li>'+h(cat)+': '+str(n)+' × '+money(amount)+' = '+money(amount*n)+'</li>' for (cat,amount),n in sorted(denominations.items()))
        count_note=('<p>Atlete distinte collegate: <strong>'+str(distinct_people)+'</strong> · '+str(sum(1 for x in rows if x[1]=='Entrata' and not x[4]))+' entrate senza anagrafica collegata.</p><ul>'+breakdown+'</ul>') if direction in ('in','net') else ''
        detail_in=sum((x[2] for x in rows if x[1]=='Entrata'),ZERO)
        detail_out=sum((x[2] for x in rows if x[1]=='Uscita'),ZERO)
        detail_total=detail_in if direction=='in' else detail_out if direction=='out' else detail_in-detail_out
        detail_html=('<section id="bmbl-detail"><h2>Dettaglio '+h({'in':'entrate','out':'uscite','net':'risultato netto'}[direction])+
           ' · '+h('Tutto lo storico' if historical else period)+' · '+h(detail_channel or 'tutti i metodi')+'</h2>'+
           '<p><strong>'+money(detail_total)+'</strong> · '+str(len(rows))+' registrazioni</p>'+
           '<p>Entrate '+money(detail_in)+' · Uscite '+money(detail_out)+'</p>'+
           count_note+'<p class="bmbl-dim">Elenco completo: tutte le registrazioni sono visibili senza paginazione.</p>'+
           '<div class="bmbl-ledger-list">'+(''.join(x[3] for x in rows) or '<p>Nessun movimento</p>')+
           '</div><p><a href="/owner/bilanci?mese='+h(period)+'">Chiudi dettaglio</a></p></section>')
    # Keep cash-date and quota competence visibly separate. Historical records
    # are never silently moved into another cash month to make figures match.
    competence_pay=[p for p in valid_pay if _ledger_competence(p) and (period=='tutto' or _ledger_competence(p)==period)]
    undated_pay=[p for p in valid_pay if not ym(pay_date(p))]
    relevant_undated=[p for p in undated_pay if period=='tutto' or _ledger_competence(p)==period or not _ledger_competence(p)]
    shifted_pay=[p for p in valid_pay if _ledger_competence(p) and ym(pay_date(p)) and _ledger_competence(p)!=ym(pay_date(p))
                 and (period=='tutto' or period in (_ledger_competence(p),ym(pay_date(p))))]
    conflicting_pay=[p for p in valid_pay if len({_ledger_date_key(d) for d in linked.get(int(p['id']),[])})>1
                 and (period=='tutto' or period in (_ledger_competence(p),ym(pay_date(p))) or any(ym(d)==period for d in linked.get(int(p['id']),[])))]
    def audit_sum(items):
        return sum((val(p.get('importo')) for p in items),ZERO)
    def audit_link(key,items,label):
        return '<a href="'+h(detail_url('audit:'+key),quote=True)+'">'+h(label)+' · '+str(len(items))+' · '+money(audit_sum(items))+'</a>'
    audit_box=('<section id="bmbl-date-audit"><h2>Controllo registrazioni e date</h2>'
        '<p>Il bilancio di cassa usa la data di incasso; la competenza indica il mese della quota. Sono due viste diverse, non importi da sommare.</p>'
        '<p>'+audit_link('competenza',competence_pay,'Quote registrate per competenza')+'</p>'
        '<p>'+audit_link('senza_data',relevant_undated,'Pagamenti senza data di incasso riconosciuta')+'</p>'
        '<p>'+audit_link('date_diverse',shifted_pay,'Competenza e incasso in mesi diversi')+'</p>'
        '<p>'+audit_link('date_conflitto',conflicting_pay,'Pagamenti con più date contabili discordanti')+'</p>'
        '<p>Le registrazioni senza data restano nello storico; quelle senza competenza sono visibili per data di incasso. Nessuna data viene inventata o modificata.</p>'
        '<p><a href="/contabilita/verifica">Controllo movimenti tecnici e giustificativi</a> · <a href="/owner/bilanci/verifica.csv">Scarica registro di verifica completo (CSV / Excel)</a></p></section>')
    audit_groups={'competenza':('Quote per competenza',competence_pay),'senza_data':('Pagamenti senza data riconosciuta',relevant_undated),
                  'date_diverse':('Competenza e incasso differenti',shifted_pay),'date_conflitto':('Date contabili discordanti',conflicting_pay)}
    if direction=='audit' and detail_channel in audit_groups:
        label,items=audit_groups[detail_channel]
        audit_rows=[]
        for p in items:
            source_dates=', '.join(str(d) for d in linked.get(int(p['id']),[])) or '—'
            fields=' · '.join(k+': '+str(p[k]) for k in ('data_pagamento','data_incasso','paid_at','data') if p.get(k)) or '—'
            audit_rows.append('<tr><td>'+fmt_date(pay_date(p))+'</td><td>Pagamento #'+str(int(p['id']))+'</td><td>'+h(_ledger_person(p,athletes))+
                '</td><td>'+h(str(p.get('causale') or 'Pagamento'))+' · '+h(_ledger_competence(p) or 'Competenza non indicata')+
                '</td><td>'+h(inflow_method(p))+'</td><td>'+money(p['importo'])+'</td><td>'+h('Date prima nota: '+source_dates+' · '+fields)+'</td></tr>')
        detail_html=('<section id="bmbl-detail"><h2>'+h(label)+' · '+h(period)+'</h2><p><strong>'+money(audit_sum(items))+
            '</strong> · '+str(len(items))+' registrazioni</p><div class="bmbl-scroll"><table class="bmbl-detail-table"><thead><tr><th>Incasso</th><th>ID</th><th>Nominativo</th><th>Causale / competenza</th><th>Metodo</th><th>Importo</th><th>Date originali</th></tr></thead><tbody>'+
            (''.join(audit_rows) or '<tr><td colspan="7">Nessun movimento</td></tr>')+'</tbody></table></div></section>')
    warning_parts=[]
    mirrors=_expense_mirror_matches(unclassified,expenses)
    if mirrors:warning_parts.append(str(len(mirrors))+' scrittura/e tecniche abbinate a uscite già registrate, conteggiate una volta sola')
    unresolved=[m for m in unclassified if int(m['id']) not in mirrors]
    if unresolved:warning_parts.append(str(len(unresolved))+' movimento/i tecnici non classificati separati dagli incassi e dalle uscite ufficiali, senza conteggio aggiuntivo')
    if manual_duplicates:warning_parts.append(str(len(manual_duplicates))+' movimento/i manuale/i simili a giustificativi: possibili coincidenze da esaminare, mantenuti nel calcolo A237 senza cancellazioni')
    if any(len(d)>1 for d in linked.values()):warning_parts.append('Presenti pagamenti con più movimenti di entrata collegati: controllare la prima nota')
    warning='<p class="bmbl-notice">'+h('; '.join(warning_parts))+'. Nessun movimento è stato modificato.</p>' if warning_parts else ''
    references=''  # Entries are rendered from real records, never hardcoded recipients.

    css=(
      '<style>.bmbl{max-width:1080px;margin:18px auto 100px;padding:12px;color:#ecf5ff;box-sizing:border-box}'
      '.bmbl *{box-sizing:border-box}.bmbl h1,.bmbl h2,.bmbl h3{color:#fff}.bmbl a{color:#bef0ff}'
      '.bmbl .bmbl-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:20px 0}'
      '.bmbl-card{position:relative;border:1px solid #537b94;background:#19364e;border-radius:14px;padding:18px;min-width:0}'
      '.bmbl-card-link{display:block;margin-top:10px;font-weight:700}.bmbl-card-link:after{content:"";position:absolute;inset:0}.bmbl-card:focus-within{outline:2px solid #bef0ff}.bmbl-card span,.bmbl-card small{display:block;color:#cbdfea}.bmbl-card strong{display:block;font-size:clamp(20px,3vw,26px);margin:8px 0;overflow-wrap:anywhere}'
      '.bmbl section{background:#0f283d;border:1px solid #456983;border-radius:14px;margin:16px 0;padding:16px}'
      '.bmbl table{border-collapse:collapse;width:100%}.bmbl td,.bmbl th{text-align:left;vertical-align:top;border-bottom:1px solid #35546c;padding:10px;overflow-wrap:anywhere}'
      '.bmbl .bmbl-scroll{overflow-x:auto}.bmbl .bmbl-scroll table{min-width:640px}'
      '.bmbl-ledger-list{display:grid;gap:8px}.bmbl-ledger-entry{border:1px solid #456983;border-radius:10px;padding:12px;background:#19364e;line-height:1.55}.bmbl-ledger-head{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}.bmbl-ledger-entry small{color:#cbdfea;overflow-wrap:anywhere}'
      '.bmbl-notice{line-height:1.6;border:1px solid #677785;border-radius:12px;padding:12px;background:#1b3346}'
      '.bmbl input,.bmbl select,.bmbl button{padding:10px;border-radius:9px;font:inherit}'
      '.bmbl p{line-height:1.55}.bmbl .bmbl-dim{color:#b7ccda;font-size:.92em}'
      '@media(max-width:640px){.bmbl .bmbl-grid{grid-template-columns:1fr 1fr;gap:8px}.bmbl-card{padding:12px}'
      '.bmbl-card strong{font-size:20px}.bmbl .bmbl-scroll table{min-width:0;display:block}'
      '.bmbl .bmbl-scroll thead{display:none}.bmbl .bmbl-scroll tbody{display:block}'
      '.bmbl .bmbl-scroll tr{display:block;margin:8px 0;padding:9px;border:1px solid #3d647c;border-radius:10px}'
      '.bmbl .bmbl-scroll td{display:block;padding:5px;border:0}.bmbl .bmbl-scroll td:before{color:#b4d1df;font-weight:700}'
      '.bmbl-in td:nth-child(1):before,.bmbl-out td:nth-child(1):before{content:"Data: "}'
      '.bmbl-in td:nth-child(2):before,.bmbl-out td:nth-child(2):before{content:"Operazione: "}'
      '.bmbl-in td:nth-child(3):before,.bmbl-out td:nth-child(3):before{content:"Metodo: "}'
      '.bmbl-in td:nth-child(4):before,.bmbl-out td:nth-child(4):before{content:"Importo: "}'
      '.bmbl-out td:nth-child(5):before{content:"Dettaglio: "}'
      '.bmbl-detail-table td:nth-child(1):before{content:"Data: "}.bmbl-detail-table td:nth-child(2):before{content:"Origine: "}'
      '.bmbl-detail-table td:nth-child(3):before{content:"Nominativo: "}.bmbl-detail-table td:nth-child(4):before{content:"Causale: "}'
      '.bmbl-detail-table td:nth-child(5):before{content:"Metodo: "}.bmbl-detail-table td:nth-child(6):before{content:"Importo: "}.bmbl-detail-table td:nth-child(7):before{content:"Riferimento: "}'
      '.bmbl-methods td:nth-child(1):before{content:"Metodo: "}.bmbl-methods td:nth-child(2):before{content:"N. incassi: "}'
      '.bmbl-methods td:nth-child(3):before{content:"Entrate: "}.bmbl-methods td:nth-child(4):before{content:"N. uscite: "}'
      '.bmbl-methods td:nth-child(5):before{content:"Uscite: "}.bmbl-methods td:nth-child(6):before{content:"Flusso netto: "}}'
      '</style>')
    return (
       '<main id="bm-owner-bilanci" class="bmbl">'+css+
       '<a href="/mobile">‹ Home Owner</a><h1>Bilanci</h1>'
       '<p>Incassi, uscite e movimenti del gestionale originale. Consulta i dati senza nuove registrazioni.</p>'
       '<form action="/owner/bilanci" method="get"><label for="bmbl-period">Periodo </label>'
       '<select id="bmbl-period" name="mese"><option value="tutto"'+(' selected' if period=='tutto' else '')+'>Tutto lo storico</option>'
       +''.join('<option value="'+h(k)+'"'+(' selected' if period==k else '')+'>'+h(k)+'</option>'
                 for k in sorted(set([datetime.now(ZoneInfo('Europe/Rome')).strftime('%Y-%m')]+
                                     [ym(pay_date(p)) for p in valid_pay if ym(pay_date(p))]+[_ledger_competence(p) for p in valid_pay if _ledger_competence(p)]+
                                     [ym(x.get('data')) for x in expenses if ym(x.get('data'))]+
                                     [ym(x['data']) for x in manual_income+manual_out if ym(x['data'])]),reverse=True))+
       '</select> <button type="submit">Mostra</button></form>'
       +'<div class="bmbl-grid">'+header_cards+'</div>'+detail_html+audit_box+cash_box+lifetime_summary
       +missing_note+'<p class="bmbl-dim">'+h(canonical_status)+
       '. I flussi bancari e contanti non attestano la giacenza effettiva del conto o della cassa.</p>'
       +warning+references+
       '<section><h2>Entrate e uscite per metodo</h2><div class="bmbl-scroll"><table class="bmbl-methods">'
       '<thead><tr><th>Metodo</th><th>N. incassi</th><th>Entrate</th><th>N. uscite</th><th>Uscite</th><th>Flusso netto</th></tr></thead><tbody>'+
       ''.join(methods_table)+'</tbody></table></div></section>'+
       '<section><h2>Entrate nel periodo ('+str(len(incoming))+')</h2><div class="bmbl-scroll">'
       '<table class="bmbl-in"><thead><tr><th>Data</th><th>Operazione</th><th>Metodo</th><th>Importo</th></tr></thead><tbody>'+
       (payment_rows() or '<tr><td colspan="4">Nessuna entrata nel periodo</td></tr>')+'</tbody></table></div></section>'+
       '<section><h2>Uscite nel periodo ('+str(len(outgoing))+')</h2><div class="bmbl-scroll">'
       '<table class="bmbl-out"><thead><tr><th>Data</th><th>Operazione</th><th>Metodo</th><th>Importo</th><th>Dettaglio</th></tr></thead><tbody>'+
       (expense_rows() or '<tr><td colspan="5">Nessuna uscita nel periodo</td></tr>')+'</tbody></table></div></section>'+
       '<p><a href="/pagamenti">Pagamenti</a> · <a href="/pagamenti/uscite">Uscite e giustificativi</a></p></main>')



def _bodymind_operator_named_payments(conn, question):
    """Deterministic Owner-only read of existing payments, grouped by athlete.

    The cloud planner cannot substitute guesses for registered payment methods.
    This function only handles requests for NAMES; all other operator prompts
    fall through untouched to the original chat handler.
    """
    import unicodedata
    from collections import defaultdict
    from datetime import datetime
    from decimal import Decimal
    from zoneinfo import ZoneInfo
    from asd_app.bodymind_a237_finance_truth import payment_active, payment_channel

    raw=str(question or '')[:2000].strip()
    normal=unicodedata.normalize('NFKD',raw)
    normal=''.join(ch for ch in normal if not unicodedata.combining(ch)).casefold()
    normal=' '.join(normal.split())
    if not raw or not re.search(r'\b(chi|quali|quale|elenca\w*|lista|mostra\w*|nominativ\w*|alliev\w*|atlet\w*|ragazz\w*)\b',normal):
        return None
    if not re.search(r'\b(pagat\w*|incassat\w*|versat\w*|pagament\w*|bonific\w*|contant\w*)\b',normal):
        return None
    if (re.search(r'\b(non\s+(?:ha|hanno|pagat\w*|ancora)|mancant\w*|insolut\w*|da\s+pagare)\b',normal)
            or re.search(r'\b(registra\w*|modifica\w*|elimina\w*|annulla\w*|rimborsa\w*|sposta\w*)\b',normal)):
        return None
    if re.search(r'\b(contant\w*|cash)\b',normal):
        method='contanti';label='contanti'
    elif re.search(r'\b(bonific\w*)\b',normal):
        method='bonifico';label='bonifico'
    elif re.search(r'\b(sumup|pos|carta|carte)\b',normal):
        method='carta_pos_sumup';label='Carta / POS / SumUp'
    else:
        return None

    months={'gennaio':1,'febbraio':2,'marzo':3,'aprile':4,'maggio':5,'giugno':6,
            'luglio':7,'agosto':8,'settembre':9,'ottobre':10,'novembre':11,'dicembre':12}
    m=next((v for name,v in months.items() if re.search(r'\b'+name+r'\b',normal)),None)
    year_match=re.search(r'\b(20\d{2})\b',normal)
    year=int(year_match.group(1)) if year_match else (datetime.now(ZoneInfo('Europe/Rome')).year if m else None)
    # Default to actual cash date like Bilanci; explicit competence requests retain the quota filter.
    competence=bool(re.search(r'\b(competenza|mensilit\w*|quota\s+(?:di|del))\b',normal))
    linked=_ledger_linked_dates(conn)
    athletes={int(r['id']):dict(r) for r in conn.execute('SELECT id,nome,cognome FROM tesserati')}
    payments=[dict(r) for r in conn.execute('SELECT * FROM pagamenti ORDER BY id DESC')]
    sums=defaultdict(lambda:Decimal('0.00'))
    counts=defaultdict(int)
    orphans=[]
    total=Decimal('0.00');selected=0
    for p in payments:
        if not payment_active(p) or payment_channel(p.get('metodo_pagamento'))!=method:
            continue
        if competence:
            if m is not None and _ledger_competence(p)!=f'{year:04d}-{m:02d}':continue
            if m is None and year is not None and not (_ledger_competence(p) or '').startswith(str(year)+'-'):continue
        else:
            paid_month=_ledger_month(_ledger_payment_date(p,linked))
            if m is not None and paid_month!=f'{year:04d}-{m:02d}':continue
            if m is None and year is not None and (not paid_month or not paid_month.startswith(str(year)+'-')):continue
        amount=Decimal(str(p.get('importo') or 0))
        if not amount.is_finite() or amount<=0:
            raise ValueError('Importo pagamento non valido')
        tid=int(p.get('tesserato_id') or 0)
        total+=amount;selected+=1
        if tid not in athletes:
            orphans.append(int(p['id']))
            continue
        sums[tid]+=amount;counts[tid]+=1
    def euro(value):
        return f'{value:,.2f}'.replace(',', '_').replace('.', ',').replace('_','.')+' €'
    names=[]
    lines=[]
    for tid in sorted(sums, key=lambda key:(str(athletes[key].get('cognome') or '').casefold(),
                                        str(athletes[key].get('nome') or '').casefold(),key)):
        person=athletes[tid]
        fullname=(' '.join(str(person.get(k) or '').strip() for k in ('nome','cognome'))).strip()
        if not fullname:fullname='Tesserata #'+str(tid)
        lines.append(fullname+' — '+euro(sums[tid])+' ('+str(counts[tid])+
                     (' pagamento)' if counts[tid]==1 else ' pagamenti)'))
        names.append({'id':tid,'name':fullname,'payments':counts[tid],'amount':str(sums[tid])})
    period=((' · competenza ' if competence else ' · incasso effettivo ')+str(m).zfill(2)+'/'+str(year) if m is not None else
            ' · anno '+str(year) if year is not None else ' · tutto lo storico')
    warning=(' '+str(len(orphans))+' pagamenti senza anagrafica collegata: ID '+', '.join(str(k) for k in orphans[:20])+'.') if orphans else ''
    suffix=(' La categoria Carta/POS/SumUp è aggregata: il metodo non prova che ogni pagamento sia transitato dal solo SumUp.'
            if method=='carta_pos_sumup' else '')
    reply=('Allieve che hanno pagato in '+label+period+': '+str(len(names))+
           ' nominativi, '+str(selected)+' pagamenti, totale '+euro(total)+'. '+
           ('\n'.join(lines) if lines else 'Nessuna allieva con pagamenti attivi per questo filtro.')+
           warning+suffix+' Il totale riguarda i pagamenti delle atlete, non eventuali entrate manuali senza anagrafica.')
    return {'text':reply,'mode':'finance_athlete_names','cloud_ai':False,'allow_device_ai':False,
            'method':method,'period':period,'athletes_count':len(names),
            'count':selected,'amount':str(total),'names':names,
            'links':[{'label':'Pagamenti','href':'/pagamenti'},
                     {'label':'Bilanci: dettaglio','href':'/owner/bilanci?mese='+((str(year)+'-'+str(m).zfill(2)) if m is not None else 'tutto')+'&voce=in:'+method+'#bmbl-detail'}]}


def install(app):
    from asd_app.core import admin_required, auth, has_role, db, layout
    # Validate the private ledger in read-only mode. The optional Bilanci view
    # must NEVER prevent the original management app from booting.
    import sqlite3
    verify=None
    try:
        verify=sqlite3.connect('file:/data/tenants/default/asd.db?mode=ro',uri=True,timeout=20)
        verify.row_factory=sqlite3.Row
        verify.execute('PRAGMA query_only=ON')
        preview=owner_bilanci_html(verify,'')
        full=owner_bilanci_html(verify,'tutto')
        if (any(s not in preview for s in ('id="bm-owner-bilanci"','Entrate registrate','Uscite registrate','Risultato del periodo','Contanti incassati')) or
                'Non determinabile' in preview or 'Non determinabile' in full or
                'Tutto lo storico' not in full):
            raise RuntimeError('Bilanci template integrity check')
        cards_month=re.findall(r'<article class="bmbl-card"><span>(.*?)</span><strong>(.*?)</strong>',preview)
        cards_history=re.findall(r'<article class="bmbl-card"><span>(.*?)</span><strong>(.*?)</strong>',full)
        if len(cards_month)!=19 or len(cards_history)!=19:
            raise RuntimeError('Bilanci expected eight period cards and eleven lifetime cards')
        section_pattern=r'<section id="bmbl-total-history".*?</section>'
        current_total=re.search(section_pattern,preview,re.S)
        historical_total=re.search(section_pattern,full,re.S)
        if not current_total or not historical_total or current_total.group(0)!=historical_total.group(0):
            raise RuntimeError('Historical summary missing or changed with period selection')
        audit=_audit_channel_readonly(verify)
        import json
        print('BODYMIND A382 MONTHLY AGGREGATE '+json.dumps(_monthly_finance_diagnostic(verify),ensure_ascii=False),flush=True)
        if audit['canonical']['status']!='OK' or audit['mismatches']:
            raise RuntimeError('Bilanci totals do not match canonical accounting truth')
        # Cross-check the Operator's real athlete names and totals against A237.
        # Never log member names or identifying information.
        for question,channel_key in (
                ('Chi ha pagato in contanti?','contanti'),
                ('Quali allieve hanno pagato con bonifico?','bonifico'),
                ('Elencami le allieve che hanno pagato con carta','carta_pos_sumup')):
            actual=_bodymind_operator_named_payments(verify,question)
            expected=audit['channels'][channel_key]
            if (actual is None or actual['count']!=expected['pagamenti_n']
                    or Decimal(actual['amount'])!=Decimal(expected['pagamenti_euro'])
                    or len(actual['names'])!=actual['athletes_count']):
                raise RuntimeError('Operator named payments mismatch '+channel_key)
        print('BODYMIND OPERATOR NAMED PAYMENTS PREFLIGHT PASS (CASH/BANK/POS; NO NAMES LOGGED)',flush=True)
        print('BODYMIND OWNER BILANCI LIFETIME-AND-PERIOD PREFLIGHT PASS (19 CARDS, 6 CHANNELS)',flush=True)
    except Exception as exc:
        print('BODYMIND OWNER BILANCI PREFLIGHT WARNING: '+type(exc).__name__,flush=True)
    finally:
        if verify is not None:
            verify.close()

    @app.get('/owner/bilanci',endpoint='bm_owner_bilanci_readonly')
    @admin_required
    def owner_bilanci_readonly():
        if not auth() or not has_role('admin'):
            from flask import abort
            abort(403)
        conn=None
        invalid=False
        try:
            conn=db()
            conn.execute('PRAGMA query_only=ON')
            page=owner_bilanci_html(conn,request.args.get('mese',''),request.args.get('voce',''),request.args.get('ambito','periodo'))
        except Exception as exc:
            # Never invent balances and never disrupt other management routes.
            invalid=True
            print('BODYMIND OWNER BILANCI READ WARNING: '+type(exc).__name__,flush=True)
            page=('<main style="max-width:760px;margin:28px auto;padding:18px">'
                  '<h1>Bilanci: controllo dati necessario</h1>'
                  '<p>Non posso confermare i totali in questo momento. '
                  'Le registrazioni originali non sono state cambiate.</p>'
                  '<p><a href="/pagamenti">Apri Pagamenti</a> · '
                  '<a href="/pagamenti/uscite">Apri Uscite</a> · '
                  '<a href="/mobile">Torna alla Home Owner</a></p></main>')
        finally:
            if conn is not None:
                conn.close()
        res=make_response(layout(page),503 if invalid else 200)
        res.headers['Cache-Control']='private, no-store'
        res.headers['Vary']='Cookie'
        res.headers['X-BodyMind-Bilanci']='READONLY-20261111'
        return res

    @app.get('/owner/bilanci/verifica.csv',endpoint='bm_owner_finance_audit_csv')
    @admin_required
    def owner_finance_audit_csv():
        from flask import Response,abort
        if not auth() or not has_role('admin'):abort(403)
        conn=None
        try:
            conn=db()
            conn.execute('PRAGMA query_only=ON')
            data=ledger_audit_csv(conn)
        except Exception as exc:
            print('BODYMIND A381 AUDIT EXPORT WARNING: '+type(exc).__name__,flush=True)
            return 'Registro non disponibile: nessun dato è stato modificato.',503
        finally:
            if conn is not None:conn.close()
        response=Response(data,mimetype='text/csv')
        response.headers['Content-Disposition']='attachment; filename="bodymind-verifica-contabile.csv"'
        response.headers['Cache-Control']='private, no-store, max-age=0'
        response.headers['Vary']='Cookie'
        return response

    @app.get(CHECK,endpoint='bm375_manual_check')
    @admin_required
    def reconciliation():
        c=db()
        try:page=review_html(c)
        finally:c.close()
        res=make_response(layout(page))
        res.headers['Cache-Control']='private, no-store'
        res.headers['X-BodyMind-Accounting']='A375'
        return res

    @app.before_request
    def obsolete_payment_route():
        if not auth() or not has_role('admin'):return None
        if request.method=='GET' and request.path=='/impostazioni/pagamenti-online':
            return None if request.args.get('storico')=='1' else redirect(SUMUP,302)
        if request.method=='POST' and request.path=='/impostazioni/pagamenti-online/link':
            return layout('<main><h1>Link individuali disattivati</h1><p>BodyMind usa il link SumUp '
              'unico a importo libero. I precedenti restano conservati.</p>'
              '<a href="/impostazioni/sumup-libero">Apri SumUp link unico</a></main>'),409
        # No mandatory outgoing-expense reconciliation. The original ledger
        # remains untouched; show the verified Owner accounting view instead.
        if request.method=='GET' and request.path=='/contabilita' and request.args.get('originale')!='1':
            return redirect('/owner/bilanci',302)
        return None

    # Operator names-by-payment-method: deterministic answer precedes the
    # cloud-first planner; only authenticated administrators may read names.
    @app.before_request
    def owner_operator_payment_names():
        if request.method!='POST' or request.path!='/operatore-bodymind/chat':
            return None
        if not auth() or not has_role('admin'):
            return None  # Original @login_required route owns the rejection.
        payload=request.get_json(silent=True) or {}
        if not isinstance(payload,dict):
            return None
        question=str(payload.get('message') or payload.get('question') or payload.get('text') or '')
        # Quickly reject unrelated prompts without querying the database.
        if not any(token in question.casefold() for token in ('contant','cash','bonific','sumup','carta','pos')):
            return None
        conn=None
        try:
            conn=db()
            conn.execute('PRAGMA query_only=ON')
            result=_bodymind_operator_named_payments(conn,question)
            if result is None:return None
            from flask import jsonify
            response=jsonify(result)
            response.headers['Cache-Control']='private, no-store'
            response.headers['Vary']='Cookie'
            response.headers['X-BodyMind-Operator-Fact']='payment-names-readonly'
            return response
        except Exception as exc:
            # Do not let a cloud model invent member names when the deterministic
            # query fails; preserve the original app and data.
            print('BODYMIND OPERATOR PAYMENT NAMES WARNING: '+type(exc).__name__,flush=True)
            from flask import jsonify
            response=jsonify({'text':'Non riesco a verificare in modo affidabile i nominativi dei pagamenti in questo momento. I dati non sono stati modificati.',
                              'mode':'finance_read_error','cloud_ai':False,'allow_device_ai':False})
            response.status_code=503
            response.headers['Cache-Control']='private, no-store'
            return response
        finally:
            if conn is not None:conn.close()

    @app.after_request
    def login_tenant_inline(response):
        if request.method not in ('GET','POST') or response.status_code not in (200,400,401,403) or response.mimetype!='text/html' or response.direct_passthrough:
            return response
        # The public login form itself decides which tenants are available.
        if request.path.rstrip('/') not in ('','/login','/accesso'):return response
        old=response.get_data(as_text=True)
        new=login_tenant_listbox(old)
        if new!=old:
            response.set_data(new)
            response.headers.pop('ETag',None)
            response.headers['Cache-Control']='private, no-store'
            response.headers['X-BodyMind-Login']='A383-inline-tenant'
        return response

    @app.after_request
    def navigation(response):
        if (request.method!='GET' or response.status_code!=200 or
            response.mimetype!='text/html' or response.direct_passthrough or
            not auth() or not has_role('admin')):return response
        old=response.get_data(as_text=True)
        new=nav_html(old,request.path.rstrip('/') or '/')
        if new!=old:
            response.set_data(new)
            response.headers.pop('ETag',None)
            response.headers['Cache-Control']='private, no-store'
        return response

    # Disable only the legacy A293 per-athlete offer insertion on Family Home.
    callbacks=app.after_request_funcs.get(None,[])
    old=[x for x in callbacks if getattr(x,'__name__','')=='bodymind_a293_family_sumup_offer']
    for x in old:callbacks.remove(x)
    print('BODYMIND A375 READY: Uscite visible, shared SumUp replaces individual, review screen active, legacy family CTA removed='+str(len(old)),flush=True)
