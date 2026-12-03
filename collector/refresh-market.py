"""Optional minute-based refresh runner; all provider credentials stay on Vercel."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import logging
from logging.handlers import TimedRotatingFileHandler
import os
from pathlib import Path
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


def watch_provider(provider, interval, stop, record):
    while not stop.is_set():
        started=time.monotonic()
        record(refresh(provider))
        stop.wait(max(0,interval-(time.monotonic()-started)))


def main():
    parser=argparse.ArgumentParser(description='每分钟更新看板服务端快照；不读取浏览器登录态。')
    parser.add_argument('--interval',type=int,default=60,help='更新周期，最小 60 秒')
    parser.add_argument('--once',action='store_true',help='只执行一轮并退出')
    parser.add_argument('--log-file',type=Path,help='写入按天轮换的运行日志')
    parser.add_argument('--state-file',type=Path,help='写入运行状态，且防止重复启动')
    args=parser.parse_args()
    if args.interval<60:parser.error('更新周期不能小于 60 秒')
    logger=logging.getLogger('gpu-stock-refresh');logger.setLevel(logging.INFO)
    if args.log_file:
        args.log_file.parent.mkdir(parents=True,exist_ok=True)
        handler=TimedRotatingFileHandler(args.log_file,when='midnight',backupCount=7,encoding='utf-8')
    else:
        handler=logging.StreamHandler()
    logger.addHandler(handler)
    lock=None
    if args.state_file:
        args.state_file.parent.mkdir(parents=True,exist_ok=True)
        lock=args.state_file.with_suffix('.lock').open('a+b')
        if lock.tell()==0:lock.write(b'0');lock.flush()
        lock.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            logger.info('{"event":"already_running"}');lock.close();return
    state={'pid':os.getpid(),'started_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),'interval':args.interval,'cycles':0,'providers':{}}
    def persist():
        if args.state_file:
            temporary=args.state_file.with_suffix('.tmp')
            temporary.write_text(json.dumps(state,ensure_ascii=False),encoding='utf-8')
            temporary.replace(args.state_file)
    persist()
    stop=threading.Event()
    state_lock=threading.Lock()
    def record(result):
        result=dict(at=datetime.now(timezone.utc).isoformat(timespec='seconds'),**result)
        logger.info(json.dumps(result,ensure_ascii=False))
        with state_lock:
            result['checks']=state['providers'].get(result['provider'],{}).get('checks',0)+1
            state['providers'][result['provider']]=result
            state['last_activity_at']=result['at']
            state['cycles']=min((row['checks'] for row in state['providers'].values()),default=0) if len(state['providers'])==len(PROVIDERS) else 0
            persist()
    try:
        with ThreadPoolExecutor(max_workers=len(PROVIDERS)) as pool:
            try:
                if args.once:
                    for future in as_completed([pool.submit(refresh,p) for p in PROVIDERS]):record(future.result())
                else:
                    for future in as_completed([pool.submit(watch_provider,p,args.interval,stop,record) for p in PROVIDERS]):future.result()
            except KeyboardInterrupt:
                stop.set()
            finally:
                stop.set()
    finally:
        if lock:lock.close()


if __name__=='__main__':main()
