import tkinter as tk
from tkinter import ttk,messagebox
import queue, threading, time, sys
from collections import deque
import core as g

BG='#eff3f5'; INK='#142f37'; MUTED='#56727c'; WHITE='#ffffff'
GREEN='#007965'; DEEP='#102f37'; LIME='#7bf4bd'
def font(size,b=False):return ('Segoe UI',size,'bold' if b else 'normal')
def txt(parent,t,size=10,color=INK,b=False,bg=None,**kw):
    return tk.Label(parent,text=t,font=font(size,b),bg=bg or parent['bg'],fg=color,bd=0,**kw)
def box(parent,bg=WHITE):return tk.Frame(parent,bg=bg,bd=0)
def button(parent,t,cmd,primary=False):
    return tk.Button(parent,text=t,command=cmd,relief='flat',bd=0,padx=15,pady=8,cursor='hand2',font=font(10,True),bg=GREEN if primary else '#e4eeef',fg=WHITE if primary else INK,activebackground='#c8e9df',activeforeground=INK)
def pill(c,x,y,w,h,color):
    c.create_rectangle(x+h/2,y,x+w-h/2,y+h,width=0,fill=color)
    for dx in (x,x+w-h):c.create_oval(dx,y,dx+h,y+h,width=0,fill=color)

