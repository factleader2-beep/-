#!/usr/bin/env python3
"""Collect public metadata from Naver API HUB, optionally Naver section HTML,
public Customs API and KAMIS. News search timestamps are NAVER receipt times,
NOT necessarily first-original publication times. Sources are explicit.

Run: python collector.py --output public_feed.json
Credentials must be environment variables; nothing secret is written to output.
Never put embargo material or contact lists into this public JSON.
"""
from __future__ import annotations
import argparse
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

UTC = dt.timezone.utc
KST = dt.timezone(dt.timedelta(hours=9))
NOW = lambda: dt.datetime.now(UTC)
UA = "RetailDeskPublicMonitor/2.0 (+administration contact via repo owner)"
NAVER_SECTION = 'https://news.naver.com/breakingnews/section/101/310'
NAVER_HUB = 'https://naverapihub.apigw.ntruss.com/search/v1/news'
NAVER_LEGACY = 'https://openapi.naver.com/v1/search/news.json'
KAMIS_API = 'https://www.kamis.or.kr/service/price/xml.do'
CUSTOMS_API = 'https://apis.data.go.kr/1220000/Itemtrade/getItemtradeList'
KAMIS_REFERENCE = 'https://www.kamis.or.kr/customer/reference/openapi_list.do?action=detail&boardno=1'
CUSTOMS_REFERENCE = 'https://www.data.go.kr/data/15101609/openapi.do'
SEARCH_TERMS = [
  '유통업계', '식품업계', '대형마트', '편의점', '프랜차이즈',
  '외식업계', '화장품 수출', 'K뷰티', '온라인쇼핑',
  '정부 유통 규제', '[단독] 유통', '[단독] 식품', '[단독] 화장품',
]
# HS headings, not all product variants. Link and HS hierarchy should be checked
# before a newsroom attributes a category's total to an industry.
HS_WATCH = [
  ('3304','화장품·메이크업 등 (HS 3304)'),
  ('1905','베이커리·과자류 등 (HS 1905)'),
  ('0901','커피 (HS 0901)'),
]
FOCUS_KAMIS = ('당근','토마토','김')
RE_TAG = re.compile(r'<[^>]*>')
RE_EXCLUSIVE = re.compile(r'^\s*[\[【](?:단독|특종)[\]】]')
RE_MAJOR = re.compile(r'과징금|규제|인수|합병|철수|리콜|유출|폐점|수출|관세|담합|가격|최대|최저|적자|흑자|공정위|개인정보|인상|인하|수사|압수수색')


def retrieve(url, headers=None, timeout=17):
    req = Request(url, headers={'User-Agent': UA, 'Accept':'application/json,application/xml,text/xml,text/html', **(headers or {})})
    with urlopen(req,timeout=timeout) as r:
        return r.read().decode('utf-8','replace')


def clean(s):
    return re.sub(r'\s+',' ',html.unescape(RE_TAG.sub('',str(s or '')))).strip()


def rfc_to_iso(s):
    try: return email.utils.parsedate_to_datetime(s).astimezone(UTC).isoformat()
    except Exception: return ''


def valid_http_url(s):
    try:
        u=urlsplit(str(s or ''))
        return bool(u.scheme in ('https','http') and u.hostname)
    except Exception: return False


def month_before(day, delta=1):
    y, m = day.year, day.month-delta
    while m <= 0: y,m=y-1,m+12
    return f'{y:04d}{m:02d}'


def row(title, url, source, when='', category='', section='', summary='', matched_keywords=None):
    url=str(url or '').strip()
    title=clean(title)
    if not title or not valid_http_url(url): return None
    return {
      'id': hashlib.sha256(url.encode()).hexdigest()[:16],
      'title':title, 'url':url, 'source':clean(source), 'summary':clean(summary)[:280],
      'published_at':when, 'timestamp_basis':'네이버에 제공된 시각' if when else '시각 미확인',
      'section':section, 'category':category,
      'is_exclusive':bool(RE_EXCLUSIVE.match(title)),
      'importance':'주요' if RE_MAJOR.search(title) else '관심',
      'matched_keywords':matched_keywords or [],
    }


