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
GOOGLE_NEWS_RSS = 'https://news.google.com/rss/search'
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
  '삼양식품 해외 공장', 'CJ 비비고 해외 매출', '농심 미국 시장',
  '오리온 베트남 러시아', '올리브영 미국 진출', '무신사 해외 매장',
  '글로벌 유통 한국 진출', '외국 브랜드 한국 진출', '미국 소매판매 식품 유통',
]
# HS headings, not all product variants. Link and HS hierarchy should be checked
# before a newsroom attributes a category's total to an industry.
HS_WATCH = [
  ('3304','화장품·메이크업 등 (HS 3304)'),
  ('1905','베이커리·과자류 등 (HS 1905)'),
  ('0901','커피 (HS 0901)'),
]
FOCUS_KAMIS = ('당근','토마토','김')
# Cross-border coverage uses public Google News RSS search results (separate from Naver API).
# Entries are pointers to publisher articles; no content bodies are stored.
# Global searches use bilingual focus queries; all are subject to source/usage changes.
GLOBAL_RSS_QUERIES = [
 ('우리기업_해외','"CJ CheilJedang" OR "bibigo" OR "Samyang Foods" OR "Buldak" expansion when:3d','en-US','US','US:en'),
 ('우리기업_해외','"Nongshim" OR "Orion" OR "Lotte Wellfood" overseas sales when:3d','en-US','US','US:en'),
 ('우리기업_해외','"Olive Young" OR "Musinsa" OR "Amorepacific" overseas stores when:3d','en-US','US','US:en'),
 ('우리기업_해외','"Coupang" Taiwan OR "CJ" food overseas factory when:3d','en-US','US','US:en'),
 ('우리기업_해외','삼양식품 OR 농심 OR 오리온 해외 매출 수출 공장 when:3d','ko','KR','KR:ko'),
 ('우리기업_해외','올리브영 OR 무신사 OR 에이피알 해외 진출 현지 when:3d','ko','KR','KR:ko'),
 ('해외기업_한국','"Costco Korea" OR "IKEA Korea" OR "Chipotle Korea" expansion when:3d','en-US','US','US:en'),
 ('해외기업_한국','"Amazon Korea" OR "Temu Korea" OR "Shein Korea" market when:3d','en-US','US','US:en'),
 ('해외기업_한국','외국계 유통 한국 진출 출점 투자 신규매장 when:3d','ko','KR','KR:ko'),
 ('해외기업_한국','한국 진출 해외 브랜드 코스트코 치폴레 이케아 when:3d','ko','KR','KR:ko'),
 ('글로벌_유통','Walmart Target Costco grocery sales consumer retail when:3d','en-US','US','US:en'),
 ('글로벌_유통','Nestle PepsiCo Unilever McDonalds food prices strategy when:3d','en-US','US','US:en'),
 ('글로벌_유통','US retail consumer spending grocery food inflation when:3d','en-US','US','US:en'),
]
KOREA_COMPANY = re.compile(r'CJ|CheilJedang|bibigo|삼양식품|Samyang|Buldak|농심|Nongshim|오리온|Orion|롯데웰푸드|Lotte Wellfood|롯데칠성|Olive Young|올리브영|무신사|Musinsa|에이피알|APR|아모레퍼시픽|Amorepacific|Coupang|쿠팡|이마트|E-?mart|KT&G',re.I)
FOREIGN_COMPANY = re.compile(r'Costco|코스트코|IKEA|이케아|Chipotle|치폴레|Amazon|아마존|Temu|테무|Shein|쉬인|Walmart|월마트|Uniqlo|유니클로|McDonald|맥도날드|Starbucks|스타벅스|KFC|Five Guys|파이브가이즈|Aldi|알디|Sephora|세포라',re.I)
CROSS_ACTION = re.compile(r'해외|수출|현지|글로벌|진출|개점|출점|유통망|생산|공장|법인|매장|진입|투자|확장|인수|매출|수입|신규|export|overseas|global|expand|launch|factory|store|sales|enter|entry|acquisition|investment|market',re.I)
GEO_ABROAD = re.compile(r'미국|중국|베트남|일본|유럽|인도|태국|러시아|동남아|대만|중동|북미|해외|현지|USA|U\.?S\.?|Vietnam|Japan|China|Europe|Asia|Taiwan|Thailand|international|overseas',re.I)
GEO_KOREA = re.compile(r'한국|국내|서울|강남|부산|인천|Korea|Korean|Seoul|Busan',re.I)
RETAIL_ANCHOR = re.compile(r'유통|식품|외식|프랜차이즈|식료품|마트|편의점|백화점|쇼핑|패션|의류|화장품|뷰티|커피|농산물|푸드|리테일|소매|매장|점포|소비자|소비지출|식음료|가맹|배달|PB상품|케이크|젤리|과자|라면|빵|맥주|제과|생활용품|이커머스|온라인쇼핑|food|beverage|grocery|retail|consumer spending|convenience store|supermarket|restaurant|cosmetic|beauty|fashion|apparel|e-commerce|snack|noodle|marketplace',re.I)
OTHER_TOPIC = re.compile(r'게임업계|국방|정치|선거|경마|사망|살인|축구|야구|원자력|항공사|가상자산|코인|증시|주가|주식|금리|카드사|보험|예금|은행|대출|국회|공판|대통령|전투기|부동산|Bitcoin|crypto|football|basketball|video game|stock market|banking',re.I)
SOFT_PR = re.compile(r'협찬|화보|PPL|광고모델|티저|경품|이벤트|기념|할인쿠폰|신제품 출시|굿즈 증정|모델 발탁|인기 비결',re.I)


