import unittest
import datetime as dt
import json
import os
from unittest.mock import patch
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import collector as c

CUSTOMS_XML='<response><header><resultCode>00</resultCode></header><body><items><item><year>{year}</year><hsCd>3304</hsCd><expDlr>{value}</expDlr><impDlr>10</impDlr></item></items></body></response>'
KAMIS_XML='''<response><data><item><item_name>당근</item_name><itemcode>232</itemcode><kind_name>무세척</kind_name><kindcode>00</kindcode><rank>상품</rank><unit>1kg</unit><day1>2026-12-24</day1><dpr1>4,500</dpr1><day6>2025-12-24</day6><dpr6>3,000</dpr6><day7>평년</day7><dpr7>3,200</dpr7></item></data></response>'''
class Tests(unittest.TestCase):
    def test_naver_hub_config_and_public_metadata(self):
        sample={'items':[{'title':'<b>[단독]</b> 유통 규제 확대','link':'https://news.naver.com/a/1',
          'originallink':'https://example.com/a','pubDate':'Fri, 25 Dec 2026 07:30:00 +0900','description':'가격 <b>조사</b>'}]}
        requested=[]
        def fake(url,headers=None,timeout=17):
            requested.append((url,headers));return json.dumps(sample)
        with patch.dict(os.environ,{'NAVER_HUB_CLIENT_ID':'my-id','NAVER_HUB_CLIENT_SECRET':'my-secret'}),patch.object(c,'retrieve',side_effect=fake):
            items,status=c.collect_naver_api()
        self.assertEqual(status['status'],'ok')
        self.assertTrue(items[0]['is_exclusive'])
        self.assertEqual(items[0]['summary'],'가격 조사')
        self.assertEqual(items[0]['timestamp_basis'],'네이버에 제공된 시각')
        self.assertIn('naverapihub.apigw.ntruss.com',requested[0][0])
        self.assertEqual(requested[0][1]['X-NCP-APIGW-API-KEY-ID'],'my-id')

    def test_customs_yoy_only_with_exact_period(self):
        def fake(url,headers=None,timeout=17):
            code=url.split('hsSgn=')[-1]
            period=url.split('strtYymm=')[-1].split('&')[0]
            if code!='3304':return '<response><header><resultCode>00</resultCode></header><body><items></items></body></response>'
            return CUSTOMS_XML.format(year=f'{period[:4]}.{period[4:]}',value='10000' if period=='202611' else '8000')
        with patch.dict(os.environ,{'DATA_GO_KR_SERVICE_KEY':'notsecret'}),patch.object(c,'retrieve',side_effect=fake),patch.object(c,'NOW',return_value=dt.datetime(2026,12,25,tzinfo=c.UTC)):
            rows,st=c.collect_customs()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['change'],'+25.0%')
        self.assertEqual(rows[0]['period'],'2026-11')

    def test_kamis_comparable_row(self):
        with patch.dict(os.environ,{'KAMIS_CERT_KEY':'key','KAMIS_CERT_ID':'id'}),patch.object(c,'retrieve',return_value=KAMIS_XML):
            rows,st=c.collect_kamis()
        self.assertGreaterEqual(len(rows),1)
        self.assertEqual(rows[0]['change'],'+50.0%')
        self.assertEqual(rows[0]['normal_year_change'],'+40.6%')
        self.assertEqual(rows[0]['unit'],'원/1kg')

    def test_morning_window_not_rolling(self):
        mk=lambda local,url:c.row('식품 가격 '+url, 'https://example.com/'+url,'example',when=local.astimezone(c.UTC).isoformat())
        d=lambda day,hour,minute:dt.datetime.fromisoformat(f'{day}T{hour:02d}:{minute:02d}:00+09:00')
        rows=[mk(d('2026-12-24',17,59),'tooearly'),mk(d('2026-12-24',18,1),'yes1'),mk(d('2026-12-25',7,55),'yes2'),mk(d('2026-12-25',7,56),'toolate')]
        brief=c.morning_candidates(rows, now=d('2026-12-25',15,0))
        self.assertEqual(len(brief['items']),2)

    def test_merge_drops_untimed_and_expired(self):
        n=dt.datetime(2026,12,25,9,tzinfo=c.UTC)
        x=c.row('무시각','https://x.com/no','x')
        y=c.row('최근','https://x.com/new','x',when=(n-dt.timedelta(hours=1)).isoformat())
        z=c.row('오래됨','https://x.com/old','x',when=(n-dt.timedelta(days=20)).isoformat())
        self.assertEqual(len(c.merge_news([x,y,z],[],n)),1)
if __name__=='__main__':unittest.main()