def collect_naver_api():
    hub_id=os.environ.get('NAVER_HUB_CLIENT_ID','').strip()
    hub_secret=os.environ.get('NAVER_HUB_CLIENT_SECRET','').strip()
    legacy_id=os.environ.get('NAVER_CLIENT_ID','').strip()
    legacy_secret=os.environ.get('NAVER_CLIENT_SECRET','').strip()
    if hub_id and hub_secret:
        base=NAVER_HUB
        headers={'X-NCP-APIGW-API-KEY-ID':hub_id,'X-NCP-APIGW-API-KEY':hub_secret}
        mode='NAVER API HUB (공식 검색 API)'
    elif legacy_id and legacy_secret:
        base=NAVER_LEGACY
        headers={'X-Naver-Client-Id':legacy_id,'X-Naver-Client-Secret':legacy_secret}
        mode='NAVER 구 개발자센터 검색 API (기존 발급키만)'
    else: return [],{'status':'needs_key','detail':'NAVER API HUB Client ID/Secret 미설정','count':0}
    all_rows=[]; failures=[]; calls=0
    for term in SEARCH_TERMS:
        params={'query':term,'display':'55','start':'1','sort':'date'}
        if base==NAVER_HUB: params['format']='json'
        try:
            obj=json.loads(retrieve(base+'?'+urlencode(params),headers=headers))
            if not isinstance(obj.get('items'),list):raise ValueError('missing items array')
            calls+=1
            for i in obj['items']:
                url=i.get('link') or i.get('originallink')
                original=i.get('originallink') or url
                host=urlsplit(original or '').hostname or '네이버 뉴스'
                x=row(i.get('title'),url,host,when=rfc_to_iso(i.get('pubDate','')),category='검색 API',summary=i.get('description'), matched_keywords=[term])
                if x:
                    x['original_url']=original if valid_http_url(original) else ''
                    x['api_provider']='NAVER API HUB' if base==NAVER_HUB else 'NAVER OpenAPI'
                    all_rows.append(x)
        except Exception as e:
            failures.append(f'{term}: {type(e).__name__} ({str(e)[:85]})')
    return all_rows,{'status':('ok' if not failures else 'partial' if calls else 'error'),
        'detail':f'{mode} · {calls}/{len(SEARCH_TERMS)}개 검색어 성공'+('; 오류: '+'; '.join(failures[:2]) if failures else ''),'count':len(all_rows)}


def collect_section():
    # Naver exposes no section-restricted News Search API. HTML access is
    # intentionally opt-in, requires admin review of robots/ToS; labels only
    # articles directly found on the 101/310 section page.
    if os.environ.get('NAVER_SECTION_FETCH') != '1':
        return [],{'status':'not_enabled','detail':'101/310 직접 수집은 별도 이용조건 검토 후 NAVER_SECTION_FETCH=1로 활성화 (기본은 원문 링크)','count':0}
    try:
        from bs4 import BeautifulSoup
        doc=BeautifulSoup(retrieve(NAVER_SECTION,headers={'Accept-Language':'ko-KR,ko;q=0.9'}),'html.parser')
        nodes=doc.select('.sa_list .sa_item, .section_latest_article .sa_item') or doc.select('.sa_item')
        seen={}
        for n in nodes:
            a=n.select_one('a.sa_text_title, .sa_text_title a')
            if not a:continue
            href=urljoin(NAVER_SECTION,a.get('href',''))
            source_el=n.select_one('.sa_text_press')
            press=source_el.get_text(' ',strip=True) if source_el else '네이버 유통'
            x=row(a.get_text(' ',strip=True),href,press,category='유통',section='101/310')
            if x:seen[href]=x
        if not seen:raise ValueError('기사 영역을 찾지 못함 / 문서 구조 변경 가능')
        return list(seen.values()),{'status':'ok','detail':'101/310 공개 섹션 HTML 직접 확인 · 정확한 발행 시각은 미확인','count':len(seen)}
    except Exception as e:
        return [],{'status':'error','detail':f'{type(e).__name__}: {str(e)[:100]}','count':0}


def parse_xml_items(payload):
    root=ET.fromstring(payload)
    rc=root.findtext('.//resultCode')
    if rc is not None and rc not in ('00','000'):
        raise ValueError('API resultCode '+str(rc)+': '+str(root.findtext('.//resultMsg') or ''))
    return [{c.tag.rsplit('}',1)[-1]:(c.text or '').strip() for c in it} for it in root.findall('.//item')]


def parse_number(x):
    s=str(x or '').replace(',','').strip()
    if not re.fullmatch(r'-?\d+(?:\.\d+)?',s):return None
    return float(s)


def number_str(x):
    if x is None:return ''
    return f'{x:,.0f}' if x.is_integer() else f'{x:,.2f}'