def retail_relevance_score(x):
    """Conservative newsroom triage. This is not fact verification."""
    title=clean(x.get('title',''))
    desc=clean(x.get('summary',''))
    both=title+' '+desc
    if OTHER_TOPIC.search(title) and not (RETAIL_ANCHOR.search(title) or KOREA_COMPANY.search(title) or FOREIGN_COMPANY.search(title)):
        return -50
    if not (RETAIL_ANCHOR.search(title) or KOREA_COMPANY.search(title) or FOREIGN_COMPANY.search(title)):
        return -30
    score=5
    if RETAIL_ANCHOR.search(title):score+=5
    if KOREA_COMPANY.search(title) or FOREIGN_COMPANY.search(title):score+=5
    if re.search(r'매출|수출|수입|진출|출점|철수|인수|공장|규제|가격|물가|리콜|폐점|투자|실적|증설|관세|법인|M&A|sales|retail sales|growth|expansion|tariff|investment|factory|lawsuit',title,re.I):score+=6
    if re.search(r'\d+(?:[.,]\d+)?\s*(?:%|억|조|만|달러|곳|개|배)|전년|최대|최저|record|\$\d+',title,re.I):score+=5
    if x.get('cross_border') in ('우리기업_해외','해외기업_한국'):score+=6
    if x.get('is_exclusive'):score+=2
    if SOFT_PR.search(title):score-=10
    if OTHER_TOPIC.search(title):score-=8
    return score


def cross_border_bucket(title, group):
    """Only category with title evidence; query-group alone cannot establish an event."""
    t=clean(title)
    if group=='우리기업_해외' and KOREA_COMPANY.search(t) and GEO_ABROAD.search(t) and CROSS_ACTION.search(t):return group
    if group=='해외기업_한국' and FOREIGN_COMPANY.search(t) and GEO_KOREA.search(t) and CROSS_ACTION.search(t):return group
    if group=='글로벌_유통' and (RETAIL_ANCHOR.search(t) or FOREIGN_COMPANY.search(t)) and not OTHER_TOPIC.search(t):return group
    return ''


def collect_global_rss():
    results=[]; errors=[]; ok=0
    for group,q,hl,gl,ceid in GLOBAL_RSS_QUERIES:
        url=GOOGLE_NEWS_RSS+'?'+urlencode({'q':q,'hl':hl,'gl':gl,'ceid':ceid})
        try:
            payload=retrieve(url,headers={'User-Agent':'Mozilla/5.0 (compatible; retail-desk-public-monitor/1.0)'})
            root=ET.fromstring(payload)
            if root.find('./channel') is None:raise ValueError('RSS channel missing')
            ok+=1
            for node in root.findall('./channel/item')[:30]:
                source=node.find('source')
                press=clean(source.text) if source is not None else 'Google 뉴스 제공 언론사 미상'
                title=clean(node.findtext('title') or '')
                # Google RSS sometimes appends the publication name to the headline.
                if press and title.endswith(' - '+press):title=title[:-(len(press)+3)].strip()
                when=rfc_to_iso(node.findtext('pubDate') or '')
                link=(node.findtext('link') or '').strip()
                x=row(title,link,press,when=when,category='글로벌 공개 RSS',summary='',matched_keywords=[q[:70]])
                if not x:continue
                x['timestamp_basis']='Google 뉴스 RSS 제공 시각(언론사 최초 보도시각 미검증)'
                x['aggregator']='Google 뉴스 RSS'
                x['cross_border']=cross_border_bucket(title,group)
                # Category requires headline evidence. Otherwise ignore weak keyword hits.
                if not x['cross_border']:continue
                if retail_relevance_score(x)<8:continue
                results.append(x)
        except Exception as e:
            errors.append(f'{group}: {type(e).__name__} ({str(e)[:90]})')
    stat='ok' if ok==len(GLOBAL_RSS_QUERIES) else 'partial' if ok else 'error'
    return results,{'status':stat,'detail':f'Google 뉴스 공개 검색 RSS · {ok}/{len(GLOBAL_RSS_QUERIES)} 검색 성공'+(f' · 오류 {errors[0]}' if errors else '')+' · 기사 원문 확인 필요','count':len(results)}


