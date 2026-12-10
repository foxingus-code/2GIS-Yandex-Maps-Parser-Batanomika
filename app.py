import json
import os
import queue
import re
import sys
import threading
import time
import webbrowser
import tempfile
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox
import tkinter as tk
from tkinter import ttk
from urllib.parse import quote
import customtkinter as ctk
from PIL import Image
from playwright.sync_api import sync_playwright
from engine import FIELDS, collect_gis, collect_yandex, merge, export, Restricted, Cancelled, gis_search_url

ASSETS=Path(__file__).resolve().parent/"assets"
if getattr(sys,"frozen",False):
    bundled=Path(__file__).resolve().parent/"playwright"/"driver"/"package"/".local-browsers"
    if bundled.is_dir():os.environ["PLAYWRIGHT_BROWSERS_PATH"]=str(bundled)
HOME=Path(sys.executable).resolve().parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parent
CITIES={x["name"].casefold():x["code"] for x in json.loads((ASSETS/"cities.json").read_text(encoding="utf-8"))}

RUBRICS=json.loads((ASSETS/"rubrics.json").read_text(encoding="utf-8"))
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")
BG="#101224"; PANEL="#20263d"; BLUE="#586cff"; PURPLE="#9b70fa"; GREEN="#24b77b"
VERSION="1.1.1"
RELEASE_DATE="10.12.2026"
WEBSITE="https://batanomika.ru"
TELEGRAM="https://t.me/Batanomika"
CHANNEL="https://t.me/Batanomika_ai"
SUPPORT="https://t.tb.ru/pm_short/4HTlgoW4Mu7"
DEFAULTS={"images":False,"headless":False,"maximize":False,"remember":True,"animation":True,"empty":False,"split":False,"autosave":False,"folder":"","delay":0}