def collect_customs():
    token=os.environ.get('DATA_GO_KR_SERVICE_KEY','').strip()
    if not token:return [],{'status':'needs_key','detail':'공공데이터포털 관세청 품목별 수출입실적 API 서비스키 미설정','count':0}
    target=month_before(NOW().astimezone(KST))
    prev=f'{int(target[:4])-1}{target[4:]}'
    results=[]; successes=0; errors=[]
    for hs,name in HS_WATCH:
        parsed={}
        for period in (target,prev):
            try:
                params={'serviceKey':token,'strtYymm':period,'endYymm':period,'hsSgn':hs}
                xml=retrieve(CUSTOMS_API+'?'+urlencode(params))
                rows=parse_xml_items(xml)
                # A returned subtotal and individual variants must not be summed.
                # Accept only exact HS heading, reported month, numeric export sum.
                match=[]
                for r in rows:
                    hs_returned=r.get('hsCd') or r.get('hsCode') or ''
                    month_returned=re.sub(r'\D','',r.get('year') or '')[:6]
                    if hs_returned!=hs or month_returned!=period:continue
                    n=parse_number(r.get('expDlr'))
                    if n is not None:match.append(n)
                if len(match)==1:
                    parsed[period]=match[0]
                    successes+=1
                elif len(match)>1:
                    errors.append(f'HS {hs} {period}: 중복 행 확인 필요')
            except Exception as e:errors.append(f'HS {hs} {period}: {type(e).__name__} {str(e)[:85]}')
        if target in parsed:
            current=parsed[target]; old=parsed.get(prev)
            rate=round((current-old)/old*100,1) if old is not None and old!=0 else None
            results.append({'id':f'customs-{hs}-{target}','label':name,'provider':'관세청','category':'무역통계',
                 'period':f'{target[:4]}-{target[4:]}','value':number_str(current),'raw_value':current,
                 'unit':'미국 달러(수출 FOB)','change':(f'{rate:+.1f}%' if rate is not None else ''),
                 'comparison_period':f'{prev[:4]}-{prev[4:]}' if old is not None else '',
                 'method':'관세청 품목별 수출입실적 GW · HS 코드 정확히 일치하는 월간 수출금액만 채택',
                 'reference_url':CUSTOMS_REFERENCE,'api_url':'', 'provisional':'공표 후 정정 반영 가능',
                 'asof':NOW().isoformat()})
    return results,{'status':'ok' if results and not errors else 'partial' if results else 'error',
                    'detail':f'기준월 {target} · HS {len(HS_WATCH)}개 · 월별 확인 {successes}건'+('; 점검: '+'; '.join(errors[:2]) if errors else ''),
                    'count':len(results)}


def collect_kamis():
    key=os.environ.get('KAMIS_CERT_KEY','').strip(); uid=os.environ.get('KAMIS_CERT_ID','').strip()
    if not key or not uid:
        return [],{'status':'needs_key','detail':'KAMIS 인증키/인증 ID 미설정','count':0}
    out=[]; errors=[]; calls=0
    # Category 200 vegetables, category 600 seafood, both retail/wholesale.
    for cat in ('200','600'):
        for cls in ('01','02'):
            try:
                qs=urlencode({'action':'dailyPriceByCategoryList','p_product_cls_code':cls,
                    'p_country_code':'1101','p_item_category_code':cat,'p_convert_kg_yn':'N',
                    'p_cert_key':key,'p_cert_id':uid,'p_returntype':'xml'})
                rows=parse_xml_items(retrieve(KAMIS_API+'?'+qs))
                calls+=1
                for r in rows:
                    item=(r.get('item_name') or '').strip()
                    if item not in FOCUS_KAMIS:continue
                    now=parse_number(r.get('dpr1'))
                    if now is None:continue
                    yoy=parse_number(r.get('dpr6')); avg=parse_number(r.get('dpr7'))
                    change=round((now-yoy)/yoy*100,1) if yoy is not None and yoy else None
                    trend=round((now-avg)/avg*100,1) if avg is not None and avg else None
                    name=f'{item} ({r.get("kind_name") or "품종 미상"} · {r.get("rank") or "등급 미상"} · {"소매" if cls=="01" else "도매"})'
                    out.append({'id':'kamis-'+cls+'-'+(r.get('itemcode') or item)+'-'+(r.get('kindcode') or 'unknown')+'-'+(r.get('rank') or 'unk'),
                        'label':name,'provider':'aT KAMIS','category':'가격동향','period':r.get('day1',''),
                        'value':number_str(now),'raw_value':now,'unit':f'원/{r.get("unit") or "조사 단위 미상"}',
                        'change':f'{change:+.1f}%' if change is not None else '',
                        'comparison_period':r.get('day6','') if yoy is not None else '',
                        'normal_year_change':f'{trend:+.1f}%' if trend is not None else '',
                        'method':f'KAMIS 서울 지역 · {"소매" if cls=="01" else "도매"} · {r.get("kind_name") or "품종 미상"} · {r.get("rank") or "등급 미상"}; 동일 행의 1년전 가격과 비교',
                        'reference_url':KAMIS_REFERENCE,'api_url':'','provisional':'조사 가격·단위/품질 확인 필요','asof':NOW().isoformat()})
            except Exception as e:errors.append(f'{cat}/{cls}: {type(e).__name__} {str(e)[:80]}')
    return out,{'status':'ok' if out and not errors else 'partial' if out else 'error',
                'detail':f'서울 당근·토마토·김 가격 · {calls}/4 부류별 조회 성공'+('; 점검: '+'; '.join(errors[:2]) if errors else ''), 'count':len(out)}


