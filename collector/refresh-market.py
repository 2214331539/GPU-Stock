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
import subprocess
import sys
import threading
import time
import requests

ENDPOINT='https://gpu-stock-ten.vercel.app/api/stock'
PROVIDERS=['gongji','scnet','siliconflow','autodl','gpufree','featurize','matpool']


def query_provider(provider):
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


def refresh(provider):
    # DNS/proxy handshakes can outlive requests' socket timeout. Isolate each
    # request so one stalled connection cannot stop minute-based updates.
    executable=Path(sys.executable)
    if executable.name.lower()=='pythonw.exe':executable=executable.with_name('python.exe')
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    child=subprocess.Popen([str(executable),'-X','utf8',str(Path(__file__).resolve()),'--provider',provider],
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',creationflags=flags)
    try:
        output,_=child.communicate(timeout=55)
        if child.returncode:raise ValueError('worker exited')
        return json.loads(output)
    except subprocess.TimeoutExpired:
        if os.name=='nt':
            # Only this runner's child and its venv-launcher descendants.
            subprocess.run(['taskkill','/PID',str(child.pid),'/T','/F'],capture_output=True,creationflags=flags,timeout=5)
        else:child.kill()
        child.communicate(timeout=5)
        return dict(provider=provider,ok=False,error_type='RequestTimeout')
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
    parser.add_argument('--provider',choices=PROVIDERS,help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.provider:
        print(json.dumps(query_provider(args.provider),ensure_ascii=False),flush=True);return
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
            try:persist()
            except OSError as error:logger.warning(json.dumps({'event':'status_write_failed','error_type':type(error).__name__}))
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