def global_candidates(items, now=None):
    now=now or NOW()
    recent=[]
    for x in items:
        if x.get('cross_border') not in ('우리기업_해외','해외기업_한국','글로벌_유통'):continue
        try: published=dt.datetime.fromisoformat(x['published_at'].replace('Z','+00:00'))
        except Exception:continue
        if published.tzinfo is None or not (now-dt.timedelta(days=3)<=published<=now+dt.timedelta(minutes=5)):continue
        score=retail_relevance_score(x)
        if score<10:continue
        recent.append((score,x))
    recent.sort(key=lambda t:(t[0],t[1].get('published_at','')),reverse=True)
    # Spread across categories for balanced briefing, avoid syndicated duplicates.
    selected=[]; seen=set()
    for group in ('우리기업_해외','해외기업_한국','글로벌_유통'):
        limit=5 if group!='글로벌_유통' else 4
        for score,x in (v for v in recent if v[1]['cross_border']==group):
            if len([z for z in selected if z['cross_border']==group])>=limit:break
            norm=re.sub(r'[^a-z0-9가-힣]','',x['title'].casefold())[:42]
            if norm in seen:continue
            seen.add(norm)
            x=dict(x);x['relevance_score']=score
            selected.append(x)
    return selected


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
                    group=('우리기업_해외' if term in ('삼양식품 해외 공장','CJ 비비고 해외 매출','농심 미국 시장','오리온 베트남 러시아','올리브영 미국 진출','무신사 해외 매장') else '해외기업_한국' if term in ('글로벌 유통 한국 진출','외국 브랜드 한국 진출') else '글로벌_유통' if term=='미국 소매판매 식품 유통' else '')
                    x['cross_border']=cross_border_bucket(x['title'],group) if group else ''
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
            if not cur.get('cross_border') and x.get('cross_border'):cur['cross_border']=x['cross_border']
            if not cur.get('aggregator') and x.get('aggregator'):cur['aggregator']=x['aggregator']
        else:dedup[key]=dict(x)
    return sorted(dedup.values(),key=lambda x:x.get('published_at',''),reverse=True)[:500]


def morning_candidates(items, now=None):
    now=(now or NOW()).astimezone(KST)
    end=dt.datetime.combine(now.date(),dt.time(7,55,0),tzinfo=KST).astimezone(UTC)
    start=(end-dt.timedelta(hours=13,minutes=55))  # previous day at 18:00 KST
    news=[x for x in items if x.get('published_at') and start<=dt.datetime.fromisoformat(x['published_at'])<=end]
    ranked=sorted((x for x in news if retail_relevance_score(x)>=10), key=lambda x:(retail_relevance_score(x),x['published_at']),reverse=True)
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
    global_rows,global_status=collect_global_rss()
    sect,sect_status=collect_section()
    customs,customs_status=collect_customs()
    kamis,kamis_status=collect_kamis()
    items=merge_news(api+sect+global_rows,old)
    global_watch=global_candidates(items)
    snapshot={
        'generated_at':NOW().isoformat(),
        'site':'한국경제신문 유통산업부 공개 뉴스·통계 (베타)',
        'source_notes':[
         '네이버 검색 API 결과는 검색어 기반이며 네이버 경제/유통 101/310 섹션에 포함된다는 뜻이 아닙니다.',
         '해외 뉴스는 Google 뉴스 공개 RSS 기사 제목·매체·링크 기반이며 원문·발행시각·실제 계약/진출 여부는 별도 확인해야 합니다.',
         'published_at=네이버에 제공된 시각(원본 발행/최초 보도와 다를 수 있음).',
         '단독 표기는 제목 표시일 뿐 최초 단독 여부를 검증한 것이 아닙니다.',
         '공개 기사 메타데이터만 저장. 개인 연락처·미공개 보도계획·엠바고 정보 포함 금지.',
         '통계는 원자료 월/시점·단위·품목코드를 확인한 결과만 표시. 비공개 인증키 출력하지 않음.'
        ],
        'source_status':{'naver_search':api_status,'naver_section':sect_status, 'global_rss':global_status,
                         'customs':customs_status,'kamis':kamis_status},
        'items':items,'global_watch':global_watch,'statistics':customs+kamis,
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
