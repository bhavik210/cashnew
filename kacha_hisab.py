import os, sys, sqlite3, csv, subprocess, shutil
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
DB_FILE = os.path.join(APP_DIR, "kacha_hisab.db")

def dec(v):
    try: return Decimal(str(v or "0").strip()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception: return Decimal("0.00")
def fmt(v): return f"₹{dec(v):,.2f}"
def parse_date(value):
    value = (value or "").strip()
    for pattern in ("%d-%m-%Y", "%d-%m-%y", "%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try: return datetime.strptime(value, pattern).strftime("%Y-%m-%d")
        except ValueError: pass
    raise ValueError("Date must be like 7-10-2026, 7-10-26, or 07-10-2026.")
def show_date(value):
    try: return datetime.strptime(value, "%Y-%m-%d").strftime("%d-%m-%Y")
    except Exception: return value or ""
def install_library(module_name, package_name=None):
    """Install a missing optional library with the same Python that runs this app."""
    import importlib
    try:
        importlib.import_module(module_name)
        return True
    except ImportError:
        pass
    package_name = package_name or module_name
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", package_name])
        importlib.invalidate_caches()
        importlib.import_module(module_name)
        return True
    except Exception as exc:
        messagebox.showerror(
            "Library installation failed",
            f"Could not install {package_name}.\n\n"
            f"Open Command Prompt in the software folder and run:\n"
            f'"{sys.executable}" -m pip install {package_name}\n\n'
            f"Details: {exc}"
        )
        return False

def pdf_lib():
    if not install_library("reportlab", "reportlab>=4.0"):
        return None
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.units import mm
        from reportlab.pdfgen import canvas
        from reportlab.pdfbase.pdfmetrics import stringWidth
        return A4, colors, mm, canvas, stringWidth
    except ImportError:
        messagebox.showerror("PDF library error", "ReportLab is installed but could not be imported. Restart the software and try again.")
        return None

class DB:
    def __init__(self):
        self.conn = sqlite3.connect(DB_FILE)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.setup()
    def hascol(self, table, col):
        return col in [r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")]
    def setup(self):
        c=self.conn.cursor()
        c.execute("""CREATE TABLE IF NOT EXISTS parties(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, phone TEXT, address TEXT, city TEXT,
          opening_receivable REAL DEFAULT 0, opening_payable REAL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE TABLE IF NOT EXISTS vouchers(
          id INTEGER PRIMARY KEY AUTOINCREMENT, voucher_no TEXT NOT NULL, voucher_date TEXT NOT NULL,
          due_days INTEGER DEFAULT 0, due_date TEXT, party_id INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT 'SALE',
          notes TEXT, gross REAL DEFAULT 0, discount REAL DEFAULT 0, net REAL DEFAULT 0,
          round_off REAL DEFAULT 0, total REAL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(party_id) REFERENCES parties(id))""")
        c.execute("""CREATE TABLE IF NOT EXISTS voucher_lines(
          id INTEGER PRIMARY KEY AUTOINCREMENT, voucher_id INTEGER NOT NULL, sr_no INTEGER NOT NULL,
          description TEXT, qty REAL DEFAULT 0, rate REAL DEFAULT 0, discount REAL DEFAULT 0,
          amount REAL DEFAULT 0, net_amount REAL DEFAULT 0,
          FOREIGN KEY(voucher_id) REFERENCES vouchers(id) ON DELETE CASCADE)""")
        c.execute("""CREATE TABLE IF NOT EXISTS transactions(
          id INTEGER PRIMARY KEY AUTOINCREMENT, tx_date TEXT NOT NULL, party_id INTEGER NOT NULL,
          tx_type TEXT NOT NULL, amount REAL NOT NULL, mode TEXT, reference TEXT, remarks TEXT,
          created_at TEXT DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(party_id) REFERENCES parties(id))""")
        c.execute("""CREATE TABLE IF NOT EXISTS return_notes(
          id INTEGER PRIMARY KEY AUTOINCREMENT, return_no TEXT NOT NULL UNIQUE, return_date TEXT NOT NULL,
          party_id INTEGER NOT NULL, narration TEXT, gross REAL DEFAULT 0, discount REAL DEFAULT 0,
          total REAL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(party_id) REFERENCES parties(id))""")
        c.execute("""CREATE TABLE IF NOT EXISTS return_lines(
          id INTEGER PRIMARY KEY AUTOINCREMENT, return_id INTEGER NOT NULL, sr_no INTEGER NOT NULL,
          description TEXT, return_piece TEXT DEFAULT '', qty REAL DEFAULT 0, discount REAL DEFAULT 0, amount REAL DEFAULT 0,
          total_amount REAL DEFAULT 0, FOREIGN KEY(return_id) REFERENCES return_notes(id) ON DELETE CASCADE)""")
        # Backward-compatible schema migration: preserve all existing rows.
        if not self.hascol("parties","party_type"):
            c.execute("ALTER TABLE parties ADD COLUMN party_type TEXT NOT NULL DEFAULT 'SALE'")
        if not self.hascol("parties","credit_days"):
            c.execute("ALTER TABLE parties ADD COLUMN credit_days INTEGER NOT NULL DEFAULT 0")
        if not self.hascol("vouchers","narration"):
            c.execute("ALTER TABLE vouchers ADD COLUMN narration TEXT DEFAULT ''")
        if not self.hascol("return_lines","return_piece"):
            c.execute("ALTER TABLE return_lines ADD COLUMN return_piece TEXT DEFAULT ''")
        if not self.hascol("transactions","tx_no"):
            c.execute("ALTER TABLE transactions ADD COLUMN tx_no TEXT")
        # Preserve old transactions and give them a sequential shared voucher number.
        old_tx = c.execute("SELECT id FROM transactions WHERE tx_no IS NULL OR tx_no='' ORDER BY id").fetchall()
        next_no = c.execute("SELECT COALESCE(MAX(CAST(tx_no AS INTEGER)),0) FROM transactions WHERE tx_no GLOB '[0-9]*'").fetchone()[0]
        for row in old_tx:
            next_no += 1
            c.execute("UPDATE transactions SET tx_no=? WHERE id=?", (str(next_no), row["id"]))
        self.conn.commit()
    def parties(self): return self.conn.execute("SELECT * FROM parties ORDER BY name COLLATE NOCASE").fetchall()
    def party(self,pid): return self.conn.execute("SELECT * FROM parties WHERE id=?",(pid,)).fetchone()
    def balances(self,pid):
        p=self.party(pid); recv=float(p["opening_receivable"] or 0); pay=float(p["opening_payable"] or 0)
        for r in self.conn.execute("SELECT kind,total FROM vouchers WHERE party_id=?",(pid,)):
            if r["kind"]=="SALE": recv+=float(r["total"] or 0)
            else: pay+=float(r["total"] or 0)
        for r in self.conn.execute("SELECT tx_type,amount FROM transactions WHERE party_id=?",(pid,)):
            if r["tx_type"]=="RECEIPT": recv-=float(r["amount"] or 0)
            elif r["tx_type"]=="PAYMENT": pay-=float(r["amount"] or 0)
        for r in self.conn.execute("SELECT total FROM return_notes WHERE party_id=?",(pid,)): recv-=float(r["total"] or 0)
        return recv,pay
    def next_sale_no(self):
        vals=self.conn.execute("SELECT voucher_no FROM vouchers WHERE kind='SALE'").fetchall()
        nums=[]
        for r in vals:
            m=__import__("re").search(r"(\d+)$",r["voucher_no"] or "")
            if m: nums.append(int(m.group(1)))
        return f"SALE-{(max(nums or [0])+1):04d}"
    def next_return_no(self):
        vals=self.conn.execute("SELECT return_no FROM return_notes").fetchall()
        nums=[]
        for r in vals:
            m=__import__("re").search(r"(\d+)$",r["return_no"] or "")
            if m: nums.append(int(m.group(1)))
        return f"RETURN-{(max(nums or [0])+1):02d}"

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Kacha Hisab v3 - Party Accounting")
        self.geometry("1360x850"); self.minsize(1120,720); self.configure(bg="#f2f5f9")
        self.db=DB(); self.party_by_name={}; self.line_vars=[]
        st=ttk.Style(self)
        try: st.theme_use("clam")
        except Exception: pass
        st.configure("Treeview",rowheight=25,font=("Arial",9))
        st.configure("Treeview.Heading",font=("Arial",9,"bold"))
        st.configure("TNotebook.Tab",padding=(12,8),font=("Arial",9,"bold"))
        head=tk.Frame(self,bg="#17365d"); head.pack(fill="x")
        tk.Label(head,text="KACHA HISAB",bg="#17365d",fg="white",font=("Arial",19,"bold")).pack(side="left",padx=20,pady=14)
        tk.Label(head,text="Sale • Purchase • Return Note • Ledger • A4 PDF • Excel Export",bg="#17365d",fg="#dbe7f5").pack(side="left")
        self.nb=ttk.Notebook(self); self.nb.pack(fill="both",expand=True,padx=10,pady=10)
        self.tabs={}
        for key,label in [("dash","Dashboard"),("party","Party Master"),("voucher","Sale / Purchase Invoice"),("return","Return Note"),("tx","Payments & Receipts"),("ledger","Party Ledger"),("report","Invoice Details / Reports"),("utilities","Utilities")]:
            frame=ttk.Frame(self.nb); self.nb.add(frame,text=label); self.tabs[key]=frame
        self.build_dashboard(); self.build_party(); self.build_voucher(); self.build_return(); self.build_tx(); self.build_ledger(); self.build_report(); self.build_utilities()
        self.refresh_all()
        # Keep the rolling backup aligned with the active database from startup onward.
        self.create_auto_backup(False)
        self.auto_backup_tick_id = self.after(300000, self.auto_backup_tick)

    def tree(self,parent,cols,heads,widths=None,selectmode="browse",height=12):
        wrap=ttk.Frame(parent); wrap.pack(fill="both",expand=True,padx=8,pady=8)
        t=ttk.Treeview(wrap,columns=cols,show="headings",selectmode=selectmode,height=height)
        vs=ttk.Scrollbar(wrap,orient="vertical",command=t.yview); hs=ttk.Scrollbar(wrap,orient="horizontal",command=t.xview)
        t.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        t.grid(row=0,column=0,sticky="nsew"); vs.grid(row=0,column=1,sticky="ns"); hs.grid(row=1,column=0,sticky="ew")
        wrap.rowconfigure(0,weight=1); wrap.columnconfigure(0,weight=1)
        for i,c in enumerate(cols): t.heading(c,text=heads[i]); t.column(c,width=widths[i] if widths else 120,anchor="w")
        return t
    def entry(self,parent,label,var,row,col,width=22):
        tk.Label(parent,text=label,bg="white",anchor="w").grid(row=row,column=col,sticky="w",padx=5,pady=4)
        e=ttk.Entry(parent,textvariable=var,width=width); e.grid(row=row,column=col+1,sticky="ew",padx=5,pady=4); return e
    def combo(self,parent,label,var,values,row,col,width=22,state="readonly"):
        tk.Label(parent,text=label,bg="white",anchor="w").grid(row=row,column=col,sticky="w",padx=5,pady=4)
        e=ttk.Combobox(parent,textvariable=var,values=values,width=width,state=state)
        e.grid(row=row,column=col+1,sticky="ew",padx=5,pady=4); return e
    def datevar(self): return tk.StringVar(value=datetime.now().strftime("%d-%m-%Y"))

    def build_dashboard(self):
        f=self.tabs["dash"]; row=ttk.Frame(f); row.pack(fill="x",padx=10,pady=10)
        self.d_vars=[tk.StringVar(value="0"),tk.StringVar(value="₹0.00"),tk.StringVar(value="₹0.00")]
        for label,var in zip(["Total Parties","Receivable","Payable"],self.d_vars):
            card=tk.Frame(row,bg="white",highlightbackground="#d9e1f2",highlightthickness=1); card.pack(side="left",expand=True,fill="x",padx=5,ipady=10)
            tk.Label(card,text=label,bg="white",fg="#5b6b80").pack(pady=(10,3))
            tk.Label(card,textvariable=var,bg="white",fg="#17365d",font=("Arial",17,"bold")).pack(pady=(0,10))
        ttk.Label(f,text="Party-wise outstanding",font=("Arial",12,"bold")).pack(anchor="w",padx=15)
        self.dtree=self.tree(f,("name","type","credit","phone","city","recv","pay"),("Party","Type","Credit Days","Phone","City","Receivable ₹","Payable ₹"),(230,100,100,140,140,170,170))
        ttk.Button(f,text="Refresh",command=self.refresh_all).pack(anchor="e",padx=15,pady=5)

    def build_party(self):
        f=self.tabs["party"]; form=tk.Frame(f,bg="white",highlightbackground="#d9e1f2",highlightthickness=1); form.pack(fill="x",padx=10,pady=10)
        self.p_name=tk.StringVar(); self.p_phone=tk.StringVar(); self.p_addr=tk.StringVar(); self.p_city=tk.StringVar()
        self.p_type=tk.StringVar(value="SALE"); self.p_credit=tk.StringVar(value="0")
        self.p_openr=tk.StringVar(value="0"); self.p_openp=tk.StringVar(value="0"); self.p_edit=None
        self.entry(form,"Party Name *",self.p_name,0,0)
        self.entry(form,"Phone",self.p_phone,0,2)
        self.entry(form,"Address",self.p_addr,1,0,34)
        self.entry(form,"City",self.p_city,1,2)
        self.combo(form,"Party Type",self.p_type,["SALE","PURCHASE"],2,0)
        self.entry(form,"Credit Days",self.p_credit,2,2)
        self.entry(form,"Opening Receivable ₹",self.p_openr,3,0)
        self.entry(form,"Opening Payable ₹",self.p_openp,3,2)
        b=ttk.Frame(form); b.grid(row=4,column=0,columnspan=4,sticky="w",padx=5,pady=7)
        ttk.Button(b,text="Save Party",command=self.save_party).pack(side="left",padx=4)
        ttk.Button(b,text="Clear",command=self.clear_party).pack(side="left",padx=4)
        ttk.Label(f,text="Select a row to edit party details.",font=("Arial",9)).pack(anchor="w",padx=12)
        self.ptree=self.tree(f,("id","name","type","credit","phone","address","city","openr","openp"),("ID","Party","Type","Credit Days","Phone","Address","City","Opening Receivable","Opening Payable"),(45,200,90,90,130,260,130,150,150))
        self.ptree.bind("<<TreeviewSelect>>",self.select_party)
    def normalize_date_field(self,var):
        try: var.set(show_date(parse_date(var.get())))
        except Exception: pass

    def clear_party(self):
        self.p_edit=None
        for v in [self.p_name,self.p_phone,self.p_addr,self.p_city]:v.set("")
        self.p_type.set("SALE"); self.p_credit.set("0"); self.p_openr.set("0"); self.p_openp.set("0")
    def select_party(self,event=None):
        sel=self.ptree.selection()
        if not sel:return
        p=self.db.party(int(self.ptree.item(sel[0],"values")[0]))
        self.p_edit=p["id"]; self.p_name.set(p["name"]); self.p_phone.set(p["phone"] or "")
        self.p_addr.set(p["address"] or ""); self.p_city.set(p["city"] or "")
        self.p_type.set(p["party_type"] or "SALE"); self.p_credit.set(str(p["credit_days"] or 0))
        self.p_openr.set(str(p["opening_receivable"] or 0)); self.p_openp.set(str(p["opening_payable"] or 0))
    def save_party(self):
        if not self.p_name.get().strip(): messagebox.showerror("Required","Party name is required."); return
        try:
            data=(self.p_name.get().strip(),self.p_phone.get().strip(),self.p_addr.get().strip(),self.p_city.get().strip(),
                  float(self.p_openr.get() or 0),float(self.p_openp.get() or 0),self.p_type.get(),int(self.p_credit.get() or 0))
            if data[-1]<0: raise ValueError
            if self.p_edit:
                self.db.conn.execute("""UPDATE parties SET name=?,phone=?,address=?,city=?,opening_receivable=?,opening_payable=?,party_type=?,credit_days=? WHERE id=?""",data+(self.p_edit,))
            else:
                self.db.conn.execute("""INSERT INTO parties(name,phone,address,city,opening_receivable,opening_payable,party_type,credit_days) VALUES(?,?,?,?,?,?,?,?)""",data)
            self.db.conn.commit(); self.create_auto_backup(False); self.clear_party(); self.refresh_all(); messagebox.showinfo("Saved","Party saved.")
        except sqlite3.IntegrityError: messagebox.showerror("Duplicate","A party with this name already exists.")
        except ValueError: messagebox.showerror("Invalid","Credit days and opening balances must be valid numbers.")

    def build_voucher(self):
        f=self.tabs["voucher"]; form=tk.Frame(f,bg="white",highlightbackground="#d9e1f2",highlightthickness=1); form.pack(fill="x",padx=8,pady=7)
        self.v_kind=tk.StringVar(value="SALE"); self.v_no=tk.StringVar(); self.v_date=self.datevar(); self.v_days=tk.StringVar(value="0")
        self.v_due=tk.StringVar(); self.v_party=tk.StringVar(); self.v_phone=tk.StringVar(); self.v_city=tk.StringVar(); self.v_addr=tk.StringVar()
        self.v_narr=tk.StringVar()
        # First row: Party Name Selection on the left and Invoice No. on the right.
        self.v_party_combo=self.combo(form,"Party Name Selection",self.v_party,[],0,0)
        self.v_party_combo.bind("<<ComboboxSelected>>",self.v_party_changed)
        self.v_no_entry=self.entry(form,"Invoice No.",self.v_no,0,2)
        self.v_date_entry=self.entry(form,"Date (DD-MM-YYYY)",self.v_date,1,0)
        self.v_date_entry.bind("<FocusOut>",lambda e:self.normalize_date_field(self.v_date))
        self.v_kind_combo=self.combo(form,"Type",self.v_kind,["SALE","PURCHASE"],1,2)
        self.entry(form,"Credit Days",self.v_days,2,0)
        self.entry(form,"Due Date",self.v_due,2,2)
        self.v_kind.trace_add("write",lambda *_: self.v_kind_changed())
        self.v_date.trace_add("write",lambda *_: self.update_due())
        self.v_days.trace_add("write",lambda *_: self.update_due())
        self.v_info=tk.StringVar(value="Phone: — | City: — | Address: —")
        tk.Label(form,textvariable=self.v_info,bg="white",fg="#17365d",anchor="w").grid(row=3,column=0,columnspan=4,sticky="ew",padx=7,pady=3)
        self.entry(form,"Narration / Details",self.v_narr,4,0,65)
        tk.Label(f,text="Discount is percentage (%) per line. Amount = Qty × Rate; net amount is after discount.",font=("Arial",9,"bold")).pack(anchor="w",padx=12)
        lf=ttk.Frame(f); lf.pack(fill="both",expand=True,padx=8,pady=3); self.line_vars=[]
        heads=["Sr.","Description / Piece Details","Qty","Rate ₹","Discount %","Amount ₹","Total ₹"]
        for j,h in enumerate(heads): tk.Label(lf,text=h,bg="#dce6f1",font=("Arial",9,"bold")).grid(row=0,column=j,sticky="ew",padx=1,pady=1)
        for i in range(15):
            d,q,r,disc,amt,tot=[tk.StringVar() for _ in range(6)]; disc.set("0")
            self.line_vars.append((d,q,r,disc,amt,tot))
            tk.Label(lf,text=str(i+1)).grid(row=i+1,column=0,padx=3)
            ttk.Entry(lf,textvariable=d,width=42).grid(row=i+1,column=1,sticky="ew",padx=2,pady=1)
            ttk.Entry(lf,textvariable=q,width=8).grid(row=i+1,column=2,padx=2,pady=1)
            ttk.Entry(lf,textvariable=r,width=10).grid(row=i+1,column=3,padx=2,pady=1)
            ttk.Entry(lf,textvariable=disc,width=9).grid(row=i+1,column=4,padx=2,pady=1)
            ttk.Label(lf,textvariable=amt,width=12).grid(row=i+1,column=5,padx=2)
            ttk.Label(lf,textvariable=tot,width=12).grid(row=i+1,column=6,padx=2)
            for v in (q,r,disc):v.trace_add("write",lambda *_:self.calc_v())
        lf.columnconfigure(1,weight=1)
        bottom=ttk.Frame(f); bottom.pack(fill="x",padx=10,pady=5)
        self.v_gross=tk.StringVar(value="0.00"); self.v_disc=tk.StringVar(value="0.00"); self.v_round=tk.StringVar(value="0.00"); self.v_total=tk.StringVar(value="0.00")
        for label,var in [("Gross",self.v_gross),("Discount",self.v_disc),("Round Off",self.v_round),("Grand Total",self.v_total)]:
            ttk.Label(bottom,text=label+":",font=("Arial",9,"bold")).pack(side="left",padx=(8,2)); ttk.Label(bottom,textvariable=var,width=12).pack(side="left")
        ttk.Button(bottom,text="Save Invoice",command=self.save_voucher).pack(side="right",padx=4)
        ttk.Button(bottom,text="Clear",command=self.clear_voucher).pack(side="right",padx=4)
        self.v_kind_changed(); self.calc_v()
    def v_kind_changed(self):
        kind=self.v_kind.get()
        if kind=="SALE":
            self.v_no.set(self.db.next_sale_no()); self.v_no_entry.configure(state="readonly")
        else:
            self.v_no_entry.configure(state="normal")
            if self.v_no.get().startswith("SALE-"):self.v_no.set("")
        self.refresh_party_choices()
        self.v_party_changed()
    def refresh_party_choices(self):
        if not hasattr(self,"v_party_combo"):return
        # Show all parties; choosing a party automatically sets SALE/PURCHASE type.
        names=[p["name"] for p in self.db.parties()]
        self.v_party_combo["values"]=names
        if self.v_party.get() not in names:self.v_party.set(names[0] if names else "")
    def v_party_changed(self,event=None):
        p=self.party_by_name.get(self.v_party.get())
        if p:
            if p["party_type"] in ("SALE","PURCHASE") and self.v_kind.get()!=p["party_type"]:
                self.v_kind.set(p["party_type"])
            self.v_days.set(str(p["credit_days"] or 0))
            self.v_info.set(f"Phone: {p['phone'] or '—'} | City: {p['city'] or '—'} | Address: {p['address'] or '—'}")
            self.update_due()
        else:self.v_info.set("Phone: — | City: — | Address: —")
    def update_due(self):
        try:
            d=parse_date(self.v_date.get()); days=int(self.v_days.get() or 0)
            if days>=0:self.v_due.set(show_date((datetime.strptime(d,"%Y-%m-%d")+timedelta(days=days)).strftime("%Y-%m-%d")))
        except Exception:pass
    def calc_v(self):
        gross=Decimal(0); discount=Decimal(0)
        for d,q,r,dp,a,t in self.line_vars:
            try:
                qty=dec(q.get()); rate=dec(r.get()); percent=dec(dp.get())
                if qty<0 or rate<0 or percent<0 or percent>100:raise ValueError
                amount=qty*rate; off=amount*percent/Decimal(100); total=amount-off
                if d.get().strip() or q.get().strip() or r.get().strip():
                    a.set(f"{amount:.2f}");t.set(f"{total:.2f}");gross+=amount;discount+=off
                else:a.set("");t.set("")
            except Exception:a.set("");t.set("")
        net=gross-discount; rounded=net.quantize(Decimal("1"),rounding=ROUND_HALF_UP)
        self.v_gross.set(f"{gross:.2f}");self.v_disc.set(f"{discount:.2f}");self.v_round.set(f"{rounded-net:.2f}");self.v_total.set(f"{rounded:.2f}")
    def clear_voucher(self):
        self.v_date.set(datetime.now().strftime("%d-%m-%Y")); self.v_days.set("0");self.v_narr.set("")
        for d,q,r,dp,a,t in self.line_vars:d.set("");q.set("");r.set("");dp.set("0");a.set("");t.set("")
        self.v_no.set(self.db.next_sale_no() if self.v_kind.get()=="SALE" else "")
        self.calc_v()
    def save_voucher(self):
        p=self.party_by_name.get(self.v_party.get())
        if not p:messagebox.showerror("Party required","Select a party of the matching SALE/PURCHASE type.");return
        kind=self.v_kind.get(); no=self.v_no.get().strip()
        if not no:messagebox.showerror("Invoice number required","Enter purchase invoice number.");return
        try:
            iso=parse_date(self.v_date.get()); days=int(self.v_days.get() or 0)
            if days<0:raise ValueError
            due=(datetime.strptime(iso,"%Y-%m-%d")+timedelta(days=days)).strftime("%Y-%m-%d")
            lines=[];gross=Decimal(0);disc_total=Decimal(0)
            for i,(d,q,r,dp,a,t) in enumerate(self.line_vars,1):
                if not(d.get().strip() or q.get().strip() or r.get().strip()):continue
                qty=dec(q.get());rate=dec(r.get());percent=dec(dp.get())
                if qty<0 or rate<0 or percent<0 or percent>100:raise ValueError
                amount=qty*rate;off=amount*percent/Decimal(100);net=amount-off
                lines.append((i,d.get().strip(),float(qty),float(rate),float(percent),float(amount),float(net)))
                gross+=amount;disc_total+=off
            if not lines:messagebox.showerror("No items","Enter at least one item.");return
            net=gross-disc_total;rounded=net.quantize(Decimal("1"),rounding=ROUND_HALF_UP)
            existing=self.db.conn.execute("SELECT 1 FROM vouchers WHERE kind=? AND voucher_no=? LIMIT 1",(kind,no)).fetchone()
            if existing:
                messagebox.showerror("Duplicate invoice","This invoice number has already been saved for this voucher type.")
                return
            cur=self.db.conn.cursor()
            cur.execute("""INSERT INTO vouchers(voucher_no,voucher_date,due_days,due_date,party_id,kind,notes,narration,gross,discount,net,round_off,total)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",(no,iso,days,due,p["id"],kind,self.v_narr.get().strip(),self.v_narr.get().strip(),float(gross),float(disc_total),float(net),float(rounded-net),float(rounded)))
            vid=cur.lastrowid
            cur.executemany("""INSERT INTO voucher_lines(voucher_id,sr_no,description,qty,rate,discount,amount,net_amount) VALUES(?,?,?,?,?,?,?,?)""",[(vid,*ln) for ln in lines])
            self.db.conn.commit()
            self.create_auto_backup(False)
            self.clear_voucher();self.refresh_all()
            if messagebox.askyesno("Invoice saved","Invoice saved successfully. Print or save PDF now?"):self.export_invoice_pdf(vid)
        except sqlite3.IntegrityError:
            messagebox.showerror("Duplicate invoice","This invoice number is already used. Choose a different number.")
        except ValueError as e:
            messagebox.showerror("Invalid entry",str(e) or "Check date, credit days, quantity, rate and discount.")
        except Exception as e:messagebox.showerror("Error",str(e))

    def build_return(self):
        f=self.tabs["return"]; form=tk.Frame(f,bg="white",highlightbackground="#d9e1f2",highlightthickness=1);form.pack(fill="x",padx=10,pady=8)
        self.r_no=tk.StringVar();self.r_date=self.datevar();self.r_party=tk.StringVar();self.r_narr=tk.StringVar()
        # Party on the left, date on the right; return number directly below party.
        self.r_party_combo=self.combo(form,"Party Name",self.r_party,[],0,0)
        self.r_party_combo.bind("<<ComboboxSelected>>",self.r_party_changed)
        self.r_date_entry=self.entry(form,"Date (DD-MM-YYYY)",self.r_date,0,2)
        self.r_date_entry.bind("<FocusOut>",lambda e:self.normalize_date_field(self.r_date))
        self.r_no_entry=self.entry(form,"Return Note No.",self.r_no,1,0)
        self.r_no_entry.configure(state="readonly")
        self.r_no.set(self.db.next_return_no())
        self.r_info=tk.StringVar(value="Phone: — | City: — | Address: —")
        tk.Label(form,textvariable=self.r_info,bg="white",fg="#17365d",anchor="w").grid(row=1,column=2,columnspan=2,sticky="ew",padx=5)
        self.entry(form,"Narration / Details",self.r_narr,2,0,65)
        tk.Label(f,text="Return Note: enter the item details below. Amount is per piece; Total Amount is calculated after Discount %.",font=("Arial",9,"bold")).pack(anchor="w",padx=12)
        # Match the Sale Invoice table styling: pale-blue header, consistent row spacing,
        # stretched description columns, and fixed-width numeric columns. Keep Return Piece.
        lf=ttk.Frame(f);lf.pack(fill="both",expand=True,padx=8,pady=3);self.r_lines=[]
        headers=["Sr.","Description / Piece Details","Return Piece","Qty","Amount ₹","Discount %","Total Amount ₹"]
        for j,h in enumerate(headers):
            tk.Label(lf,text=h,bg="#dce6f1",font=("Arial",9,"bold"),anchor="center",relief="solid",bd=1).grid(row=0,column=j,sticky="nsew",padx=1,pady=1)
        for i in range(15):
            d,rp,q,a,dp,t=[tk.StringVar() for _ in range(6)];dp.set("0")
            self.r_lines.append((d,rp,q,a,dp,t))
            tk.Label(lf,text=str(i+1),anchor="center").grid(row=i+1,column=0,sticky="nsew",padx=1,pady=1)
            ttk.Entry(lf,textvariable=d,width=34).grid(row=i+1,column=1,sticky="ew",padx=2,pady=1)
            ttk.Entry(lf,textvariable=rp,width=20).grid(row=i+1,column=2,sticky="ew",padx=2,pady=1)
            ttk.Entry(lf,textvariable=q,width=8,justify="right").grid(row=i+1,column=3,sticky="ew",padx=2,pady=1)
            ttk.Entry(lf,textvariable=a,width=12,justify="right").grid(row=i+1,column=4,sticky="ew",padx=2,pady=1)
            ttk.Entry(lf,textvariable=dp,width=9,justify="right").grid(row=i+1,column=5,sticky="ew",padx=2,pady=1)
            ttk.Label(lf,textvariable=t,width=13,anchor="e").grid(row=i+1,column=6,sticky="ew",padx=2,pady=1)
            for v in (q,dp,a):v.trace_add("write",lambda *_:self.calc_return())
        lf.columnconfigure(1,weight=5);lf.columnconfigure(2,weight=3)
        for col in (0,3,4,5,6):lf.columnconfigure(col,weight=0)
        bottom=ttk.Frame(f);bottom.pack(fill="x",padx=10,pady=6)
        self.r_total=tk.StringVar(value="0.00")
        ttk.Label(bottom,text="Return Total ₹:",font=("Arial",10,"bold")).pack(side="left",padx=6)
        ttk.Label(bottom,textvariable=self.r_total,font=("Arial",10,"bold")).pack(side="left")
        ttk.Button(bottom,text="Save Return Note",command=self.save_return).pack(side="right",padx=4)
        ttk.Button(bottom,text="Clear",command=self.clear_return).pack(side="right",padx=4)
        listbar=ttk.Frame(f);listbar.pack(fill="x",padx=10,pady=(3,0))
        ttk.Label(listbar,text="Saved Return Notes").pack(side="left")
        ttk.Button(listbar,text="Print / Save Selected Return PDF",command=self.export_selected_return).pack(side="right")
        self.return_tree=self.tree(f,("id","date","number","party","total","narration"),
            ("ID","Date","Return Note No.","Party","Total ₹","Narration"),(45,110,145,230,130,320),height=7)
    def export_selected_return(self):
        sel=self.return_tree.selection()
        if not sel:
            messagebox.showwarning("Select return","Select a saved Return Note first.");return
        rid=int(self.return_tree.item(sel[0],"values")[0])
        self.export_return_pdf(rid)

    def r_party_changed(self,event=None):
        p=self.party_by_name.get(self.r_party.get())
        if p:self.r_info.set(f"Phone: {p['phone'] or '—'} | City: {p['city'] or '—'} | Address: {p['address'] or '—'}")
        else:self.r_info.set("Phone: — | City: — | Address: —")
    def calc_return(self):
        total=Decimal(0)
        for d,rp,q,a,dp,t in self.r_lines:
            try:
                qty=dec(q.get());percent=dec(dp.get());amount=dec(a.get())
                if qty<0 or percent<0 or percent>100 or amount<0:raise ValueError
                val=qty*amount*(Decimal(1)-percent/Decimal(100))
                if d.get().strip() or rp.get().strip() or q.get().strip() or a.get().strip():
                    t.set(f"{val:.2f}");total+=val
                else:t.set("")
            except Exception:t.set("")
        self.r_total.set(f"{total.quantize(Decimal('1'),rounding=ROUND_HALF_UP):.2f}")
    def clear_return(self):
        self.r_no.set(self.db.next_return_no());self.r_date.set(datetime.now().strftime("%d-%m-%Y"));self.r_narr.set("")
        for d,rp,q,a,dp,t in self.r_lines:d.set("");rp.set("");q.set("");a.set("");dp.set("0");t.set("")
        self.calc_return()
    def save_return(self):
        p=self.party_by_name.get(self.r_party.get())
        if not p:messagebox.showerror("Party required","Select a SALE party.");return
        no=self.r_no.get().strip()
        if not no:messagebox.showerror("Return number required","Enter a unique Return Note number, e.g. RETURN-01.");return
        try:
            date=parse_date(self.r_date.get()); rows=[];gross=Decimal(0);discount=Decimal(0)
            for i,(d,rp,q,a,dp,t) in enumerate(self.r_lines,1):
                if not(d.get().strip() or rp.get().strip() or q.get().strip() or a.get().strip()):continue
                qty=dec(q.get());percent=dec(dp.get());unit=dec(a.get())
                if qty<0 or percent<0 or percent>100 or unit<0:raise ValueError
                amount=qty*unit;off=amount*percent/Decimal(100);net=amount-off
                rows.append((i,d.get().strip(),rp.get().strip(),float(qty),float(percent),float(amount),float(net)))
                gross+=amount;discount+=off
            if not rows:messagebox.showerror("No items","Enter at least one returned item.");return
            total=(gross-discount).quantize(Decimal("1"),rounding=ROUND_HALF_UP)
            cur=self.db.conn.cursor()
            cur.execute("INSERT INTO return_notes(return_no,return_date,party_id,narration,gross,discount,total) VALUES(?,?,?,?,?,?,?)",
                (no,date,p["id"],self.r_narr.get().strip(),float(gross),float(discount),float(total)))
            rid=cur.lastrowid
            cur.executemany("INSERT INTO return_lines(return_id,sr_no,description,return_piece,qty,discount,amount,total_amount) VALUES(?,?,?,?,?,?,?,?)",
                [(rid,*r) for r in rows])
            self.db.conn.commit();self.create_auto_backup(False);self.clear_return();self.refresh_all()
            if messagebox.askyesno("Saved","Return Note saved. Print / PDF now?"):self.export_return_pdf(rid)
        except sqlite3.IntegrityError:messagebox.showerror("Duplicate Return No.","This Return Note number already exists.")
        except ValueError as e:messagebox.showerror("Invalid entry",str(e) or "Check date, qty, discount and amount.")
        except Exception as e:messagebox.showerror("Error",str(e))

    def build_tx(self):
        f=self.tabs["tx"];form=tk.Frame(f,bg="white",highlightbackground="#d9e1f2",highlightthickness=1);form.pack(fill="x",padx=10,pady=8)
        self.tx_date=self.datevar();self.tx_party=tk.StringVar();self.tx_type=tk.StringVar(value="RECEIPT")
        self.tx_no=tk.StringVar(value=self.db_next_tx_no());self.tx_amt=tk.StringVar();self.tx_mode=tk.StringVar(value="Cash");self.tx_ref=tk.StringVar();self.tx_rem=tk.StringVar()
        self.tx_date_entry=self.entry(form,"Date (DD-MM-YYYY)",self.tx_date,0,0)
        self.tx_date_entry.bind("<FocusOut>",lambda e:self.normalize_date_field(self.tx_date))
        self.tx_party_combo=self.combo(form,"Party",self.tx_party,[],0,2)
        self.tx_party_combo.bind("<<ComboboxSelected>>",self.tx_party_changed)
        self.entry(form,"Voucher No.",self.tx_no,1,0)
        self.combo(form,"Type",self.tx_type,["RECEIPT","PAYMENT"],1,2)
        self.entry(form,"Amount ₹",self.tx_amt,2,0)
        self.combo(form,"Mode",self.tx_mode,["Cash","Bank Transfer","UPI","Cheque","Other"],2,2)
        self.entry(form,"Reference / Cheque No.",self.tx_ref,3,0)
        self.entry(form,"Remarks",self.tx_rem,3,2,35)
        ttk.Button(form,text="Save Payment / Receipt",command=self.save_tx).grid(row=4,column=3,padx=5,pady=5)
        self.txtree=self.tree(f,("no","date","party","type","amount","mode","ref","remarks"),("Voucher No.","Date","Party","Type","Amount ₹","Mode","Reference","Remarks"),(90,110,210,100,130,120,140,300))
    def db_next_tx_no(self):
        try:
            values=[int(r[0]) for r in self.db.conn.execute("SELECT tx_no FROM transactions WHERE tx_no GLOB '[0-9]*'")]
            return str(max(values or [0])+1)
        except Exception:
            return "1"
    def tx_party_changed(self,event=None):
        p=self.party_by_name.get(self.tx_party.get())
        if p:
            self.tx_type.set("RECEIPT" if p["party_type"]=="SALE" else "PAYMENT")
    def save_tx(self):
        p=self.party_by_name.get(self.tx_party.get())
        try:
            if not p:raise ValueError("Select a party.")
            date=parse_date(self.tx_date.get());amount=float(self.tx_amt.get())
            if amount<=0:raise ValueError("Amount must be greater than zero.")
            tx_no=self.tx_no.get().strip()
            if not tx_no:raise ValueError("Voucher number is required.")
            if self.db.conn.execute("SELECT 1 FROM transactions WHERE tx_no=?",(tx_no,)).fetchone():
                raise ValueError("This voucher number already exists. Use the next number.")
            self.db.conn.execute("INSERT INTO transactions(tx_no,tx_date,party_id,tx_type,amount,mode,reference,remarks) VALUES(?,?,?,?,?,?,?,?)",
                (tx_no,date,p["id"],self.tx_type.get(),amount,self.tx_mode.get(),self.tx_ref.get().strip(),self.tx_rem.get().strip()))
            self.db.conn.commit();self.create_auto_backup(False);self.tx_no.set(self.db_next_tx_no());self.tx_amt.set("");self.tx_ref.set("");self.tx_rem.set("");self.refresh_all()
            messagebox.showinfo("Saved",f"Payment / Receipt saved. Voucher No.: {tx_no}")
        except Exception as e:messagebox.showerror("Invalid entry",str(e))

    def build_ledger(self):
        f=self.tabs["ledger"];bar=ttk.Frame(f);bar.pack(fill="x",padx=10,pady=8)
        self.led_party=tk.StringVar()
        self.combo(bar,"Party",self.led_party,[],0,0)
        ttk.Button(bar,text="Show Ledger",command=self.show_ledger).grid(row=0,column=4,padx=4)
        ttk.Button(bar,text="SAVE",command=self.export_ledger_pdf).grid(row=0,column=5,padx=4)
        self.led_summary=tk.StringVar(value="Select party and click Show Ledger.")
        ttk.Label(f,textvariable=self.led_summary,font=("Arial",10,"bold")).pack(anchor="w",padx=12)
        self.ledtree=self.tree(f,("date","type","ref","debit","credit","balance","details"),("Date","Entry","Voucher / Ref.","Debit ₹","Credit ₹","Running Balance ₹","Narration / Details"),(105,120,145,120,120,140,320))
        self.ledtree.bind("<Double-1>", self.open_ledger_invoice)
    def open_ledger_invoice(self, event=None):
        """Open the saved invoice details for a SALE/PURCHASE row in the ledger."""
        sel=self.ledtree.selection()
        if not sel: return
        values=self.ledtree.item(sel[0], "values")
        if len(values)<3: return
        entry_type=str(values[1]).strip().upper()
        invoice_no=str(values[2]).strip()
        if entry_type not in ("SALE", "PURCHASE") or not invoice_no:
            return
        party=self.party_by_name.get(self.led_party.get())
        if not party: return
        v=self.db.conn.execute("SELECT id FROM vouchers WHERE voucher_no=? AND kind=? AND party_id=? ORDER BY id DESC LIMIT 1",
                               (invoice_no,entry_type,party["id"])).fetchone()
        if not v:
            messagebox.showwarning("Invoice not found", f"Saved invoice {invoice_no} could not be found.")
            return
        self.rep_no.set(invoice_no)
        self.find_invoice()
        self.nb.select(self.tabs["report"])

    def ledger_rows(self,pid):
        p=self.db.party(pid); rows=[]
        if p["opening_receivable"]:rows.append((p["created_at"][:10],"Opening Receivable","Opening",float(p["opening_receivable"]),0,"Opening balance"))
        if p["opening_payable"]:rows.append((p["created_at"][:10],"Opening Payable","Opening",0,float(p["opening_payable"]),"Opening balance"))
        for v in self.db.conn.execute("SELECT * FROM vouchers WHERE party_id=?",(pid,)):
            debit=float(v["total"]) if v["kind"]=="SALE" else 0;credit=float(v["total"]) if v["kind"]=="PURCHASE" else 0
            rows.append((v["voucher_date"],v["kind"],v["voucher_no"],debit,credit,v["narration"] or v["notes"] or ""))
        for tx in self.db.conn.execute("SELECT * FROM transactions WHERE party_id=?",(pid,)):
            debit=float(tx["amount"]) if tx["tx_type"]=="PAYMENT" else 0;credit=float(tx["amount"]) if tx["tx_type"]=="RECEIPT" else 0
            rows.append((tx["tx_date"],tx["tx_type"],tx["reference"] or "",debit,credit,tx["remarks"] or tx["mode"] or ""))
        for r in self.db.conn.execute("SELECT * FROM return_notes WHERE party_id=?",(pid,)):
            rows.append((r["return_date"],"RETURN NOTE",r["return_no"],0,float(r["total"]),r["narration"] or ""))
        return sorted(rows,key=lambda x:(x[0],x[1],x[2]))
    def show_ledger(self):
        p=self.party_by_name.get(self.led_party.get())
        if not p:return
        for x in self.ledtree.get_children():self.ledtree.delete(x)
        rec,pay=self.db.balances(p["id"]);self.led_summary.set(f"{p['name']} | Receivable: {fmt(rec)} | Payable: {fmt(pay)}")
        balance=0
        for date,typ,ref,debit,credit,details in self.ledger_rows(p["id"]):
            balance+=debit-credit
            self.ledtree.insert("","end",values=(show_date(date),typ,ref,fmt(debit),fmt(credit),fmt(balance),details))

    def build_report(self):
        f=self.tabs["report"];bar=ttk.Frame(f);bar.pack(fill="x",padx=10,pady=8)
        self.rep_no=tk.StringVar()
        self.entry(bar,"Invoice / Challan No.",self.rep_no,0,0,26)
        ttk.Button(bar,text="Find Invoice",command=self.find_invoice).grid(row=0,column=4,padx=4)
        ttk.Button(bar,text="Print / Save Invoice PDF",command=self.export_found_invoice).grid(row=0,column=5,padx=4)
        self.rep_info=tk.StringVar(value="Enter a saved invoice number and click Find Invoice.")
        ttk.Label(f,textvariable=self.rep_info,font=("Arial",10,"bold")).pack(anchor="w",padx=12,pady=4)
        self.reptree=self.tree(f,("sr","desc","qty","rate","discount","amount","total"),("Sr.","Description / Piece Details","Qty","Rate ₹","Discount %","Amount ₹","Total ₹"),(50,390,80,110,110,130,130))
        ttk.Separator(f).pack(fill="x",padx=10,pady=6)
        ttk.Label(f,text="All saved invoices / challans",font=("Arial",11,"bold")).pack(anchor="w",padx=12)
        self.allv_tree=self.tree(f,("date","kind","no","party","total"),("Date","Type","Invoice No.","Party","Total ₹"),(110,100,150,260,140),selectmode="browse")
        self.allv_tree.bind("<Double-1>",self.use_selected_invoice)
    def find_invoice(self):
        no=self.rep_no.get().strip()
        v=self.db.conn.execute("SELECT v.*,p.name party FROM vouchers v JOIN parties p ON p.id=v.party_id WHERE v.voucher_no=? ORDER BY v.id DESC LIMIT 1",(no,)).fetchone()
        for x in self.reptree.get_children():self.reptree.delete(x)
        if not v:self.rep_info.set("Invoice not found.");return
        self.found_invoice_id=v["id"]
        self.rep_info.set(f"{v['kind']} | Invoice {v['voucher_no']} | Party: {v['party']} | Date: {show_date(v['voucher_date'])} | Due: {show_date(v['due_date'])} | Total: {fmt(v['total'])} | Narration: {v['narration'] or v['notes'] or ''}")
        for l in self.db.conn.execute("SELECT * FROM voucher_lines WHERE voucher_id=? ORDER BY sr_no",(v["id"],)):
            self.reptree.insert("","end",values=(l["sr_no"],l["description"],l["qty"],fmt(l["rate"]),l["discount"],fmt(l["amount"]),fmt(l["net_amount"])))
    def use_selected_invoice(self,event=None):
        sel=self.allv_tree.selection()
        if sel:
            self.rep_no.set(self.allv_tree.item(sel[0],"values")[2]);self.find_invoice()
    def export_found_invoice(self):
        if not hasattr(self,"found_invoice_id"):self.find_invoice()
        if hasattr(self,"found_invoice_id"):self.export_invoice_pdf(self.found_invoice_id)

    def build_utilities(self):
        f=self.tabs["utilities"]
        self.utility_nb=ttk.Notebook(f); self.utility_nb.pack(fill="both",expand=True,padx=8,pady=8)
        self.utility_excel=ttk.Frame(self.utility_nb); self.utility_backup=ttk.Frame(self.utility_nb)
        self.utility_nb.add(self.utility_excel,text="Excel Export")
        self.utility_nb.add(self.utility_backup,text="Backup / Restore")
        ttk.Label(self.utility_excel,text="Export your local accounting data to an Excel workbook (.xlsx). This creates a snapshot; it is not a live online sync.",font=("Arial",11,"bold"),wraplength=850).pack(anchor="w",padx=18,pady=18)
        ttk.Label(self.utility_excel,text="The workbook contains Party Master, Invoices, Invoice Lines, Payments & Receipts, Return Notes, and Return Lines.").pack(anchor="w",padx=18,pady=5)
        ttk.Button(self.utility_excel,text="Export All Data to Excel (.xlsx)",command=self.export_excel).pack(anchor="w",padx=18,pady=14)
        ttk.Label(self.utility_excel,text="For Google Sheets / Excel Online, upload the exported .xlsx file. New changes in this software will not automatically sync unless a separate online integration is configured.",wraplength=850).pack(anchor="w",padx=18,pady=6)
        ttk.Label(self.utility_backup,text="Automatic backup runs every 5 minutes and updates one file: auto_backup.db. It is also refreshed after saving new records.",font=("Arial",11,"bold"),wraplength=850).pack(anchor="w",padx=18,pady=18)
        self.backup_status=tk.StringVar(value=f"Backup file: {self.auto_backup_path()}")
        ttk.Label(self.utility_backup,textvariable=self.backup_status,wraplength=900).pack(anchor="w",padx=18,pady=5)
        btns=ttk.Frame(self.utility_backup);btns.pack(anchor="w",padx=18,pady=14)
        ttk.Button(btns,text="Backup Now",command=self.manual_auto_backup).pack(side="left",padx=(0,8))
        ttk.Button(btns,text="Restore from auto_backup.db",command=self.restore_auto_backup).pack(side="left",padx=8)
        ttk.Button(btns,text="Restore from Backup File…",command=self.restore_from_file).pack(side="left",padx=8)

    def auto_backup_path(self):
        return os.path.join(APP_DIR, "auto_backup.db")

    def create_auto_backup(self, show_message=False):
        """Refresh a single rolling SQLite backup file without making timestamped copies."""
        target=self.auto_backup_path()
        try:
            self.db.conn.commit()
            dest=sqlite3.connect(target)
            try:
                self.db.conn.backup(dest)
                dest.commit()
            finally:
                dest.close()
            if hasattr(self, "backup_status"):
                self.backup_status.set(f"Last backup: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')} | File: {target}")
            if show_message:
                messagebox.showinfo("Backup complete", f"Updated the single automatic backup file:\n{target}")
            return True
        except Exception as exc:
            if show_message: messagebox.showerror("Backup failed", f"Could not update auto_backup.db.\n\n{exc}")
            return False

    def auto_backup_tick(self):
        try:
            self.create_auto_backup(False)
        finally:
            self.auto_backup_tick_id=self.after(300000, self.auto_backup_tick)

    def manual_auto_backup(self):
        self.create_auto_backup(True)

    def restore_auto_backup(self):
        path=self.auto_backup_path()
        if not os.path.isfile(path):
            messagebox.showwarning("Backup not found", "auto_backup.db does not exist yet. Click Backup Now first.")
            return
        if not messagebox.askyesno("Confirm restore", "Restore data from auto_backup.db? Current database data will be replaced by the saved backup snapshot. For this restore, auto_backup.db itself is the recovery source."):
            return
        self._restore_database_from(path)

    def restore_from_file(self):
        path=filedialog.askopenfilename(title="Choose SQLite backup",filetypes=[("SQLite database","*.db *.sqlite *.sqlite3"),("All files","*.*")])
        if not path:return
        if os.path.abspath(path)==os.path.abspath(DB_FILE):
            messagebox.showwarning("Invalid backup", "Choose a backup file, not the active database file.")
            return
        if not messagebox.askyesno("Confirm restore", "Replace current accounting data with the selected backup? A safety backup will be saved first."):
            return
        if not self.create_auto_backup(False):
            messagebox.showerror("Restore stopped", "Could not create a safety backup of the current database.")
            return
        self._restore_database_from(path)

    def _restore_database_from(self, path):
        src=None
        try:
            src=sqlite3.connect(f"file:{os.path.abspath(path)}?mode=ro", uri=True)
            # Validate that the selected file is a readable SQLite database with the expected tables.
            tables={r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"parties","vouchers","voucher_lines"}.issubset(tables):
                raise ValueError("This file does not look like a compatible accounting database.")
            src.backup(self.db.conn)
            self.db.conn.commit()
            messagebox.showinfo("Restore complete", "Database restored successfully. The screen will refresh now.")
            self.refresh_all()
        except Exception as exc:
            messagebox.showerror("Restore failed", f"Could not restore the selected database.\n\n{exc}")
        finally:
            if src:
                src.close()

    def refresh_all(self):
        parties=self.db.parties();self.party_by_name={p["name"]:p for p in parties}
        names=list(self.party_by_name.keys())
        # Populate party selectors, respecting sale/purchase type where required.
        if hasattr(self,"v_party_combo"):
            vals=[p["name"] for p in parties]
            self.v_party_combo["values"]=vals
            if self.v_party.get() not in vals:self.v_party.set(vals[0] if vals else "")
        if hasattr(self,"r_party_combo"):
            vals=[p["name"] for p in parties if p["party_type"] in ("SALE","BOTH")]
            self.r_party_combo["values"]=vals
            if self.r_party.get() not in vals:self.r_party.set(vals[0] if vals else "")
        for attr in ("tx_party","led_party"):
            # Find the combobox widgets through the parent tab labels.
            frame=self.tabs["tx"] if attr=="tx_party" else self.tabs["ledger"]
            for child in frame.winfo_children():
                for sub in child.winfo_children():
                    if isinstance(sub,ttk.Combobox) and str(sub.cget("textvariable"))==str(getattr(self,attr)):
                        sub["values"]=names
        if hasattr(self,"ptree"):
            for x in self.ptree.get_children():self.ptree.delete(x)
            for p in parties:self.ptree.insert("","end",values=(p["id"],p["name"],p["party_type"],p["credit_days"],p["phone"] or "",p["address"] or "",p["city"] or "",fmt(p["opening_receivable"]),fmt(p["opening_payable"])))
        if hasattr(self,"dtree"):
            for x in self.dtree.get_children():self.dtree.delete(x)
            recv=pay=0
            for p in parties:
                r,pp=self.db.balances(p["id"]);recv+=r;pay+=pp
                self.dtree.insert("","end",values=(p["name"],p["party_type"],p["credit_days"],p["phone"] or "",p["city"] or "",fmt(r),fmt(pp)))
            self.d_vars[0].set(str(len(parties)));self.d_vars[1].set(fmt(recv));self.d_vars[2].set(fmt(pay))
        if hasattr(self,"txtree"):
            for x in self.txtree.get_children():self.txtree.delete(x)
            for r in self.db.conn.execute("SELECT t.*,p.name party FROM transactions t JOIN parties p ON p.id=t.party_id ORDER BY t.tx_date DESC,t.id DESC"):
                self.txtree.insert("","end",values=(r["tx_no"] or "",show_date(r["tx_date"]),r["party"],r["tx_type"],fmt(r["amount"]),r["mode"] or "",r["reference"] or "",r["remarks"] or ""))
        if hasattr(self,"allv_tree"):
            for x in self.allv_tree.get_children():self.allv_tree.delete(x)
            for v in self.db.conn.execute("SELECT v.*,p.name party FROM vouchers v JOIN parties p ON p.id=v.party_id ORDER BY v.voucher_date DESC,v.id DESC"):
                self.allv_tree.insert("","end",values=(show_date(v["voucher_date"]),v["kind"],v["voucher_no"],v["party"],fmt(v["total"])))
        if hasattr(self,"return_tree"):
            for x in self.return_tree.get_children():self.return_tree.delete(x)
            for r in self.db.conn.execute("SELECT r.*,p.name party FROM return_notes r JOIN parties p ON p.id=r.party_id ORDER BY r.return_date DESC,r.id DESC"):
                self.return_tree.insert("","end",values=(r["id"],show_date(r["return_date"]),r["return_no"],r["party"],fmt(r["total"]),r["narration"] or ""))
        if hasattr(self,"tx_party_combo"):
            self.tx_party_combo["values"]=names
            if self.tx_party.get() not in names:self.tx_party.set(names[0] if names else "")
            self.tx_party_changed()
        if hasattr(self,"v_kind"):self.v_kind_changed()
        if hasattr(self,"r_no") and not self.r_no.get().strip():self.r_no.set(self.db.next_return_no())
        if hasattr(self,"led_party") and self.led_party.get():self.show_ledger()

    def export_excel(self):
        if not install_library("openpyxl", "openpyxl>=3.1"): return
        from openpyxl import Workbook
        dest=filedialog.asksaveasfilename(title="Export all data",defaultextension=".xlsx",filetypes=[("Excel workbook","*.xlsx")],initialfile="kacha_hisab_export.xlsx")
        if not dest:return
        wb=Workbook();ws=wb.active;ws.title="Party Master"
        datasets=[
            ("Party Master","SELECT id,name,party_type,credit_days,phone,address,city,opening_receivable,opening_payable,created_at FROM parties"),
            ("Invoices","SELECT v.id,v.voucher_no,v.kind,v.voucher_date,v.due_days,v.due_date,p.name party,v.gross,v.discount,v.round_off,v.total,v.narration FROM vouchers v JOIN parties p ON p.id=v.party_id"),
            ("Invoice Lines","SELECT v.voucher_no,v.kind,l.sr_no,l.description,l.qty,l.rate,l.discount,l.amount,l.net_amount FROM voucher_lines l JOIN vouchers v ON v.id=l.voucher_id"),
            ("Payments Receipts","SELECT t.tx_no voucher_no,t.id,t.tx_date,p.name party,t.tx_type,t.amount,t.mode,t.reference,t.remarks FROM transactions t JOIN parties p ON p.id=t.party_id"),
            ("Return Notes","SELECT r.id,r.return_no,r.return_date,p.name party,r.narration,r.gross,r.discount,r.total FROM return_notes r JOIN parties p ON p.id=r.party_id"),
            ("Return Lines","SELECT r.return_no,l.sr_no,l.description,l.return_piece,l.qty,l.amount,l.discount,l.total_amount FROM return_lines l JOIN return_notes r ON r.id=l.return_id")]
        for index,(title,sql) in enumerate(datasets):
            sheet=ws if index==0 else wb.create_sheet(title)
            cur=self.db.conn.execute(sql); headers=[d[0] for d in cur.description]
            sheet.append(headers)
            for row in cur.fetchall():sheet.append([row[h] for h in headers])
            sheet.freeze_panes="A2";sheet.auto_filter.ref=sheet.dimensions
            for col in sheet.columns:
                letter=col[0].column_letter; maxlen=max([len(str(cell.value or "")) for cell in col[:150]] or [10])
                sheet.column_dimensions[letter].width=min(max(maxlen+2,12),36)
        try:
            wb.save(dest)
            messagebox.showinfo("Export complete",f"Excel file saved:\n{dest}")
            try:
                if sys.platform.startswith("win"):os.startfile(dest)
            except Exception:pass
        except Exception as exc:
            messagebox.showerror("Excel export failed",f"Could not save the Excel file. Close it if it is open, choose a writable folder, and try again.\n\nDetails: {exc}")

    def pdf_canvas(self,path):
        libs=pdf_lib()
        if not libs:return None
        A4,colors,mm,canvas,stringWidth=libs
        return A4,colors,mm,canvas,stringWidth,canvas.Canvas(path,pagesize=A4)
    def choose_pdf(self,initial):
        return filedialog.asksaveasfilename(title="Save PDF",defaultextension=".pdf",filetypes=[("PDF files","*.pdf")],initialfile=initial)
    def export_invoice_pdf(self,vid):
        libs=pdf_lib()
        if not libs:return
        A4,colors,mm,canvas,stringWidth=libs
        v=self.db.conn.execute("SELECT v.*,p.name party,p.phone,p.address,p.city FROM vouchers v JOIN parties p ON p.id=v.party_id WHERE v.id=?",(vid,)).fetchone()
        if not v:return
        path=self.choose_pdf(f"{v['voucher_no']}.pdf")
        if not path:return
        c=canvas.Canvas(path,pagesize=A4);w,h=A4
        left=15*mm; right=w-15*mm; usable=right-left
        kind=str(v["kind"] or "SALE").upper()
        invoice_title="SALE INVOICE" if kind=="SALE" else "PURCHASE INVOICE"
        def txt(px,py,value,size=9,bold=False,align="left"):
            c.setFont("Helvetica-Bold" if bold else "Helvetica",size)
            value=str(value or "")
            if align=="right": c.drawRightString(px,py,value)
            elif align=="center": c.drawCentredString(px,py,value)
            else: c.drawString(px,py,value)
        def wrap(value,font,size,max_width):
            words=str(value or "").split(); lines=[]; line=""
            for word in words:
                test=(line+" "+word).strip()
                if stringWidth(test,font,size)<=max_width: line=test
                else:
                    if line: lines.append(line)
                    line=word
            if line: lines.append(line)
            return lines or [""]
        def header(first=False):
            yy=h-17*mm
            txt(w/2,yy,"BHAVIK DESK (HISAB)",18,True,"center"); yy-=6*mm
            txt(w/2,yy,"Phone: 9537510757  |  9099444455",9,False,"center"); yy-=8*mm
            c.setStrokeColor(colors.HexColor("#555555"));c.setLineWidth(0.8);c.line(left,yy,right,yy);yy-=8*mm
            txt(w/2,yy,invoice_title,12,True,"center");yy-=10*mm
            # Two aligned blocks: party details left, invoice details right.
            txt(left,yy,"PARTY DETAILS",8,True)
            txt(right,yy,"INVOICE DETAILS",8,True,"right");yy-=6*mm
            txt(left,yy,v["party"],10,True)
            txt(right,yy,f"Invoice No.: {v['voucher_no']}",9,True,"right");yy-=5*mm
            addr=" | ".join([str(z) for z in (v["address"],v["city"]) if z])
            txt(left,yy,addr,8)
            txt(right,yy,f"Date: {show_date(v['voucher_date'])}",8,False,"right");yy-=5*mm
            txt(left,yy,f"Phone: {v['phone'] or ''}",8)
            txt(right,yy,f"Due Date: {show_date(v['due_date'])}",8,False,"right");yy-=5*mm
            txt(right,yy,f"Credit Days: {v['due_days']}",8,False,"right");yy-=8*mm
            return yy
        y=header(True)
        # Fixed-width A4 columns sum to the printable width. All cell values are aligned under headers.
        widths=[9,70,14,18,15,24,30]
        scale=usable/sum(widths); widths=[z*scale for z in widths]
        xs=[left]
        for cw in widths: xs.append(xs[-1]+cw)
        headers=["Sr.","Description / Piece Details","Qty","Rate","Disc %","Amount","Net Amount"]
        row_h=8*mm
        def draw_table_header(yy):
            c.setFillColor(colors.HexColor("#D9D9D9"));c.rect(left,yy-row_h+2*mm,usable,row_h,fill=1,stroke=0)
            c.setFillColor(colors.black);c.setStrokeColor(colors.HexColor("#B7B7B7"));c.setLineWidth(0.35)
            for i,head in enumerate(headers):
                if i in (2,3,4,5,6): txt(xs[i+1]-2*mm,yy-3*mm,head,7,True,"right")
                else: txt(xs[i]+1.5*mm,yy-3*mm,head,7,True)
            c.line(left,yy-row_h+2*mm,right,yy-row_h+2*mm)
            return yy-row_h
        y=draw_table_header(y)
        lines=self.db.conn.execute("SELECT * FROM voucher_lines WHERE voucher_id=? ORDER BY sr_no",(vid,)).fetchall()
        for line in lines:
            desc_lines=wrap(line["description"],"Helvetica",7,widths[1]-3*mm)
            rh=max(7*mm,len(desc_lines)*3.5*mm+3*mm)
            if y-rh<48*mm:
                c.showPage();y=header();y=draw_table_header(y)
            c.setStrokeColor(colors.HexColor("#C8C8C8"));c.setLineWidth(0.35);c.line(left,y-rh,right,y-rh)
            base=y-4*mm
            txt(xs[0]+1.5*mm,base,line["sr_no"],7)
            for idx,desc_line in enumerate(desc_lines): txt(xs[1]+1.5*mm,base-idx*3.5*mm,desc_line,7)
            values=[line["qty"],f"{line['rate']:.2f}",f"{line['discount']:.2f}",f"{line['amount']:.2f}",f"{line['net_amount']:.2f}"]
            for j,val in enumerate(values,start=2): txt(xs[j+1]-2*mm,base,val,7,False,"right")
            y-=rh
        y-=5*mm
        if y<40*mm:c.showPage();y=h-25*mm
        c.setStrokeColor(colors.HexColor("#777777"));c.line(left,y,right,y);y-=8*mm
        # Totals are intentionally split: details left, grand total right.
        txt(left,y,f"Gross Amount: Rs. {v['gross']:.2f}",9)
        txt(left,y-6*mm,f"Discount Amount: Rs. {v['discount']:.2f}",9)
        txt(left,y-12*mm,f"Round Off: Rs. {v['round_off']:.2f}",9)
        c.setFillColor(colors.HexColor("#F0F0F0"));c.roundRect(w-78*mm,y-15*mm,63*mm,20*mm,2*mm,fill=1,stroke=0);c.setFillColor(colors.black)
        txt(right,y-3*mm,f"TOTAL: Rs. {v['total']:.2f}",12,True,"right")
        y-=25*mm
        txt(left,y,"Narration:",9,True);y-=5*mm
        narration=(v["narration"] or v["notes"] or "")
        for line_text in narration.splitlines() or [""]:
            for wrapped in wrap(line_text,"Helvetica",8,usable):
                if y<22*mm:c.showPage();y=h-20*mm
                txt(left,y,wrapped,8);y-=4.5*mm
        txt(right,15*mm,"Authorized Signature: __________________",8,False,"right")
        c.save()
        messagebox.showinfo("PDF saved",f"Invoice PDF saved:\n{path}")
        try:
            if sys.platform.startswith("win"):os.startfile(path)
        except Exception:pass
    def export_return_pdf(self,rid):
        libs=pdf_lib()
        if not libs:return
        A4,colors,mm,canvas,stringWidth=libs
        r=self.db.conn.execute("SELECT r.*,p.name party,p.phone,p.address,p.city FROM return_notes r JOIN parties p ON p.id=r.party_id WHERE r.id=?",(rid,)).fetchone()
        if not r:return
        path=self.choose_pdf(f"{r['return_no']}.pdf")
        if not path:return
        c=canvas.Canvas(path,pagesize=A4);w,h=A4
        left=15*mm;right=w-15*mm;usable=right-left
        def txt(px,py,value,size=9,bold=False,align="left"):
            c.setFont("Helvetica-Bold" if bold else "Helvetica",size);value=str(value or "")
            if align=="right":c.drawRightString(px,py,value)
            elif align=="center":c.drawCentredString(px,py,value)
            else:c.drawString(px,py,value)
        def wrap(value,font,size,max_width):
            words=str(value or "").split();lines=[];line=""
            for word in words:
                test=(line+" "+word).strip()
                if stringWidth(test,font,size)<=max_width:line=test
                else:
                    if line:lines.append(line)
                    line=word
            if line:lines.append(line)
            return lines or [""]
        def header():
            yy=h-17*mm
            txt(w/2,yy,"BHAVIK DESK (HISAB)",18,True,"center");yy-=6*mm
            txt(w/2,yy,"Phone: 9537510757  |  9099444455",9,False,"center");yy-=8*mm
            c.setStrokeColor(colors.HexColor("#555555"));c.setLineWidth(0.8);c.line(left,yy,right,yy);yy-=8*mm
            txt(w/2,yy,"RETURN NOTE",12,True,"center");yy-=10*mm
            txt(left,yy,"PARTY DETAILS",8,True);txt(right,yy,"RETURN DETAILS",8,True,"right");yy-=6*mm
            txt(left,yy,r["party"],10,True);txt(right,yy,f"Return Note No.: {r['return_no']}",9,True,"right");yy-=5*mm
            addr=" | ".join([str(z) for z in (r["address"],r["city"]) if z])
            txt(left,yy,addr,8);txt(right,yy,f"Date: {show_date(r['return_date'])}",8,False,"right");yy-=5*mm
            txt(left,yy,f"Phone: {r['phone'] or ''}",8);yy-=8*mm
            return yy
        y=header()
        widths=[8,48,38,14,23,17,27];scale=usable/sum(widths);widths=[z*scale for z in widths]
        xs=[left]
        for cw in widths:xs.append(xs[-1]+cw)
        headers=["Sr.","Description","Return Piece","Qty","Amount","Discount %","Total Amount"]
        row_h=8*mm
        def draw_table_header(yy):
            c.setFillColor(colors.HexColor("#D9D9D9"));c.rect(left,yy-row_h+2*mm,usable,row_h,fill=1,stroke=0)
            c.setFillColor(colors.black);c.setStrokeColor(colors.HexColor("#B7B7B7"));c.setLineWidth(0.35)
            for i,head in enumerate(headers):
                if i>=3:txt(xs[i+1]-2*mm,yy-3*mm,head,7,True,"right")
                else:txt(xs[i]+1.5*mm,yy-3*mm,head,7,True)
            c.line(left,yy-row_h+2*mm,right,yy-row_h+2*mm)
            return yy-row_h
        y=draw_table_header(y)
        lines=self.db.conn.execute("SELECT * FROM return_lines WHERE return_id=? ORDER BY sr_no",(rid,)).fetchall()
        for line in lines:
            desc_lines=wrap(line["description"],"Helvetica",7,widths[1]-3*mm)
            rh=max(7*mm,len(desc_lines)*3.5*mm+3*mm)
            if y-rh<48*mm:
                c.showPage();y=header();y=draw_table_header(y)
            c.setStrokeColor(colors.HexColor("#C8C8C8"));c.setLineWidth(0.35);c.line(left,y-rh,right,y-rh)
            piece_lines=wrap(line["return_piece"] if "return_piece" in line.keys() else "","Helvetica",7,widths[2]-3*mm)
            rh=max(rh,len(piece_lines)*3.5*mm+3*mm)
            base=y-4*mm;txt(xs[0]+1.5*mm,base,line["sr_no"],7)
            for idx,desc_line in enumerate(desc_lines):txt(xs[1]+1.5*mm,base-idx*3.5*mm,desc_line,7)
            for idx,piece_line in enumerate(piece_lines):txt(xs[2]+1.5*mm,base-idx*3.5*mm,piece_line,7)
            vals=[line["qty"],f"{line['amount']:.2f}",f"{line['discount']:.2f}",f"{line['total_amount']:.2f}"]
            for j,val in enumerate(vals,start=3):txt(xs[j+1]-2*mm,base,val,7,False,"right")
            y-=rh
        y-=5*mm
        if y<40*mm:c.showPage();y=h-25*mm
        c.setStrokeColor(colors.HexColor("#777777"));c.line(left,y,right,y);y-=8*mm
        txt(left,y,f"Gross Amount: Rs. {r['gross']:.2f}",9)
        txt(left,y-6*mm,f"Discount Amount: Rs. {r['discount']:.2f}",9)
        c.setFillColor(colors.HexColor("#F0F0F0"));c.roundRect(w-78*mm,y-9*mm,63*mm,18*mm,2*mm,fill=1,stroke=0);c.setFillColor(colors.black)
        txt(right,y-3*mm,f"RETURN TOTAL: Rs. {r['total']:.2f}",11,True,"right")
        y-=20*mm;txt(left,y,"Narration:",9,True);y-=5*mm
        for line_text in wrap(r["narration"] or "","Helvetica",8,usable):
            if y<22*mm:c.showPage();y=h-20*mm
            txt(left,y,line_text,8);y-=4.5*mm
        txt(right,15*mm,"Authorized Signature: __________________",8,False,"right")
        c.save();messagebox.showinfo("PDF saved",f"Return Note PDF saved:\n{path}")
        try:
            if sys.platform.startswith("win"):os.startfile(path)
        except Exception:pass
    def export_ledger_pdf(self):
        p=self.party_by_name.get(self.led_party.get())
        if not p:messagebox.showerror("Select party","Select a party first.");return
        libs=pdf_lib()
        if not libs:return
        A4,colors,mm,canvas,stringWidth=libs
        path=self.choose_pdf(f"{p['name']}_ledger.pdf")
        if not path:return
        c=canvas.Canvas(path,pagesize=A4);w,h=A4;x=12*mm;y=h-15*mm
        c.setFont("Helvetica-Bold",15);c.drawString(x,y,"KACHA HISAB - PARTY LEDGER");y-=9*mm
        c.setFont("Helvetica",9);c.drawString(x,y,f"Party: {p['name']} | Phone: {p['phone'] or ''} | City: {p['city'] or ''}");y-=8*mm
        rows=self.ledger_rows(p["id"]);balance=0
        headers=[("Date",x),("Type",x+24*mm),("Ref.",x+55*mm),("Debit",x+92*mm),("Credit",x+120*mm),("Balance",x+148*mm)]
        def drawhead():
            nonlocal y
            c.setFillColor(colors.lightgrey);c.rect(x,y-2*mm,w-24*mm,7*mm,fill=1,stroke=0);c.setFillColor(colors.black)
            c.setFont("Helvetica-Bold",7)
            for label,xx in headers:c.drawString(xx,y,label)
            y-=8*mm
        drawhead()
        for date,typ,ref,debit,credit,details in rows:
            balance+=debit-credit
            if y<25*mm:c.showPage();y=h-15*mm;drawhead()
            c.setFont("Helvetica",7)
            c.drawString(x,y,show_date(date));c.drawString(x+24*mm,y,str(typ)[:18]);c.drawString(x+55*mm,y,str(ref)[:23])
            c.drawRightString(x+112*mm,y,f"{debit:.2f}");c.drawRightString(x+140*mm,y,f"{credit:.2f}");c.drawRightString(x+178*mm,y,f"{balance:.2f}")
            y-=5*mm
            if details:
                c.setFont("Helvetica-Oblique",6);c.drawString(x+24*mm,y,str(details)[:120]);y-=4*mm
        recv,pay=self.db.balances(p["id"]);y-=5*mm;c.setFont("Helvetica-Bold",10)
        c.drawString(x,y,f"Receivable: Rs. {recv:.2f}    Payable: Rs. {pay:.2f}")
        c.save();messagebox.showinfo("PDF saved",f"Ledger PDF saved:\n{path}")
        try:
            if sys.platform.startswith("win"):os.startfile(path)
        except Exception:pass

if __name__=="__main__":
    App().mainloop()
