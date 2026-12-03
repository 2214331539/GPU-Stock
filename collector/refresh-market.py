"""Optional minute-based refresh runner; all provider credentials stay on Vercel."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import threading
import time
import requests

ENDPOINT='https://gpu-stock-ten.vercel.app/api/stock'
PROVIDERS=['gongji','scnet','siliconflow','autodl','gpufree','featurize','matpool']


def refresh(provider):
    try:
        response=requests.get(ENDPOINT,params={'provider':provider},timeout=(8,50))
        response.raise_for_status()
        data=response.json()
        source=next(p for p in data['providers'] if p['id']==provider)
        fresh=None
        if source.get('inventory_checked_at'):
            now=parsedate_to_datetime(response.headers['Date']).timestamp()+float(response.headers.get('Age',0))
            checked=datetime.fromisoformat(source['inventory_checked_at']).timestamp()
            fresh=-30 <= now-checked <= data.get('fresh_for_seconds',180) and bool(source.get('ok')) and source.get('inventory_ok') is not False
        return dict(provider=provider,ok=bool(source.get('ok')) and source.get('inventory_ok') is not False,
                    mode=source.get('inventory_mode'),inventory_fresh=fresh,checked_at=source.get('inventory_checked_at'))
    except Exception as error:
        return dict(provider=provider,ok=False,error_type=type(error).__name__)


def main():
    parser=argparse.ArgumentParser(description='每分钟更新看板服务端快照；不读取浏览器登录态。')
    parser.add_argument('--interval',type=int,default=60,help='更新周期，最小 60 秒')
    parser.add_argument('--once',action='store_true',help='只执行一轮并退出')
    args=parser.parse_args()
    if args.interval<60:parser.error('更新周期不能小于 60 秒')
    stop=threading.Event()
    try:
        with ThreadPoolExecutor(max_workers=len(PROVIDERS)) as pool:
            while not stop.is_set():
                started=time.monotonic()
                for future in as_completed([pool.submit(refresh,p) for p in PROVIDERS]):
                    print(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(timespec='seconds'),**future.result()),ensure_ascii=False),flush=True)
                if args.once:break
                stop.wait(max(0,args.interval-(time.monotonic()-started)))
    except KeyboardInterrupt:
        stop.set()


if __name__=='__main__':main()
