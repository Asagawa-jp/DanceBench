from bench import *

class Studio:
    def __init__(self,root):
        self.root=root
        root.title('DanceBench   /   舞蹈动捕工作台')
        root.configure(bg='#101a2f')
        root.geometry('1170x720')
        root.minsize(1000,680)
        root.option_add('*Font',('Microsoft YaHei UI',10))
        self.busy=False
        self.take=None
        self.cache=None
        self.messages=queue.Queue()
        self.playing=False
        self.controls=[]
        left=tk.Frame(root,bg='#192843',padx=22,pady=18,width=360)
        left.pack(side='left',fill='y')
        left.pack_propagate(False)
        main=tk.Frame(root,bg='#101a2f',padx=24,pady=22)
        main.pack(side='left',expand=True,fill='both')
        def label(box,text,size=10,color='#b6c8e4'):
            tk.Label(box,text=text,fg=color,bg=box['bg'],font=('Microsoft YaHei UI',size,'bold'),anchor='w').pack(fill='x',pady=4)
        def button(box,text,fun,accent=False,**kw):
            b=tk.Button(box,text=text,command=fun,relief='flat',bd=0,bg='#85eee0' if accent else '#314867',fg='#12213d' if accent else 'white',cursor='hand2',padx=10,pady=7)
            b.pack(**kw)
            self.controls.append(b)
            return b
        def field(box,val,width=18):
            var=tk.StringVar(value=val)
            e=tk.Entry(box,textvariable=var,bg='#0f1b32',fg='white',insertbackground='white',relief='flat',width=width)
            e.pack(side='left',fill='x',expand=True,ipady=7)
            self.controls.append(e)
            return var
        label(left,'DanceBench',21,'#83eddf')
        label(left,'01    选择素材',12,'white')
        self.fields=[]
        for title,ext in [('原舞视频','*.mp4'),('动作文件','*.npz'),('角色视频 · 可选','*.mp4')]:
            row=tk.Frame(left,bg=left['bg'])
            row.pack(fill='x',pady=5)
            v=field(row,'')
            self.fields.append(v)
            button(row,title,lambda var=v,f=ext:self.pick(var,f),side='right',padx=(5,0))
        button(left,'从原舞提取动作  ·  FlowHMR',self.extract,fill='x',pady=8)
        label(left,'02    署名和时间轴',12,'white')
        label(left,'原舞作者 / 作品编号')
        r=tk.Frame(left);r.pack(fill='x')
        self.fields.append(field(r,''))
        for names,vals in [(('动作起点 / 秒','时长 / 秒 · 0 全段'),('0','0')),(('骨架角度 / °','视频偏移 / 帧'),('20','0'))]:
            r=tk.Frame(left,bg=left['bg']);r.pack(fill='x',pady=4)
            for title,val in zip(names,vals):
                box=tk.Frame(r,bg=left['bg']);box.pack(side='left',fill='x',expand=True,padx=2)
                label(box,title,9)
                self.fields.append(field(box,val,9))
        button(left,'加载并预览',self.load,True,fill='x',pady=12)
        label(left,'单人固定机位   /   30 fps   /   本地处理',9)
        label(main,'动作对照',18,'white')
        self.status=tk.StringVar(value='选择原舞和 NPZ，或先从视频提取动作。')
        tk.Label(main,textvariable=self.status,fg='#89e5dd',bg=main['bg'],anchor='w',wraplength=600,justify='left').pack(fill='x',pady=6)
        self.view=tk.Canvas(main,bg='#172743',highlightthickness=0)
        self.view.pack(fill='both',expand=True,pady=12)
        self.view.create_text(290,180,text='原舞    /    角色动画    /    52 关节骨架',fill='#b4cbe8',font=('Microsoft YaHei UI',14,'bold'))
        self.seek=tk.Scale(main,from_=0,to=0,orient='horizontal',command=self.show,bg=main['bg'],fg='white',troughcolor='#30405e',highlightthickness=0,bd=0,sliderlength=16)
        self.seek.pack(fill='x')
        self.controls.append(self.seek)
        actions=tk.Frame(main,bg=main['bg']);actions.pack(fill='x',pady=10)
        self.play=button(actions,'播放',self.toggle,side='left')
        button(actions,'导出对照 MP4',lambda:self.save('.mp4'),True,side='right')
        button(actions,'导出动作 VMD',lambda:self.save('.vmd'),side='right',padx=8)
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.after(150,self.poll)
    def pick(self,var,ext):
        path=filedialog.askopenfilename(filetypes=[('素材',ext)])
        if path:var.set(path)
    def params(self):return tuple(v.get().strip().strip('"') for v in self.fields)
    def stop(self):
        self.playing=False
        self.play.config(text='播放')
    def load(self):
        self.stop()
        try:
            args=self.params()
            if self.take:self.take.close()
            self.take=None
            self.take=Take(*args)
            self.cache=args
            self.seek.config(to=self.take.count-1)
            self.seek.set(0)
            self.show(0)
        except Exception as e:messagebox.showerror('无法加载',str(e))
    def show(self,n):
        if not self.take or self.busy:return
        try:
            b=self.take.frame(int(n))
            pic=Image.fromarray(cv.cvtColor(b,cv.COLOR_BGR2RGB))
            pic.thumbnail((max(100,self.view.winfo_width()),max(100,self.view.winfo_height())))
            self.photo=ImageTk.PhotoImage(pic)
            self.view.delete('all')
            self.view.create_image(self.view.winfo_width()/2,self.view.winfo_height()/2,image=self.photo)
            self.status.set(f'第 {int(n)+1} / {self.take.count} 帧     ·     {int(n)/30:.2f} s     ·     视频起始帧 {self.take.first}')
        except Exception as e:self.stop();self.status.set(str(e))
    def toggle(self):
        if not self.take:return
        if self.playing:return self.stop()
        self.playing=True
        self.play.config(text='暂停')
        if self.seek.get()==self.take.count-1:self.seek.set(0)
        self.clock=time.monotonic()-self.seek.get()/30
        self.tick()
    def tick(self):
        if not self.playing:return
        n=int((time.monotonic()-self.clock)*30)
        self.seek.set(min(self.take.count-1,n))
        if n>=self.take.count-1:return self.stop()
        self.root.after(32,self.tick)
    def extract(self):
        video=Path(self.params()[0])
        if not video.is_file():return messagebox.showinfo('提示','请先选择原舞视频')
        choice=messagebox.askyesnocancel('启动本地动捕','需要已安装模型。选择“是”只提取前 5 秒，选择“否”处理整段。')
        if choice is not None:
            for j in (4,5,7):self.fields[j].set('0')
            self.job(lambda log:generate(video,log,5 if choice else 0))
    def save(self,ext):
        if self.cache!=self.params() or not self.take:self.load()
        if not self.take:return
        name=filedialog.asksaveasfilename(defaultextension=ext,filetypes=[(ext,'*'+ext)])
        if name:
            dest=Path(name)
            def write(log):
                guard()
                self.take.export(dest,log)
                return str(dest)
            self.job(write)
    def job(self,fun):
        self.stop()
        self.busy=True
        for c in self.controls:c.config(state='disabled')
        self.status.set('准备中…')
        def worker():
            try:self.messages.put(('done',fun(lambda s:self.messages.put(('progress',s)))))
            except Exception as e:self.messages.put(('error',str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def poll(self):
        while not self.messages.empty():
            kind,data=self.messages.get()
            if kind=='progress':self.status.set(data);continue
            self.busy=False
            for c in self.controls:c.config(state='normal')
            if kind=='error':
                self.status.set('任务停止，请检查输入及终端日志。')
                messagebox.showerror('任务停止',data)
            elif isinstance(data,tuple):
                for v,f in zip(self.fields,data):v.set(str(f))
                self.load()
            else:self.status.set('已导出  '+data)
        self.root.after(150,self.poll)
    def close(self):
        if self.busy:return messagebox.showinfo('任务进行中','请等待当前文件写入完成。')
        if self.take:self.take.close()
        self.root.destroy()
if __name__=='__main__':
    guard()
    window=tk.Tk()
    app=Studio(window)
    if len(sys.argv)==10 and sys.argv[1]=='--example':
        if all(Path(f).is_file() for f in sys.argv[2:4]):
            for field,val in zip(app.fields,sys.argv[2:]):
                field.set(str(val))
            window.after(300,app.load)
    window.mainloop()
