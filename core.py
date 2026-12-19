import ipaddress as ip
import json, os, re, socket, time
from pathlib import Path
import paramiko, win32crypt

HOME=Path(os.environ["LOCALAPPDATA"])/"SmartGateway"
PROFILE=HOME/"connection.bin"
SERVICES={
    "Telegram":"telegram.org t.me telegram.me telegra.ph telegram-cdn.org telesco.pe",
    "YouTube":"youtube.com youtube-nocookie.com youtu.be googlevideo.com ytimg.com youtubei.googleapis.com youtube.googleapis.com yt3.ggpht.com yt3.googleusercontent.com",
    "TikTok":"tiktok.com tiktokv.com tiktokcdn.com tiktokcdn-us.com tiktokcdn-eu.com tiktokstatic.com tiktokv.us musical.ly byteoversea.com ibytedtos.com tik-tokapi.com"
}
BLOCKS="91.108.56.0/22 91.108.4.0/22 91.108.8.0/22 91.108.16.0/22 91.108.12.0/22 149.154.160.0/20 91.105.192.0/23 91.108.20.0/22 185.76.151.0/24".split()
TABLE='sgPhone'
def is_legacy(tag):
    return bool(re.fullmatch('sg-[a-z0-9-]+-v1',tag))
PREFIX='SmartGW2-'
M='/ip firewall mangle'
F='/ip firewall filter'
A='/ip firewall address-list'
D='/ip dns static'
H='/ip dhcp-server lease'
def store(p):
    HOME.mkdir(exist_ok=True,parents=True)
    t=PROFILE.with_suffix('.tmp')
    t.write_bytes(win32crypt.CryptProtectData(json.dumps(p).encode(),'Smart Gateway',None,None,None,1))
    t.replace(PROFILE)

def load():
    if PROFILE.exists():
        return json.loads(win32crypt.CryptUnprotectData(PROFILE.read_bytes(),None,None,None,1)[1])
    return {}

def check(ok,msg):
    if not ok: raise ValueError(msg)

def address(a):
    x=ip.IPv4Address(a)
    check(x.is_private and not (x.is_loopback or x.is_link_local or x.is_reserved or x.is_unspecified),'Нужен локальный IPv4')
    return str(x)

def mac(m):
    check(re.fullmatch('(?:[0-9A-F]{2}:){5}[0-9A-F]{2}',m),'Неверный MAC')
    return m

class Link:
    def __init__(self,p,trust=None):
        self.host=address(p['host'])
        self.sock=socket.create_connection((self.host,int(p['port'])),5)
        self.pc=address(self.sock.getsockname()[0])
        self.t=paramiko.Transport(self.sock)
        try:
            self.t.start_client(timeout=6)
            pin=self.t.get_remote_server_key().fingerprint
            if pin!=p.get('pin'):
                check(trust and trust(pin),'Ключ SSH не подтверждён')
            self.t.auth_timeout=7
            self.t.auth_password(p['user'],p['password'],fallback=False)
            p['pin']=pin
        except BaseException:
            self.close()
            raise
    def close(self):
        self.t.close()
        self.sock.close()
    def __call__(self,cmd):
        with self.t.open_session(timeout=5) as ch:
            ch.set_combine_stderr(True)
            ch.settimeout(8)
            ch.exec_command(cmd)
            buf=ch.makefile('rb').read(131072)
            check(len(buf)<131072,'Слишком большой ответ RouterOS')
            s=buf.decode('utf8','replace').replace('\r','').strip()
            if re.search('(?im)^(failure:|syntax error|bad command|expected |not enough permissions|no such item|invalid value|input does not|ambiguous|error|action failed|value of|cannot )',s):
                raise ValueError(s[:125])
            return s

def rows(c,menu,where,fields):
    vals='."|".'.join('['+menu+' get $i '+k+']' for k in fields.split())
    s=c(':foreach i in=['+menu+' find where '+where+'] do={:put ('+vals+')}')
    return [line.split('|',len(fields.split())-1) for line in s.splitlines() if line.count('|')>=len(fields.split())-1]

def devices(c):
    out={}
    for a,m,h in rows(c,H,'status=bound','address mac-address host-name'):
        if a==c.pc:continue
        try: out[mac(m)]=(address(a),re.sub(r'[\x00-\x1f|]','',h)[:32] or 'Без имени')
        except ValueError:pass
    return out

def rules(c):
    return rows(c,M,'new-routing-mark=sgPhone','comment bytes src-address src-mac-address disabled')