class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"Батаномика | Поиск организаций — {VERSION} от {RELEASE_DATE}")
        self.geometry("1200x820");self.minsize(920,680);self.configure(fg_color=BG)
        try:self.iconbitmap(str(ASSETS/"icon.ico"))
        except Exception:pass
        self.events=queue.Queue();self.stop=threading.Event();self.records=[];self.running=False
        self.worker_thread=None;self.rubric_codes={};self.settings=DEFAULTS.copy();self.target_progress=0;self.display_progress=0;self.started=0
        self.settings_path=HOME/"settings.json"
        try:
            saved=json.loads(self.settings_path.read_text(encoding="utf-8"));self.settings.update({k:v for k,v in saved.get("settings",{}).items() if k in DEFAULTS})
        except Exception:saved={}
        self.protocol("WM_DELETE_WINDOW",self.on_close)
        self.grid_columnconfigure(0,weight=1);self.grid_rowconfigure(1,weight=1)
        header=ctk.CTkFrame(self,fg_color="#f8faff",corner_radius=18)
        header.grid(row=0,column=0,sticky="ew",padx=18,pady=(14,4))
        logo=Image.open(ASSETS/"logo.png");self.logo=ctk.CTkImage(logo,size=(300,round(300*logo.height/logo.width)))
        ctk.CTkLabel(header,image=self.logo,text="").pack(side="left",padx=20,pady=14)
        header_info=ctk.CTkFrame(header,fg_color="transparent")
        header_info.pack(side="right",padx=20,pady=8)
        ctk.CTkLabel(header_info,text="Поиск организаций",text_color="#262b50",font=("Segoe UI",18,"bold")).pack(anchor="e")
        ctk.CTkLabel(header_info,text=f"Портативная версия {VERSION} • {RELEASE_DATE}",text_color="#646d88",font=("Segoe UI",12)).pack(anchor="e")
        self.tabs=ctk.CTkTabview(self,fg_color=BG,segmented_button_selected_color=BLUE,segmented_button_selected_hover_color=PURPLE,segmented_button_unselected_color="#252b43",corner_radius=16)
        self.tabs.grid(row=1,column=0,sticky="nsew",padx=18,pady=(0,8))
        for name in ("Поиск","Результаты","Настройки","О программе"):self.tabs.add(name)
        main=ctk.CTkScrollableFrame(self.tabs.tab("Поиск"),fg_color=BG);main.pack(fill="both",expand=True)
        main.grid_columnconfigure(0,weight=1,uniform="panel");main.grid_columnconfigure(1,weight=1,uniform="panel")
        def panel(row,col,title,accent):
            f=ctk.CTkFrame(main,fg_color=PANEL,corner_radius=20,border_width=1,border_color="#414a70");f.grid(row=row,column=col,sticky="nsew",padx=7,pady=7)
            ctk.CTkLabel(f,text=title,font=("Segoe UI",16,"bold"),text_color=accent).pack(anchor="w",padx=16,pady=(13,5));return f
        def label(parent,text):ctk.CTkLabel(parent,text=text,font=("Segoe UI",13,"bold"),text_color="#dfe5ff").pack(anchor="w",padx=16,pady=(8,3))
        left=panel(0,0,"01  География и рубрики",PURPLE);right=panel(0,1,"02  Источники и объём","#72caff")
        label(left,"Города России")
        self.cities=ctk.CTkEntry(left,height=34);self.cities.pack(fill="x",padx=16);self.cities.insert(0,"Самара")
        ctk.CTkButton(left,text="Выбрать города",height=32,fg_color="#3b426b",hover_color=BLUE,command=self.choose_cities).pack(anchor="w",padx=16,pady=5)
        label(left,"Рубрики / свободный запрос")
        self.categories=ctk.CTkEntry(left,height=34);self.categories.pack(fill="x",padx=16);self.categories.insert(0,"Мебельные производства")
        line=ctk.CTkFrame(left,fg_color="transparent");line.pack(fill="x",padx=16,pady=(5,12))
        ctk.CTkButton(line,text="Рубрикатор",width=120,fg_color="#56428a",hover_color=PURPLE,command=self.choose_rubrics).pack(side="left")
        ctk.CTkButton(line,text="Ссылки",width=90,fg_color="#3b426b",command=self.preview_links).pack(side="left",padx=7)
        self.gis=ctk.BooleanVar(value=True);self.ya=ctk.BooleanVar(value=True)
        line=ctk.CTkFrame(right,fg_color="transparent");line.pack(fill="x",padx=16,pady=7)
        for text,var,color in [("2ГИС",self.gis,GREEN),("Яндекс Карты",self.ya,"#d65376")]:ctk.CTkCheckBox(line,text=text,variable=var,fg_color=color).pack(side="left",padx=(0,16))
        label(right,"Лимит итоговой базы")
        self.limit=ctk.StringVar(value="100")
        ctk.CTkSegmentedButton(right,values=["10","100","500","1000","Все","Свой"],variable=self.limit,selected_color=BLUE).pack(fill="x",padx=16,pady=5)
        self.custom=ctk.CTkEntry(right,height=32,placeholder_text="Свой лимит (1–100000)");self.custom.pack(fill="x",padx=16,pady=5);self.custom.insert(0,"250")
        ctk.CTkLabel(right,text="Лимит общий для всех заданий, после фильтрации.",text_color="#aeb9db",wraplength=360).pack(anchor="w",padx=16,pady=(4,12))
        fields=panel(1,0,"03  Поля выгрузки","#9e8aff");self.fields={}
        grid=ctk.CTkFrame(fields,fg_color="transparent");grid.pack(fill="x",padx=14)
        for i,(k,v) in enumerate(FIELDS.items()):
            var=ctk.BooleanVar(value=k!="url");self.fields[k]=var
            ctk.CTkCheckBox(grid,text=v,variable=var,fg_color=BLUE,checkbox_width=19,checkbox_height=19).grid(row=i//2,column=i%2,sticky="w",padx=4,pady=5)
        grid.grid_columnconfigure(0,weight=1);grid.grid_columnconfigure(1,weight=1)
        line=ctk.CTkFrame(fields,fg_color="transparent");line.pack(fill="x",padx=16,pady=8)
        for title,val in [("Все поля",True),("Снять всё",False)]:ctk.CTkButton(line,text=title,width=100,height=28,fg_color="#3b426b",command=lambda v=val:[x.set(v) for x in self.fields.values()]).pack(side="left",padx=(0,6))
        filt=panel(1,1,"04  Фильтры и управление","#61e5b3")
        self.phone=ctk.BooleanVar(value=True);self.dupe=ctk.BooleanVar(value=True);self.addr=ctk.BooleanVar(value=False);self.email=ctk.BooleanVar(value=False);self.nosite=ctk.BooleanVar(value=False)
        for text,var in [("Только с телефоном",self.phone),("Исключить дубликаты",self.dupe),("Только с адресом",self.addr),("Только с Email",self.email),("Только без сайта",self.nosite)]:ctk.CTkCheckBox(filt,text=text,variable=var,fg_color=GREEN,checkbox_width=19,checkbox_height=19).pack(anchor="w",padx=16,pady=5)
        ctk.CTkLabel(filt,text="Разные филиалы сохраняются отдельными строками.",text_color="#aeb9db",wraplength=350).pack(anchor="w",padx=16,pady=8)
        footer=ctk.CTkFrame(self,fg_color="#252d46",corner_radius=20,border_width=1,border_color="#485178");footer.grid(row=2,column=0,sticky="ew",padx=18,pady=(0,14))
        buttons=ctk.CTkFrame(footer,fg_color="transparent");buttons.pack(fill="x",padx=16,pady=(12,5))
        self.start=ctk.CTkButton(buttons,text="▶  Начать поиск",width=175,height=40,corner_radius=18,fg_color=GREEN,hover_color="#15945f",text_color="#071b15",font=("Segoe UI",14,"bold"),command=self.start_job);self.start.pack(side="left")
        self.cancel=ctk.CTkButton(buttons,text="Остановить",width=115,height=40,corner_radius=18,fg_color="#444b68",state="disabled",command=self.stop.set);self.cancel.pack(side="left",padx=8)
        self.status=ctk.CTkLabel(buttons,text="Готов к поиску",font=("Segoe UI",13,"bold"));self.status.pack(side="left",padx=8)
        self.clock=ctk.CTkLabel(buttons,text="00:00",text_color="#bda5ff",font=("Segoe UI",16,"bold"));self.clock.pack(side="right")
        self.bar=ctk.CTkProgressBar(footer,progress_color=GREEN,fg_color="#3b4566",height=7);self.bar.pack(fill="x",padx=16,pady=(2,12));self.bar.set(0)
        result=self.tabs.tab("Результаты");result.grid_columnconfigure(0,weight=1);result.grid_rowconfigure(1,weight=1)
        self.summary=ctk.CTkLabel(result,text="Организации • 0",font=("Segoe UI",22,"bold"),text_color="#c2aaff");self.summary.grid(row=0,column=0,sticky="w",padx=10,pady=8)
        holder=tk.Frame(result,bg=PANEL);holder.grid(row=1,column=0,sticky="nsew",padx=10)
        style=ttk.Style(self);style.theme_use("clam");style.configure("Results.Treeview",background=PANEL,fieldbackground=PANEL,foreground="#e4e9ff",rowheight=27,borderwidth=0);style.configure("Results.Treeview.Heading",background="#343d60",foreground="#e4e9ff");style.map("Results.Treeview",background=[("selected",BLUE)])
        self.table=ttk.Treeview(holder,columns=tuple(FIELDS),show="headings",style="Results.Treeview");ys=ttk.Scrollbar(holder,command=self.table.yview);xs=ttk.Scrollbar(holder,orient="horizontal",command=self.table.xview);self.table.configure(yscrollcommand=ys.set,xscrollcommand=xs.set);ys.pack(side="right",fill="y");xs.pack(side="bottom",fill="x");self.table.pack(fill="both",expand=True)
        for k,v in FIELDS.items():self.table.heading(k,text=v);self.table.column(k,width=180,stretch=False)
        self.logbox=ctk.CTkTextbox(result,height=110,fg_color="#151a2e",font=("Consolas",12));self.logbox.grid(row=2,column=0,sticky="ew",padx=10,pady=8);self.logbox.configure(state="disabled")
        ex=ctk.CTkFrame(result,fg_color="transparent");ex.grid(row=3,column=0,sticky="ew",padx=10,pady=6)
        self.xlsx=ctk.CTkButton(ex,text="Excel",width=120,state="disabled",command=lambda:self.save(".xlsx"));self.csv=ctk.CTkButton(ex,text="CSV",width=100,state="disabled",command=lambda:self.save(".csv"));self.jsonbtn=ctk.CTkButton(ex,text="JSON",width=100,state="disabled",command=lambda:self.save(".json"));
        for w in (self.xlsx,self.csv,self.jsonbtn):w.pack(side="left",padx=4)
        self.make_settings()
        self.make_about()
        if self.settings["remember"]:
            for k in ("cities","categories","custom"):
                if k in saved:self._set_entry(getattr(self,k),[str(saved[k])])
            self.rubric_codes=saved.get("rubric_codes",{});self.limit.set(saved.get("limit","100") if saved.get("limit","100") in ["10","100","500","1000","Все","Свой"] else "100")
            for k in ("gis","ya","phone","dupe","addr","email","nosite"):
                if k in saved:getattr(self,k).set(bool(saved[k]))
            for k,v in saved.get("fields",{}).items():
                if k in self.fields:self.fields[k].set(bool(v))
        self.after(100,self.poll)

    def open_external(self, url):
        try:
            if not webbrowser.open_new_tab(url):
                raise RuntimeError("Не удалось открыть браузер")
        except Exception:
            messagebox.showinfo("Открыть ссылку", "Скопируйте адрес в браузер:\n" + url)

    def make_about(self):
        page=ctk.CTkScrollableFrame(self.tabs.tab("О программе"),fg_color=BG)
        page.pack(fill="both",expand=True)
        page.grid_columnconfigure(0,weight=1,uniform="about")
        page.grid_columnconfigure(1,weight=1,uniform="about")
        def card(row,col,span=1,color=PANEL,border="#414a70"):
            f=ctk.CTkFrame(page,fg_color=color,corner_radius=20,border_width=1,border_color=border)
            f.grid(row=row,column=col,columnspan=span,sticky="nsew",padx=7,pady=7)
            return f
        def heading(parent,text,color="#c2aaff",size=17):
            ctk.CTkLabel(parent,text=text,text_color=color,font=("Segoe UI",size,"bold"),anchor="w").pack(fill="x",padx=18,pady=(14,4))
        def body(parent,text,color="#c7d1ed"):
            label=ctk.CTkLabel(parent,text=text,text_color=color,font=("Segoe UI",13),justify="left",anchor="w",wraplength=360)
            label.pack(fill="x",padx=18,pady=(3,10))
            return label
        def link(parent,title,detail,url,color="#3b426b",hover=BLUE):
            row=ctk.CTkFrame(parent,fg_color="#181e32",corner_radius=12)
            row.pack(fill="x",padx=16,pady=4)
            txt=ctk.CTkFrame(row,fg_color="transparent")
            txt.pack(side="left",fill="x",expand=True,padx=10,pady=7)
            ctk.CTkLabel(txt,text=title,font=("Segoe UI",13,"bold"),anchor="w").pack(fill="x")
            ctk.CTkLabel(txt,text=detail,text_color="#aeb9db",font=("Segoe UI",12),anchor="w").pack(fill="x")
            ctk.CTkButton(row,text="Открыть ↗",width=96,height=32,corner_radius=12,fg_color=color,hover_color=hover,command=lambda:self.open_external(url)).pack(side="right",padx=8,pady=8)
        hero=card(0,0,2,color="#242b47",border="#60558e")
        mark=Image.open(ASSETS/"mark.png").convert("RGBA"); self.about_mark=ctk.CTkImage(mark,size=(88,88))
        ctk.CTkLabel(hero,image=self.about_mark,text="").pack(side="left",padx=(18,12),pady=12)
        intro=ctk.CTkFrame(hero,fg_color="transparent");intro.pack(side="left",fill="x",expand=True,pady=4)
        heading(intro,"Батаномика • Поиск организаций","#ffffff",22)
        body(intro,f"Портативная версия {VERSION}  |  Дата выпуска: {RELEASE_DATE}")
        author=card(1,0)
        heading(author,"О разработчике")
        heading(author,"Юрий Батанов","#ffffff",21)
        body(author,"Основатель Батаномики. Маркетолог и разработчик инструментов автоматизации бизнеса.")
        body(author,"Программа создана для поиска организаций, формирования клиентских баз и экономии времени.")
        support=card(1,1,color="#29243e",border="#7454a5")
        heading(support,"Поддержать проект","#c8a9ff")
        body(support,"Если программа оказалась полезной и сэкономила ваше время, вы можете поблагодарить автора добровольным донатом.")
        ctk.CTkButton(support,text="♥  Поддержать автора",height=42,width=220,corner_radius=16,fg_color="#7851c5",hover_color="#9567ed",font=("Segoe UI",14,"bold"),command=lambda:self.open_external(SUPPORT)).pack(anchor="w",padx=18,pady=(4,8))
        body(support,"Поддержка добровольная. Все функции доступны бесплатно.","#bfb3dc")
        contacts=card(2,0)
        heading(contacts,"Контакты и техподдержка","#72caff")
        link(contacts,"Официальный сайт","batanomika.ru",WEBSITE)
        link(contacts,"Telegram • связь с автором","@Batanomika",TELEGRAM)
        link(contacts,"Telegram-канал • новости и обновления","@Batanomika_ai",CHANNEL)
        actions=ctk.CTkFrame(contacts,fg_color="transparent");actions.pack(fill="x",padx=16,pady=(8,14))
        for title in ("Предложить улучшение","Сообщить об ошибке"):
            ctk.CTkButton(actions,text=title,height=32,fg_color="#3b426b",hover_color=BLUE,command=lambda:self.open_external(TELEGRAM)).pack(side="left",expand=True,fill="x",padx=3)
        help_card=card(2,1)
        heading(help_card,"Как пользоваться","#61e5b3")
        body(help_card,"1. Выберите города и рубрики.\n2. Отметьте источники, лимит, поля и фильтры.\n3. Нажмите «Начать поиск».\n4. Во вкладке «Результаты» сохраните Excel, CSV или JSON.")
        body(help_card,"При остановке задания можно сохранить уже собранные записи. Для поиска нужен интернет. Данные и настройки хранятся локально.")
        ctk.CTkButton(help_card,text="Перейти к поиску",fg_color="#3b426b",hover_color=BLUE,command=lambda:self.tabs.set("Поиск")).pack(anchor="w",padx=18,pady=(0,12))
        legal=card(3,0,2)
        heading(legal,"Информация и лицензии","#aeb9db",15)
        body(legal,"© 2026 Батаномика • Юрий Батанов. Справочники Parser2GIS 1.2.1 (Andy Trofimov / interlark), LGPL-3.0-or-later. Исходный браузерный движок Parser2GIS не встроен.")
        actions=ctk.CTkFrame(legal,fg_color="transparent");actions.pack(anchor="w",padx=16,pady=(0,12))
        ctk.CTkButton(actions,text="Лицензия справочников",fg_color="#3b426b",command=self.show_license).pack(side="left",padx=3)
        ctk.CTkButton(actions,text="Исходный проект ↗",fg_color="#3b426b",command=lambda:self.open_external("https://github.com/interlark/parser-2gis")).pack(side="left",padx=3)

    def show_license(self):
        try:
            text=(ASSETS.parent/"LICENSE-Parser2GIS.txt").read_text(encoding="utf-8")
        except OSError:
            messagebox.showinfo("Лицензия","LGPL-3.0-or-later. Текст лицензии доступен в исходном проекте Parser2GIS.")
            return
        win=ctk.CTkToplevel(self);win.title("Лицензия справочников Parser2GIS");win.geometry("760x580");win.transient(self)
        box=ctk.CTkTextbox(win,wrap="word");box.pack(fill="both",expand=True,padx=14,pady=14);box.insert("1.0",text);box.configure(state="disabled")

    def make_settings(self):
        frame=ctk.CTkScrollableFrame(self.tabs.tab("Настройки"),fg_color=BG);frame.pack(fill="both",expand=True)
        self.options={}
        for heading,opts in [("Браузер",[("images","Загружать изображения и видео"),("headless","Скрытый режим браузера"),("maximize","Открывать браузер развёрнутым")]),("Экспорт и интерфейс",[("empty","Удалять пустые столбцы"),("split","Телефоны в отдельных столбцах Excel / CSV"),("autosave","Автоматически сохранять Excel"),("remember","Запоминать настройки на этом компьютере"),("animation","Плавная анимация индикатора")])]:
            card=ctk.CTkFrame(frame,fg_color=PANEL,corner_radius=18,border_width=1,border_color="#414a70");card.pack(fill="x",padx=10,pady=7)
            ctk.CTkLabel(card,text=heading,font=("Segoe UI",17,"bold"),text_color=PURPLE).pack(anchor="w",padx=16,pady=8)
            for k,label in opts:
                v=ctk.BooleanVar(value=self.settings[k]);self.options[k]=v;ctk.CTkSwitch(card,text=label,variable=v,progress_color=GREEN).pack(anchor="w",padx=16,pady=6)
        self.delay=ctk.CTkEntry(frame);self.delay.pack(anchor="w",padx=20,pady=4);self.delay.insert(0,str(self.settings["delay"]))
        ctk.CTkLabel(frame,text="Дополнительная пауза после карточки (мс, 0–10000)").pack(anchor="w",padx=20)
        self.folder=ctk.CTkEntry(frame,placeholder_text="Папка экспорта (по умолчанию exports)");self.folder.pack(fill="x",padx=20,pady=5);self.folder.insert(0,self.settings["folder"])
        def choose():
            d=filedialog.askdirectory();
            if d:self._set_entry(self.folder,[d])
        ctk.CTkButton(frame,text="Выбрать папку",command=choose).pack(anchor="w",padx=20,pady=4)
        ctk.CTkButton(frame,text="Сохранить настройки",fg_color=GREEN,command=self.save_settings).pack(anchor="w",padx=20,pady=8)

    def save_settings(self):
        try:
            delay=int(self.delay.get());assert 0<=delay<=10000
        except (ValueError,AssertionError):messagebox.showwarning("Настройки","Пауза: целое число от 0 до 10000.");return False
        self.settings.update({k:v.get() for k,v in self.options.items()});self.settings.update(delay=delay,folder=self.folder.get().strip())
        data={"settings":self.settings}
        if self.settings["remember"]:
            data.update({k:getattr(self,k).get() for k in ("cities","categories","custom","limit","gis","ya","phone","dupe","addr","email","nosite")});data.update(fields={k:v.get() for k,v in self.fields.items()},rubric_codes=self.rubric_codes)
        try:self.settings_path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
        except OSError as e:self.log(f"Настройки не сохранены: {e}")
        return True

    def _values(self,entry):
        return list(dict.fromkeys(x.strip() for x in entry.get().split(";") if x.strip()))

    def _set_entry(self,entry,values):
        entry.delete(0,"end");entry.insert(0,"; ".join(values))

    def choose_cities(self):
        rows=json.loads((ASSETS/"cities.json").read_text(encoding="utf-8"))
        names=sorted({x["name"] for x in rows},key=str.casefold)
        chosen=set(self._values(self.cities))
        def apply(ids):
            self._set_entry(self.cities,sorted(ids,key=str.casefold))
        self.pick_dialog("Города России", [(n,n,"") for n in names],chosen,apply)

    def choose_rubrics(self):
        rows=[(str(k),v["label"],str(v.get("parentCode","0"))) for k,v in RUBRICS.items() if v.get("isRussian")]
        current=self._values(self.categories)
        selected={k for k,label,parent in rows if self.rubric_codes.get(label)==k and label in current}
        def apply(ids):
            self.rubric_codes={RUBRICS[k]["label"]:k for k in ids}
            self._set_entry(self.categories,list(dict.fromkeys([RUBRICS[k]["label"] for k in sorted(ids)])))
        self.pick_dialog("Рубрики 2ГИС • справочник 2024",rows,selected,apply,tree_mode=True)

    def pick_dialog(self,title,rows,selected,apply,tree_mode=False):
        win=ctk.CTkToplevel(self);win.title(title);win.geometry("820x680");win.transient(self);win.grab_set()
        search=ctk.CTkEntry(win,placeholder_text="Поиск по названию",height=36);search.pack(fill="x",padx=14,pady=12)
        holder=tk.Frame(win,bg="#1a2636");holder.pack(fill="both",expand=True,padx=14)
        style=ttk.Style(win);style.configure("Picker.Treeview",background="#1a2636",fieldbackground="#1a2636",foreground="#e3ebf7",rowheight=27);style.map("Picker.Treeview",background=[("selected","#4564f5")])
        tree=ttk.Treeview(holder,show="tree",style="Picker.Treeview",selectmode="browse");sb=ttk.Scrollbar(holder,command=tree.yview);tree.configure(yscrollcommand=sb.set);sb.pack(side="right",fill="y");tree.pack(side="left",fill="both",expand=True)
        byid={k:(label,parent) for k,label,parent in rows};chosen=set(selected)
        parents={p for k,l,p in rows};allowed=set(byid)-parents if tree_mode else set(byid)
        count=ctk.CTkLabel(win,text="");count.pack(pady=5)
        def refresh_count():count.configure(text=f"Выбрано: {len(chosen)}")
        def render(*args):
            tree.delete(*tree.get_children());q=search.get().casefold().strip()
            matches={k for k,(l,p) in byid.items() if q in l.casefold()}
            shown=set(matches)
            for k in list(matches):
                p=byid[k][1]
                while p in byid and p not in shown:
                    shown.add(p);p=byid[p][1]
            def add(k):
                if tree.exists(k):return
                l,p=byid[k]
                parent=p if p in shown and p!=k else ""
                if parent:add(parent)
                mark=("☑ " if k in chosen else "☐ ") if k in allowed else ""
                tree.insert(parent,"end",iid=k,text=mark+l,open=bool(q))
            for k in sorted(shown,key=lambda x:byid[x][0].casefold()):add(k)
            refresh_count()
        def toggle(event):
            k=tree.identify_row(event.y)
            if not k or k not in allowed:return
            if k in chosen:chosen.remove(k)
            else:chosen.add(k)
            tree.item(k,text=("☑ " if k in chosen else "☐ ")+byid[k][0]);refresh_count()
        tree.bind("<ButtonRelease-1>",lambda event:toggle(event) if tree.identify_row(event.y) in allowed else None)
        search.bind("<KeyRelease>",render)
        buttons=ctk.CTkFrame(win,fg_color="transparent");buttons.pack(fill="x",padx=14,pady=10)
        def select_visible():
            q=search.get().casefold().strip();chosen.update(k for k in allowed if q in byid[k][0].casefold());render()
        def clear():chosen.clear();render()
        ctk.CTkButton(buttons,text="Выбрать найденные",command=select_visible).pack(side="left",padx=4)
        ctk.CTkButton(buttons,text="Снять всё",command=clear).pack(side="left",padx=4)
        ctk.CTkButton(buttons,text="Применить",fg_color=BLUE,command=lambda:(apply(chosen),win.destroy())).pack(side="right",padx=4)
        ctk.CTkButton(buttons,text="Отмена",fg_color="#38475b",command=win.destroy).pack(side="right",padx=4)
        render()

    def preview_links(self):
        urls=[]
        for city in self._values(self.cities):
            for cat in self._values(self.categories):
                if self.gis.get() and city.casefold() in CITIES:
                    urls.append(gis_search_url(CITIES[city.casefold()],cat,self.rubric_codes.get(cat)))
                if self.ya.get():urls.append("https://yandex.ru/maps/?mode=search&text="+quote(cat+" "+city,safe=""))
        win=ctk.CTkToplevel(self);win.title(f"Поисковые ссылки: {len(urls)}");win.geometry("850x480");win.transient(self)
        box=ctk.CTkTextbox(win,wrap="word");box.pack(fill="both",expand=True,padx=14,pady=14);box.insert("1.0","\n\n".join(urls));box.configure(state="disabled")
        def copy():win.clipboard_clear();win.clipboard_append("\n".join(urls))
        ctk.CTkButton(win,text="Копировать ссылки",command=copy).pack(pady=(0,12))

    def log(self,text):
        self.logbox.configure(state="normal");self.logbox.insert("end",text+"\n");self.logbox.see("end");self.logbox.configure(state="disabled")

    def start_job(self):
        if self.running:return
        cities=[s.strip() for s in re.split("[;\\n]+",self.cities.get()) if s.strip()]
        cats=[s.strip() for s in re.split("[;\\n]+",self.categories.get()) if s.strip()]
        fields=[k for k,v in self.fields.items() if v.get()]
        sources=[s for s,v in [("2ГИС",self.gis),("Яндекс Карты",self.ya)] if v.get()]
        if not cities or not cats or not fields or not sources:
            messagebox.showwarning("Настройки","Укажи города, виды деятельности, источники и поля.");return
        if "2ГИС" in sources:
            missing=[x for x in cities if x.casefold() not in CITIES]
            if missing:
                messagebox.showwarning("Города","Нет в справочнике 2ГИС: "+", ".join(missing)+". Используй названия городов, а не областей.");return
        lim=self.limit.get()
        try:
            limit=None if lim=="Все" else int(self.custom.get() if lim=="Свой" else lim.split()[0])
            if limit is not None and not 1<=limit<=100000:raise ValueError()
        except ValueError:messagebox.showwarning("Лимит","Укажи число от 1 до 100000.");return
        if not self.save_settings():return
        cfg=(cities,cats,fields,sources,limit,self.phone.get(),self.dupe.get(),self.addr.get(),dict(self.rubric_codes),dict(self.settings),self.email.get(),self.nosite.get())
        self.records=[];self.job_options=dict(self.settings);self.export_fields=fields;self.stop.clear();self.running=True
        self.start.configure(state="disabled");self.cancel.configure(state="normal");self.xlsx.configure(state="disabled");self.csv.configure(state="disabled")
        self.jsonbtn.configure(state="disabled");self.table.delete(*self.table.get_children());self.summary.configure(text="Организации • 0");self.started=time.monotonic();self.target_progress=0;self.display_progress=0;self.bar.set(0);self.tabs.set("Результаты");self.logbox.configure(state="normal");self.logbox.delete("1.0","end");self.logbox.configure(state="disabled");self.log("Новое задание")
        self.worker_thread=threading.Thread(target=self.worker,args=(cfg,),daemon=True);self.worker_thread.start()

    def worker(self,cfg):
        cities,cats,fields,sources,limit,phone,dupe,addr,rubric_codes,options,require_email,no_site=cfg
        records=[];start=time.monotonic(); processed=0;errors=0
        def log(x):
            nonlocal errors
            if x.startswith(("2ГИС: карточка ","2ГИС: не удалось открыть страницу ","Яндекс: карточка ")):errors+=1
            self.events.put(("log",x))
        try:
            with sync_playwright() as p:
                # Installed Chrome is used first; downloaded Chromium is a development fallback.
                launch_options=dict(headless=options["headless"],args=["--start-maximized"] if options["maximize"] and not options["headless"] else [])
                browser=None
                for channel in ("chrome","msedge",None):
                    try:
                        browser=p.chromium.launch(**launch_options,**({"channel":channel} if channel else {}));break
                    except Exception:continue
                if browser is None:raise RuntimeError("Не найден Chrome, Edge или Chromium. Установите браузер или используйте сборку с Chromium.")
                try:
                    page=browser.new_context(locale="ru-RU",no_viewport=True).new_page() if options["maximize"] and not options["headless"] else browser.new_context(locale="ru-RU",viewport={"width":1440,"height":900}).new_page()
                    # Images and videos are not required for text contact extraction.
                    if not options["images"]:page.route("**/*",lambda route:route.abort() if route.request.resource_type in {"image","media"} else route.continue_())
                    blocked=set()
                    jobs=[(city,category,source) for city in cities for category in cats for source in sources]
                    for i,(city,category,source) in enumerate(jobs):
                        if self.stop.is_set():raise Cancelled()
                        if source in blocked:continue
                        if limit and len(records)>=limit:break
                        remaining=len(jobs)-i
                        quota=max(1,(limit-len(records)+remaining-1)//remaining) if limit else None
                        target=len(records)+quota if quota else None
                        cap=None if source=="2ГИС" else (max(quota+12,quota*2) if quota else None)
                        log(f"{source} | {city} | {category}")
                        gen=collect_gis(page,city,CITIES[city.casefold()],category,self.stop,log,cap,rubric_codes.get(category)) if source=="2ГИС" else collect_yandex(page,city,category,self.stop,log,cap)
                        try:
                            for r in gen:
                                processed+=1
                                if (not phone or r["phones"]) and (not addr or r["address"]) and (not require_email or r["emails"]) and (not no_site or not r["websites"]):merge(records,r,dupe)
                                if options["delay"] and self.stop.wait(options["delay"]/1000):raise Cancelled()
                                self.events.put(("progress",(len(records),processed,limit,time.monotonic()-start)))
                                if target and len(records)>=target:break
                        except Restricted as e:
                            blocked.add(source);errors+=1;log(str(e))
                        except Cancelled:raise
                        except Exception as e:
                            errors+=1;log(f"{source}: {type(e).__name__}: {str(e)[:200]}")
                        finally:gen.close()
                finally:browser.close()
        except Cancelled:log("Остановлено пользователем. Частичный результат сохранён в памяти.")
        except Exception as e:errors+=1;log(f"Ошибка запуска: {e}")
        finally:self.events.put(("done",(records,processed,errors,time.monotonic()-start)))

    def poll(self):
        try:
            while True:
                k,v=self.events.get_nowait()
                if k=="log":self.log(v)
                elif k=="progress":
                    n,p,limit,t=v;self.status.configure(text=f"В базе: {n}  |  Обработано: {p}  |  {t:.1f} с")
                    self.summary.configure(text=f"Организации • {n}")
                    if limit:self.target_progress=min(n/limit,1)
                elif k=="done":
                    self.records,p,e,t=v;secs=int(t);self.clock.configure(text=f"{secs//60:02d}:{secs%60:02d}");self.running=False;self.start.configure(state="normal");self.cancel.configure(state="disabled")
                    if self.records:
                        for w in (self.xlsx,self.csv,self.jsonbtn):w.configure(state="normal")
                        self.table.configure(displaycolumns=tuple(self.export_fields))
                        for r in self.records:self.table.insert("","end",values=["; ".join(r.get(k,[])) if isinstance(r.get(k),list) else r.get(k,"") for k in FIELDS])
                        if self.job_options["autosave"]:
                            try:
                                path=self.output_dir()/ ("Batanomika_Leads_"+time.strftime("%Y%m%d_%H%M%S")+".xlsx");export(self.records,self.export_fields,path,self.job_options);self.log("Сохранено: "+str(path))
                            except Exception as exc:self.log("Ошибка экспорта: "+str(exc))
                    if not self.stop.is_set() and not e:self.target_progress=1
                    self.summary.configure(text=f"Организации • {len(self.records)}")
                    self.status.configure(text=f"{'Остановлено' if self.stop.is_set() else 'С ошибками' if e else 'Завершено'}: {len(self.records)}  |  {t:.1f} с  |  Ошибок: {e}")
                    self.log(f"Обработано: {p}. Скорость: {p*60/max(t,.001):.1f} карточек/мин.")
        except queue.Empty:pass
        if self.running:
            secs=int(time.monotonic()-self.started);self.clock.configure(text=f"{secs//60:02d}:{secs%60:02d}")
        self.display_progress+=(self.target_progress-self.display_progress)*(0.28 if self.settings["animation"] else 1)
        if abs(self.target_progress-self.display_progress)<0.002:self.display_progress=self.target_progress
        self.bar.set(self.display_progress)
        self.after(100,self.poll)
    def output_dir(self):
        dest=Path(self.settings["folder"]) if self.settings["folder"] else HOME/"exports"
        dest.mkdir(parents=True,exist_ok=True);return dest
    def save(self,ext):
        try:dest=self.output_dir()
        except OSError:dest=Path.home()
        path=filedialog.asksaveasfilename(initialdir=str(dest),initialfile="Batanomika_Leads_"+time.strftime("%Y%m%d_%H%M%S")+ext,defaultextension=ext,filetypes=[({".xlsx":"Excel",".csv":"CSV",".json":"JSON"}[ext],"*"+ext)])
        if path:
            try:export(self.records,self.export_fields,path,self.settings);self.log("Сохранено: "+path)
            except Exception as e:messagebox.showerror("Экспорт",str(e))
    def on_close(self):
        if self.running:
            self.stop.set();self.log("Останавливаем браузер перед закрытием.");self.after(500,self.on_close);return
        self.save_settings();self.destroy()

def startup_log(message):
    # Keep diagnostics outside the temporary PyInstaller extraction directory.
    candidates = (HOME / "startup.log", Path(tempfile.gettempdir()) / "Batanomika-startup.log")
    for path in candidates:
        try:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + message + "\n")
            return path
        except OSError:
            continue
    return None


def main():
    startup_log(f"Version {VERSION}: building interface")
    app = None
    try:
        app = App()
        def report_callback(exc_type, exc_value, exc_tb):
            startup_log("Callback error: " + "".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
        app.report_callback_exception = report_callback
        app.after(0, lambda: startup_log("GUI event loop started"))
        app.mainloop()
        startup_log("GUI closed")
    except Exception:
        path = startup_log(traceback.format_exc())
        try:
            messagebox.showerror("Ошибка запуска Батаномики", "Не удалось открыть интерфейс.\nЖурнал: " + str(path))
        except Exception:
            pass
        if app is not None:
            try:
                app.destroy()
            except Exception:
                pass
        raise


if __name__ == "__main__":
    main()