def merge_news(new, old, now=None):
    now=now or NOW(); cutoff=now-dt.timedelta(days=4)
    dedup={}
    for x in new+old:
        if not isinstance(x,dict) or not x.get('title') or not valid_http_url(x.get('url')):continue
        stamp=x.get('published_at')
        if not stamp:continue   # no clock => never claim recent/new
        try:
            when=dt.datetime.fromisoformat(stamp.replace('Z','+00:00'))
            if when.tzinfo is None or when<cutoff or when>now+dt.timedelta(minutes=5):continue
        except Exception:continue
        key=x['url']
        if key in dedup:
            cur=dedup[key]
            cur['matched_keywords']=sorted(set(cur.get('matched_keywords',[])+x.get('matched_keywords',[])))
            if x.get('section')=='101/310':cur['section']='101/310'
        else:dedup[key]=dict(x)
    return sorted(dedup.values(),key=lambda x:x.get('published_at',''),reverse=True)[:500]


def morning_candidates(items, now=None):
    now=(now or NOW()).astimezone(KST)
    end=dt.datetime.combine(now.date(),dt.time(7,55,0),tzinfo=KST).astimezone(UTC)
    start=(end-dt.timedelta(hours=13,minutes=55))  # previous day at 18:00 KST
    news=[x for x in items if x.get('published_at') and start<=dt.datetime.fromisoformat(x['published_at'])<=end]
    ranked=sorted(news,key=lambda x:(x['importance']=='주요',x['is_exclusive'],x['published_at']),reverse=True)
    return {'window_start':start.isoformat(),'window_end':end.isoformat(),
            'headline_based_only':True,'no_reporter_verification':True,
            'items':ranked[:14]}


def run(output):
    old=[]
    if output.exists():
        try:old=json.loads(output.read_text('utf-8')).get('items',[])
        except Exception:pass
    # A backend without keys is not connected. Explicit per-provider statuses.
    api,api_status=collect_naver_api()
    sect,sect_status=collect_section()
    customs,customs_status=collect_customs()
    kamis,kamis_status=collect_kamis()
    items=merge_news(api+sect,old)
    snapshot={
        'generated_at':NOW().isoformat(),
        'site':'한국경제신문 유통산업부 공개 뉴스·통계 (베타)',
        'source_notes':[
         '네이버 검색 API 결과는 검색어 기반이며 네이버 경제/유통 101/310 섹션에 포함된다는 뜻이 아닙니다.',
         'published_at=네이버에 제공된 시각(원본 발행/최초 보도와 다를 수 있음).',
         '단독 표기는 제목 표시일 뿐 최초 단독 여부를 검증한 것이 아닙니다.',
         '공개 기사 메타데이터만 저장. 개인 연락처·미공개 보도계획·엠바고 정보 포함 금지.',
         '통계는 원자료 월/시점·단위·품목코드를 확인한 결과만 표시. 비공개 인증키 출력하지 않음.'
        ],
        'source_status':{'naver_search':api_status,'naver_section':sect_status,
                         'customs':customs_status,'kamis':kamis_status},
        'items':items,'statistics':customs+kamis,
        'morning':morning_candidates(items),
    }
    output.parent.mkdir(parents=True,exist_ok=True)
    temp=output.with_suffix('.tmp')
    temp.write_text(json.dumps(snapshot,ensure_ascii=False,indent=2),encoding='utf-8')
    temp.replace(output)
    print('saved',str(output),'news:',len(items),'stats:',len(snapshot['statistics']))
    for name,status in snapshot['source_status'].items():print(name,status['status'],status['detail'][:140],file=sys.stderr)
    return snapshot


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--output',default='public_feed.json')
    a=p.parse_args()
    run(Path(a.output))

if __name__=='__main__':main()