def read(c):
    rr=rules(c)
    managed=[r for r in rr if r[0] in [PREFIX+k for k in SERVICES]]
    legacy=[r for r in rr if is_legacy(r[0])]
    items=managed or legacy
    if not items:return dict(mode='new',active=False,total=0,services=[],mac='',ip='')
    _,_,a,m,_=items[0]
    a=address(a.split('/')[0])
    services=[r[0][len(PREFIX):] for r in managed if r[4]=='false'] if managed else (list(SERVICES) if legacy[0][4]=='false' else [])
    online=c(A+' print count-only where list=sgOnline and address='+a)!='0'
    return dict(mode='v2' if managed else 'v1',mac=mac(m),ip=a,services=services,active=bool(online and services),total=sum(int(r[1]) for r in items))

def run(c,cmd):
    result=c(cmd)
    check(not result,'RouterOS: '+result[:120])

def validate(c,selected):
    a=address(selected[0]); m=mac(selected[1])
    check(c(H+' print count-only where address='+a+' and mac-address='+m+' and status=bound')=='1','Аренда неактивна')
    check(devices(c).get(m,('',))[0]==a and a not in (c.pc,c.host),'Аренда изменилась. Выберите устройство заново.')
    return a,m

def owner(value):
    for k,domains in SERVICES.items():
        if any(value==d or value.endswith('.'+d) for d in domains.split()):return k
    if value in BLOCKS:return 'Telegram'
    raise ValueError('Неизвестный адрес старой конфигурации')

def plan(c,selected,enabled):
    a,m=validate(c,selected)
    check(set(enabled)<=set(SERVICES),'Неверный список сервисов')
    rr=rules(c)
    old=next((r for r in rr if is_legacy(r[0])),None)
    current=[r for r in rr if r[0].startswith(PREFIX)]
    check(sum(1 for r in rr if is_legacy(r[0]))<=1,'Несколько старых правил')
    if old:
        check(rows(c,M,'comment='+old[0],'src-address-list dst-address-list')==[['sgOnline','sgTargets']],'Неизвестный формат старого правила')
    check(not current or sorted(r[0] for r in current)==sorted(PREFIX+k for k in SERVICES),'Неполный набор правил. Проверьте конфигурацию.')
    check(len(rr)==len(current)+int(bool(old)),'Таблица sgPhone занята')
    links=rows(c,'/ip address','disabled=no','address interface')
    match=[(ip.ip_interface(x),i) for x,i in links if x.split('/')[0]==c.host]
    check(len(match)==1,'Проверьте адрес LAN')
    lan,iface=match[0]
    check(re.fullmatch('[a-zA-Z0-9_.-]+',iface) and ip.ip_address(a) in lan.network and ip.ip_address(c.pc) in lan.network,'ПК и устройство должны быть в одной LAN')
    check(c('/ip firewall filter print count-only where action=fasttrack-connection and disabled=no')=='0','Сначала исключите FastTrack для управляемого трафика.')
    check(c(':put [/ip dns get allow-remote-requests]')=='true','Нужен DNS MikroTik с ограничением доступа из LAN.')
    changes=[]
    def add(menu,params,tag):
        changes.append((menu+' add '+params+' comment='+tag,menu+' remove [find where comment='+tag+']'))
    def update(menu,where,new,prev):
        if new!=prev:
            q=menu+' set [find where '+where+'] '
            changes.append((q+new,q+prev))
    if old or current:
        check(c(':put [/ip route get [find routing-table=sgPhone] gateway]').split('@')[0]==c.pc,'У шлюза другой IP компьютера')
    else:
        check(c('/routing table print count-only where name=sgPhone')=='0','Таблица уже существует')
        check(c(M+' print count-only where disabled=no')=='0','Для новой установки нужны свободные правила mangle')
        check(c(A+' print count-only where list=sgOnline')=='0','Список sgOnline занят')
        add('/routing table','name=sgPhone fib',PREFIX+'table')
        add('/ip route','dst-address=0.0.0.0/0 gateway='+c.pc+'@main routing-table=sgPhone',PREFIX+'route')
    if not current:
        for service in SERVICES:
            check(c(A+' print count-only where list=sg2'+service)=='0','Список адресов уже занят')
        if old:
            for menu,key,prop,where in [(D,'name','address-list','address-list=sgTargets'),(A,'address','list','list=sgTargets and dynamic=no')]:
                entries=rows(c,menu,where,key+' comment')
                check(entries,'Отсутствуют исходные списки адресов')
                for value,tag in entries:
                    check(tag==old[0] and re.fullmatch('[a-z0-9./-]+',value),'Неизвестное правило')
                    update(menu,key+'="'+value+'" and comment='+old[0],prop+'=sg2'+owner(value),prop+'=sgTargets')
        else:
            used={r[0] for r in rows(c,D,'disabled=no','name comment')}
            for service,text in SERVICES.items():
                for domain in text.split():
                    check(domain not in used,'Занято DNS-имя '+domain)
                    add(D,'type=FWD match-subdomain=yes forward-to=8.8.8.8 address-list=sg2'+service+' name='+domain,PREFIX+'dns')
            for block in BLOCKS:add(A,'list=sg2Telegram address='+block,PREFIX+'tg')
    if old:
        # Keep the original phone's DNS access when its lease is still valid.
        for proto in ('tcp','udp'):
            tag=PREFIX+'dns-'+proto
            prior=rows(c,F,'comment='+tag,'src-address src-mac-address')
            src='src-address='+a+' src-mac-address='+m
            if prior:
                x,y=prior[0]
                update(F,'comment='+tag,src,'src-address='+address(x.split('/')[0])+' src-mac-address='+mac(y))
            elif m!=old[3]:
                add(F,'chain=input in-interface='+iface+' action=accept protocol='+proto+' dst-port=53 '+src+' place-before=0',tag)
    for service in SERVICES:
        tag=PREFIX+service
        src='src-address='+a+' src-mac-address='+m+' disabled='+('no' if service in enabled else 'yes')
        if not current:
            add(M,'chain=prerouting in-interface='+iface+' '+src+' src-address-list=sgOnline dst-address-list=sg2'+service+' dst-address=!'+str(lan.network)+' dst-address-type=unicast action=mark-routing new-routing-mark=sgPhone passthrough=no',tag)
        else:
            _,_,x,y,off=next(r for r in current if r[0]==tag)
            update(M,'comment='+tag,src,'src-address='+address(x.split('/')[0])+' src-mac-address='+mac(y)+' disabled='+('yes' if off=='true' else 'no'))
    if old and old[4]=='false':update(M,'comment='+old[0],'disabled=yes','disabled=no')
    return changes