class App:
    def __init__(self,root):
        self.r=root
        root.title('MikroTik Smart Gateway')
        root.configure(bg=BG)
        root.geometry('884x640')
        root.minsize(830,632)
        self.q=queue.Queue();self.events=queue.Queue()
        self.c=None;self.s=None;self.names={};self.dirty=False;self.busy=False
        self.last=None;self.points=deque(maxlen=31);self.pending=False
        self.profile=g.load()
        self.epoch=0
        head=box(root,BG);head.pack(fill='x',padx=28,pady=(20,15))
        logo=tk.Canvas(head,width=44,height=44,bg=BG,highlightthickness=0);logo.pack(side='left',padx=(0,12))
        logo.create_oval(1,1,43,43,fill=GREEN,outline='')
        for y,w in [(14,21),(22,15),(30,8)]:logo.create_line(22-w/2,y,22+w/2,y,fill=WHITE,width=4,capstyle='round')
        title=box(head,BG);title.pack(side='left')
        txt(title,'Smart Gateway',17,INK,True).pack(anchor='w')
        self.subtitle=txt(title,'MikroTik   /   RouterOS',9,MUTED);self.subtitle.pack(anchor='w')
        button(head,'Подключение',self.settings).pack(side='right')
        self.badge=txt(head,'●   Подключение…',10,GREEN,True);self.badge.pack(side='right',padx=18)
        chart=box(root,DEEP);chart.pack(fill='x',padx=28)
        cap=box(chart,DEEP);cap.pack(fill='x',padx=21,pady=(14,0))
        txt(cap,'С УСТРОЙСТВА НА ПК',9,'#b3cdd1',True).pack(side='left')
        self.amount=txt(cap,'Счётчик маршрута   —',10,'#cbe2e2');self.amount.pack(side='right')
        self.speed=txt(chart,'—',23,WHITE,True);self.speed.pack(anchor='w',padx=20)
        self.canvas=tk.Canvas(chart,bg=DEEP,height=117,highlightthickness=0);self.canvas.pack(fill='x',padx=20,pady=(0,12))
        self.canvas.bind('<Configure>',lambda _:self.draw())
        body=box(root,BG);body.pack(fill='both',expand=True,padx=28,pady=(16,12))
        body.columnconfigure(0,weight=1,uniform='p');body.columnconfigure(1,weight=1,uniform='p');body.rowconfigure(0,weight=1)
        left=box(body);left.grid(row=0,column=0,sticky='nsew',padx=(0,8))
        right=box(body);right.grid(row=0,column=1,sticky='nsew',padx=(8,0))
        txt(left,'Устройство',14,INK,True).pack(anchor='w',padx=20,pady=(14,6))
        self.combo=ttk.Combobox(left,state='readonly',font=font(11))
        self.combo.pack(fill='x',padx=20,ipady=4,pady=5)
        self.combo.bind('<<ComboboxSelected>>',lambda _:self.change())
        self.detail=txt(left,'Ожидание данных',10,MUTED);self.detail.pack(anchor='w',padx=20,pady=(4,12))
        box(left,BG).pack(fill='x',padx=20,ipady=1)
        self.route=txt(left,'Маршрут пока неизвестен',11,INK,True);self.route.pack(anchor='w',padx=20,pady=(12,5))
        self.hint=txt(left,'',10,MUTED,justify='left',wraplength=345);self.hint.pack(anchor='w',padx=20)
        txt(right,'Через VPN',14,INK,True).pack(anchor='w',padx=20,pady=(14,6))
        self.flags=set();self.switches={}
        for i,k in enumerate(g.SERVICES):
            row=box(right);row.pack(fill='x',padx=20,pady=7)
            ico=tk.Canvas(row,width=34,height=34,bg=WHITE,highlightthickness=0);ico.pack(side='left')
            ico.create_oval(0,0,34,34,fill=['#229ed9','#ed3348','#14252b'][i],outline='')
            if i==0:ico.create_polygon(6,16,27,8,22,26,15,20,22,13,12,19,fill='white')
            if i==1:ico.create_polygon(13,10,24,17,13,24,fill='white')
            if i==2:ico.create_text(17,17,text='♪',fill='white',font=font(16,True))
            txt(row,k,11,INK,True).pack(side='left',padx=12)
            sw=tk.Canvas(row,width=54,height=30,highlightthickness=0,bg=WHITE,cursor='hand2',takefocus=True)
            sw.pack(side='right');self.switches[k]=sw
            for event in ('<Button-1>','<space>'):sw.bind(event,lambda _,k=k:self.toggle(k))
        self.repaint()
        txt(right,'Выключенные сервисы идут напрямую.',9,MUTED).pack(anchor='w',padx=20,pady=(5,0))
        foot=box(root,BG);foot.pack(fill='x',padx=28,pady=(0,20))
        self.apply_btn=button(foot,'Применить',self.apply,True);self.apply_btn.pack(side='right')
        button(foot,'Сбросить выбор',self.reset).pack(side='right',padx=10)
        self.note=txt(foot,'',9,MUTED,wraplength=460,justify='left');self.note.pack(side='left')
        self.apply_btn.config(state='disabled')
        threading.Thread(target=self.worker,daemon=True).start()
        root.after(100,self.pump)
        if self.profile:self.q.put(('connect',self.profile))
        else:
            self.badge.config(text='●   Нет подключения',fg=MUTED)
            self.note.config(text='Откройте «Подключение», чтобы добавить MikroTik.')
            root.after(350,self.settings)
    def draw(self):
        c=self.canvas;c.delete('all');w=c.winfo_width()-6
        if w<100:return
        data=list(self.points);peak=max(1,max((v for t,v in data),default=0))*1.12
        for y in (10,49,88):c.create_line(3,y,w,y,fill='#2b4952',dash=(4,4))
        for x,t,a in ((3,'−60 с','w'),(w//2,'−30 с','center'),(w,'сейчас','e')):
            c.create_text(x,106,anchor=a,text=t,fill='#a5c1c6',font=font(9))
        xy=[(max(3,w-(time.monotonic()-t)*(w-3)/60),88-78*v/peak) for t,v in data if time.monotonic()-t<=60]
        if len(xy)>1:
            c.create_polygon([(xy[0][0],88)]+xy+[(xy[-1][0],88)],fill='#18544f')
            c.create_line(xy,width=2,fill=LIME)
        if xy:
            x,y=xy[-1];c.create_oval(x-3,y-3,x+3,y+3,fill=LIME,outline='')
    def repaint(self):
        for k,c in self.switches.items():
            on=k in self.flags;c.delete('all');pill(c,3,3,48,24,GREEN if on else '#bdcdd2')
            x=29 if on else 7;c.create_oval(x,6,x+18,24,fill=WHITE,outline='')
    def toggle(self,k):
        if not self.s or self.busy:return
        self.flags.symmetric_difference_update([k]);self.repaint();self.change()
    def change(self):
        if not self.s:return
        self.dirty=True;self.info()
        self.note.config(text='Изменения ещё не применены.')
    def info(self):
        a,m=self.names.get(self.combo.get(),('',''))
        self.detail.config(text=a+'    ·    '+m if a else 'Выберите активную аренду DHCP')
        self.apply_btn.config(state='normal' if (self.dirty or not self.profile.get('external')) and a and not self.busy and self.s else 'disabled',disabledforeground='#68868a',bg=GREEN if self.dirty or not self.profile.get('external') else '#d8e6e8')
    def reset(self):
        if not self.s or self.busy:return
        self.dirty=False;self.flags=set(self.s['services']);self.repaint()
        self.combo.set(next((n for n,(_,m) in self.names.items() if m==self.s['mac']), ''))
        self.info();self.note.config(text='Обновление каждые 2 с' if self.profile.get('external') else 'Для запуска выберите устройство и нажмите «Применить».' if not self.s['active'] else 'Оставьте окно открытым для проверки VPN.')
    def apply(self):
        if not self.s or self.busy or self.combo.get() not in self.names:return
        a,m=self.names[self.combo.get()]
        msg=f'Устройство {a}\nЧерез VPN — {", ".join(sorted(self.flags)) or "ничего"}\n\n'
        if self.s['mode']=='v1':msg+='Общий список разделится на три. Старое правило будет отключено. Может потребоваться обновление DNS на телефоне.\n\n'
        if self.s['mode']=='new':msg+='Будут созданы таблица маршрутов, правила mangle и списки DNS. Убедитесь, что у вас есть резервная копия и настроена пересылка IPv4 на ПК.\n\n'
        if not self.profile.get('external'):msg+='Проверка VPN действует, пока окно открыто. Нужна активная пересылка IPv4 на ПК.\n\n'
        msg+='Предыдущий выбор будет заменён. На устройстве укажите DNS роутера. Применить настройки MikroTik?'
        if messagebox.askyesno('Подтвердите изменения',msg,default='no'):
            self.busy=True;self.info();self.note.config(text='Применяю настройки…')
            self.q.put(('apply',((a,m),sorted(self.flags))))
    def settings(self):
        if self.busy or self.pending:return
        self.pending=True
        d=tk.Toplevel(self.r);d.title('Подключение к MikroTik');d.configure(bg=WHITE);d.resizable(False,False)
        d.transient(self.r);d.grab_set()
        txt(d,'RouterOS   /   SSH',15,INK,True).pack(anchor='w',padx=24,pady=(18,8))
        fields={}
        for name,label in [('host','Локальный IPv4'),('port','Порт SSH'),('user','Пользователь'),('password','Пароль')]:
            txt(d,label,10,MUTED).pack(anchor='w',padx=24,pady=(6,2))
            e=ttk.Entry(d,width=38,font=font(11),show='•' if name=='password' else '')
            e.pack(padx=24,ipady=4);fields[name]=e
            if name!='password':e.insert(0,str(self.profile.get(name,22 if name=='port' else '')))
        txt(d,'Пароль сохраняется локально через Windows DPAPI.\nДля нового подключения введите его заново.',9,MUTED,justify='left').pack(anchor='w',padx=24,pady=12)
        def close():
            self.pending=False;d.destroy()
        d.protocol('WM_DELETE_WINDOW',close)
        def connect():
            p={k:e.get() for k,e in fields.items()}
            try:
                g.address(p['host']);g.check(0<int(p['port'])<65536 and p['user'] and p['password'],'Проверьте поля')
            except Exception as e:return messagebox.showerror('SSH',str(e),parent=d)
            if p['host']==self.profile.get('host'):
                for k in ('pin','external'):
                    if k in self.profile:p[k]=self.profile[k]
            close();self.s=None;self.dirty=False;self.last=None;self.points.clear();self.busy=True;self.info()
            self.q.put(('connect',p));self.badge.config(text='Подключение…')
        button(d,'Проверить и сохранить',connect,True).pack(fill='x',padx=24,pady=(0,20))
    def worker(self):
        c=None;p=None;next_time=0;last_list=0;last_pulse=0;clients={};manage=False
        def trust(pin):
            response=queue.Queue()
            self.events.put(('pin',(pin,response)))
            return response.get(timeout=90)
        while True:
            kind='poll'
            try:
                try:kind,data=self.q.get(timeout=max(0,next_time-time.monotonic()) if p else 600)
                except queue.Empty:
                    if not p:continue
                if kind=='connect':
                    if c:c.close()
                    c=None;p=data;manage=False;last_list=0
                if not p:continue
                if not c:
                    c=g.Link(p,trust if kind=='connect' else None)
                    if kind=='connect':
                        g.store(p);self.events.put(('profile',p))
                if kind=='apply':
                    state=g.apply(c,*data);manage=True;last_list=0
                else:state=g.read(c)
                if time.monotonic()-last_list>14 or not last_list:
                    clients=g.devices(c);last_list=time.monotonic()
                self.events.put(('done' if kind=='apply' else 'data',(state,clients,c.host,c.pc)))
                next_time=time.monotonic()+2
                if manage and not p.get('external') and state['mode']=='v2' and state['services'] and time.monotonic()-last_pulse>8:
                    if g.healthy(c.pc):g.pulse(c,state)
                    last_pulse=time.monotonic()
            except Exception as e:
                if c:c.close()
                c=None
                if kind=='connect':p=None
                self.events.put(('error',str(e)[:135] or 'Нет связи с RouterOS'))
                next_time=time.monotonic()+6
    def pump(self):
        self.r.after(125,self.pump)
        while not self.events.empty():
            kind,v=self.events.get()
            if kind=='pin':
                pin,q=v;q.put(messagebox.askyesno('Ключ SSH','Сверьте отпечаток ключа роутера перед входом.\n\n'+pin+'\n\nДоверять этому ключу?',default='no'));continue
            if kind=='profile':self.profile=v;self.busy=False;continue
            if kind=='error':
                self.badge.config(text='●   Нет связи',fg='#b34524');self.speed.config(text='—')
                self.note.config(text=v);self.s=None;self.busy=False;self.info();self.last=None;self.dirty=False;self.points.clear();self.draw()
                self.route.config(text='Статус недоступен');self.hint.config(text='Проверьте SSH и доступность роутера.');continue
            state,clients,host,pc=v
            initial=self.s is None or kind=='done'
            self.s=state;self.names={f'{name}   ·   {a}':(a,m) for m,(a,name) in clients.items()}
            self.combo.config(values=list(self.names))
            self.subtitle.config(text='MikroTik    /    '+host+'     •     ПК    '+pc)
            self.badge.config(text='●   VPN активен' if state['active'] else '●   Прямой маршрут',fg=GREEN if state['active'] else MUTED)
            self.route.config(text='Через ПК   →   v2RayTun' if state['active'] else 'Напрямую через провайдера')
            self.hint.config(text=('Сейчас выбрано   '+state['ip']+'\nDNS на устройстве   '+host) if state['ip'] else 'Выберите устройство и нужные сервисы.')
            if kind=='done':
                self.busy=False;self.dirty=False;self.last=None;self.points.clear()
            if not self.dirty and not self.busy:self.reset()
            else:self.info()
            if kind=='done':self.note.config(text='Настройки прочитаны обратно и проверены.')
            now=(time.monotonic(),state['total'])
            if self.last and now[1]<self.last[1]:self.points.clear()
            speed=g.rate(self.last,now)
            if self.last:self.points.append((now[0],speed))
            self.speed.config(text=(f'{speed/1000:.2f} Мбит/с' if speed>=1000 else f'{speed:.1f} кбит/с') if self.last else '—')
            self.last=now;self.amount.config(text=f"Счётчик маршрута    {now[1]/1e6:.2f} МБ")
            self.draw()

if __name__=='__main__':
    import ctypes
    ctypes.windll.user32.SetProcessDPIAware()
    root=tk.Tk()
    root.tk.call('tk','scaling',4/3)
    try:app=App(root)
    except Exception as exc:
        messagebox.showerror('Smart Gateway',str(exc));sys.exit(1)
    root.mainloop()