def apply(c,selected,enabled):
    steps=plan(c,selected,enabled)
    done=[]
    try:
        for action,inverse in steps:
            run(c,action)
            done.append(inverse)
        state=read(c)
        check(state['mac']==selected[1] and set(state['services'])==set(enabled),'Проверка правил не прошла')
        return state
    except Exception as e:
        errors=0
        for inverse in dict.fromkeys(reversed(done)):
            try:run(c,inverse)
            except Exception:errors+=1
        if errors:raise RuntimeError('Откат неполный, проверьте WinBox. '+str(e)) from e
        raise

def pulse(c,state):
    """Refresh a short-lived source for the selected lease only."""
    a=address(state['ip'])
    m=mac(state['mac'])
    tag=PREFIX+'live'
    if not state['services']:return
    run(c,':if ([:len [/ip dhcp-server lease find where address='+a+' and mac-address='+m+' and status=bound]] = 1) do={ :local ids [/ip firewall address-list find where list=sgOnline and address='+a+' and comment='+tag+']; :if ([:len $ids]=0) do={ /ip firewall address-list add list=sgOnline address='+a+' timeout=25s comment='+tag+' } else={ /ip firewall address-list set $ids timeout=25s } }')

def healthy(pc):
    import ctypes, subprocess
    api=ctypes.windll.iphlpapi
    luid=ctypes.c_ulonglong()
    idx=ctypes.c_ulong()
    if api.ConvertInterfaceAliasToLuid('v2raytun',ctypes.byref(luid)) or api.ConvertInterfaceLuidToIndex(ctypes.byref(luid),ctypes.byref(idx)):return False
    for target in ['149.154.167.51','142.250.185.206']:
        best=ctypes.c_ulong()
        if api.GetBestInterface(int.from_bytes(socket.inet_aton(target),'little'),ctypes.byref(best)) or best.value!=idx.value:return False
    ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    probe="if ((Get-NetIPInterface -AddressFamily IPv4 -InterfaceIndex (Get-NetIPAddress -IPAddress '"+address(pc)+"').InterfaceIndex).Forwarding -ne 'Enabled'){exit 1}"
    if subprocess.run([str(ps),'-NoProfile','-NonInteractive','-Command',probe],capture_output=True,timeout=8,creationflags=subprocess.CREATE_NO_WINDOW).returncode:return False
    args=[str(Path(os.environ['SystemRoot'])/'System32/curl.exe'),'-q','-s','--max-time','5','-o','NUL','-w','%{http_code}','--socks5-hostname','127.0.0.1:10809','https://www.youtube.com/generate_204']
    return subprocess.run(args,capture_output=True,timeout=7,creationflags=subprocess.CREATE_NO_WINDOW).stdout==b'204'

def rate(last,now):
    if not last or now[0]<=last[0] or now[1]<last[1]:return 0
    return (now[1]-last[1])*8/(now[0]-last[0])/1000

