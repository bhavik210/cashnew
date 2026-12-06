# Kacha Hisab - Streamlit Cloud entry point
# This is a browser-based Streamlit application. It must never import tkinter.
import streamlit as st

try:
    import os, sqlite3, tempfile, shutil, io, csv
    from datetime import datetime, date, timedelta
    from decimal import Decimal, ROUND_HALF_UP
    import pandas as pd
    import streamlit as st

    st.set_page_config(page_title="Kacha Hisab", page_icon="📒", layout="wide")

    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    DEFAULT_DB = os.path.join(APP_DIR, "kacha_hisab.db")
    DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

    def money(v):
        try: return Decimal(str(v or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except Exception: return Decimal("0.00")
    def rs(v): return f"₹{money(v):,.2f}"
    def iso_date(v):
        if isinstance(v, date): return v.strftime("%Y-%m-%d")
        s=str(v or "").strip()
        for fmt in ("%Y-%m-%d","%d-%m-%Y","%d-%m-%y","%d/%m/%Y","%d/%m/%y"):
            try: return datetime.strptime(s,fmt).strftime("%Y-%m-%d")
            except ValueError: pass
        raise ValueError("Date must be DD-MM-YYYY.")
    def display_date(v):
        try: return datetime.strptime(str(v),"%Y-%m-%d").strftime("%d-%m-%Y")
        except Exception: return str(v or "")

    # SQLAlchemy is used only when DATABASE_URL is configured. SQLite remains useful for local testing.
    if DATABASE_URL:
        from sqlalchemy import create_engine, text
        IS_PG = DATABASE_URL.startswith(("postgres://","postgresql://"))
        normalized_url = DATABASE_URL
        if normalized_url.startswith("postgres://"):
            normalized_url = normalized_url.replace("postgres://", "postgresql+psycopg://", 1)
        elif normalized_url.startswith("postgresql://") and "+" not in normalized_url.split(":", 1)[0]:
            normalized_url = normalized_url.replace("postgresql://", "postgresql+psycopg://", 1)
        engine = create_engine(normalized_url, pool_pre_ping=True, future=True)
    else:
        engine = None
        IS_PG = False

    class DB:
        def __init__(self):
            if IS_PG:
                self.init_pg()
            else:
                self.init_sqlite()
        def init_sqlite(self):
            con=sqlite3.connect(DEFAULT_DB, check_same_thread=False)
            con.execute("PRAGMA foreign_keys=ON")
            con.executescript(SCHEMA_SQLITE)
            con.commit(); con.close()
            self.path=DEFAULT_DB
        def init_pg(self):
            with engine.begin() as c:
                for stmt in SCHEMA_PG.split(";"):
                    if stmt.strip(): c.execute(text(stmt))
                # compatible migrations for older database versions
                migrations=[
                 "ALTER TABLE parties ADD COLUMN IF NOT EXISTS party_type TEXT NOT NULL DEFAULT 'SALE'",
                 "ALTER TABLE parties ADD COLUMN IF NOT EXISTS credit_days INTEGER NOT NULL DEFAULT 0",
                 "ALTER TABLE vouchers ADD COLUMN IF NOT EXISTS narration TEXT DEFAULT ''",
                 "ALTER TABLE return_lines ADD COLUMN IF NOT EXISTS return_piece TEXT DEFAULT ''",
                 "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS tx_no TEXT"]
                for q in migrations: c.execute(text(q))
        def rows(self, sql, params=()):
            if IS_PG:
                q=sql
                vals={}
                for i,v in enumerate(params):
                    key=f"p{i}"; q=q.replace("?",f":{key}",1); vals[key]=v
                with engine.connect() as c:
                    return [dict(x) for x in c.execute(text(q),vals).mappings().all()]
            con=sqlite3.connect(DEFAULT_DB); con.row_factory=sqlite3.Row
            cur=con.execute(sql,params); out=[dict(x) for x in cur.fetchall()]; con.close(); return out
        def run(self, sql, params=()):
            if IS_PG:
                q=sql; vals={}
                for i,v in enumerate(params):
                    key=f"p{i}"; q=q.replace("?",f":{key}",1); vals[key]=v
                with engine.begin() as c: c.execute(text(q),vals)
            else:
                con=sqlite3.connect(DEFAULT_DB); con.execute("PRAGMA foreign_keys=ON")
                con.execute(sql,params); con.commit(); con.close()
        def insert(self, sql, params=()):
            if IS_PG:
                q=sql.rstrip().rstrip(";")+" RETURNING id"; vals={}
                for i,v in enumerate(params):
                    key=f"p{i}"; q=q.replace("?",f":{key}",1); vals[key]=v
                with engine.begin() as c: return c.execute(text(q),vals).scalar_one()
            con=sqlite3.connect(DEFAULT_DB); con.execute("PRAGMA foreign_keys=ON")
            cur=con.execute(sql,params); con.commit(); n=cur.lastrowid; con.close(); return n
        def parties(self): return self.rows("SELECT * FROM parties ORDER BY name COLLATE NOCASE") if not IS_PG else self.rows("SELECT * FROM parties ORDER BY LOWER(name)")
        def party(self,pid): return self.rows("SELECT * FROM parties WHERE id=?",(pid,))[0]
        def balance(self,pid):
            p=self.party(pid); recv=float(p.get("opening_receivable") or 0); pay=float(p.get("opening_payable") or 0)
            for r in self.rows("SELECT kind,total FROM vouchers WHERE party_id=?",(pid,)):
                if r["kind"]=="SALE": recv+=float(r["total"] or 0)
                else: pay+=float(r["total"] or 0)
            for r in self.rows("SELECT tx_type,amount FROM transactions WHERE party_id=?",(pid,)):
                if r["tx_type"]=="RECEIPT": recv-=float(r["amount"] or 0)
                elif r["tx_type"]=="PAYMENT": pay-=float(r["amount"] or 0)
            for r in self.rows("SELECT total FROM return_notes WHERE party_id=?",(pid,)): recv-=float(r["total"] or 0)
            return recv,pay
        def next_sale(self):
            vals=self.rows("SELECT voucher_no FROM vouchers WHERE kind='SALE'")
            nums=[int(''.join(filter(str.isdigit,x["voucher_no"] or "")) or 0) for x in vals]
            return f"SALE-{max(nums or [0])+1:04d}"
        def next_tx(self):
            vals=self.rows("SELECT tx_no FROM transactions")
            nums=[int(x["tx_no"]) for x in vals if str(x.get("tx_no") or "").isdigit()]
            return str(max(nums or [0])+1)
        def next_return(self):
            vals=self.rows("SELECT return_no FROM return_notes")
            nums=[int(''.join(filter(str.isdigit,x["return_no"] or "")) or 0) for x in vals]
            return f"RETURN-{max(nums or [0])+1:02d}"

    SCHEMA_SQLITE = """
    CREATE TABLE IF NOT EXISTS parties(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL UNIQUE,phone TEXT,address TEXT,city TEXT,opening_receivable REAL DEFAULT 0,opening_payable REAL DEFAULT 0,created_at TEXT DEFAULT CURRENT_TIMESTAMP,party_type TEXT NOT NULL DEFAULT 'SALE',credit_days INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS vouchers(id INTEGER PRIMARY KEY AUTOINCREMENT,voucher_no TEXT NOT NULL,voucher_date TEXT NOT NULL,due_days INTEGER DEFAULT 0,due_date TEXT,party_id INTEGER NOT NULL,kind TEXT NOT NULL DEFAULT 'SALE',notes TEXT,gross REAL DEFAULT 0,discount REAL DEFAULT 0,net REAL DEFAULT 0,round_off REAL DEFAULT 0,total REAL DEFAULT 0,created_at TEXT DEFAULT CURRENT_TIMESTAMP,narration TEXT DEFAULT '',FOREIGN KEY(party_id) REFERENCES parties(id));
    CREATE TABLE IF NOT EXISTS voucher_lines(id INTEGER PRIMARY KEY AUTOINCREMENT,voucher_id INTEGER NOT NULL,sr_no INTEGER NOT NULL,description TEXT,qty REAL DEFAULT 0,rate REAL DEFAULT 0,discount REAL DEFAULT 0,amount REAL DEFAULT 0,net_amount REAL DEFAULT 0,FOREIGN KEY(voucher_id) REFERENCES vouchers(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS transactions(id INTEGER PRIMARY KEY AUTOINCREMENT,tx_date TEXT NOT NULL,party_id INTEGER NOT NULL,tx_type TEXT NOT NULL,amount REAL NOT NULL,mode TEXT,reference TEXT,remarks TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,tx_no TEXT,FOREIGN KEY(party_id) REFERENCES parties(id));
    CREATE TABLE IF NOT EXISTS return_notes(id INTEGER PRIMARY KEY AUTOINCREMENT,return_no TEXT NOT NULL UNIQUE,return_date TEXT NOT NULL,party_id INTEGER NOT NULL,narration TEXT,gross REAL DEFAULT 0,discount REAL DEFAULT 0,total REAL DEFAULT 0,created_at TEXT DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(party_id) REFERENCES parties(id));
    CREATE TABLE IF NOT EXISTS return_lines(id INTEGER PRIMARY KEY AUTOINCREMENT,return_id INTEGER NOT NULL,sr_no INTEGER NOT NULL,description TEXT,qty REAL DEFAULT 0,discount REAL DEFAULT 0,amount REAL DEFAULT 0,total_amount REAL DEFAULT 0,return_piece TEXT DEFAULT '',FOREIGN KEY(return_id) REFERENCES return_notes(id) ON DELETE CASCADE);
    """
    SCHEMA_PG = """
    CREATE TABLE IF NOT EXISTS parties(id SERIAL PRIMARY KEY,name TEXT NOT NULL UNIQUE,phone TEXT,address TEXT,city TEXT,opening_receivable DOUBLE PRECISION DEFAULT 0,opening_payable DOUBLE PRECISION DEFAULT 0,created_at TEXT DEFAULT CURRENT_TIMESTAMP,party_type TEXT NOT NULL DEFAULT 'SALE',credit_days INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS vouchers(id SERIAL PRIMARY KEY,voucher_no TEXT NOT NULL,voucher_date TEXT NOT NULL,due_days INTEGER DEFAULT 0,due_date TEXT,party_id INTEGER NOT NULL REFERENCES parties(id),kind TEXT NOT NULL DEFAULT 'SALE',notes TEXT,gross DOUBLE PRECISION DEFAULT 0,discount DOUBLE PRECISION DEFAULT 0,net DOUBLE PRECISION DEFAULT 0,round_off DOUBLE PRECISION DEFAULT 0,total DOUBLE PRECISION DEFAULT 0,created_at TEXT DEFAULT CURRENT_TIMESTAMP,narration TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS voucher_lines(id SERIAL PRIMARY KEY,voucher_id INTEGER NOT NULL REFERENCES vouchers(id) ON DELETE CASCADE,sr_no INTEGER NOT NULL,description TEXT,qty DOUBLE PRECISION DEFAULT 0,rate DOUBLE PRECISION DEFAULT 0,discount DOUBLE PRECISION DEFAULT 0,amount DOUBLE PRECISION DEFAULT 0,net_amount DOUBLE PRECISION DEFAULT 0);
    CREATE TABLE IF NOT EXISTS transactions(id SERIAL PRIMARY KEY,tx_date TEXT NOT NULL,party_id INTEGER NOT NULL REFERENCES parties(id),tx_type TEXT NOT NULL,amount DOUBLE PRECISION NOT NULL,mode TEXT,reference TEXT,remarks TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,tx_no TEXT);
    CREATE TABLE IF NOT EXISTS return_notes(id SERIAL PRIMARY KEY,return_no TEXT NOT NULL UNIQUE,return_date TEXT NOT NULL,party_id INTEGER NOT NULL REFERENCES parties(id),narration TEXT,gross DOUBLE PRECISION DEFAULT 0,discount DOUBLE PRECISION DEFAULT 0,total DOUBLE PRECISION DEFAULT 0,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS return_lines(id SERIAL PRIMARY KEY,return_id INTEGER NOT NULL REFERENCES return_notes(id) ON DELETE CASCADE,sr_no INTEGER NOT NULL,description TEXT,qty DOUBLE PRECISION DEFAULT 0,discount DOUBLE PRECISION DEFAULT 0,amount DOUBLE PRECISION DEFAULT 0,total_amount DOUBLE PRECISION DEFAULT 0,return_piece TEXT DEFAULT '');
    """

    @st.cache_resource
    def get_db(): return DB()
    db=get_db()

    def party_options():
        ps=db.parties()
        return ps, {f'{p["name"]} (#{p["id"]})':p["id"] for p in ps}
    def date_input(label,key):
        return st.date_input(label,value=date.today(),key=key).strftime("%Y-%m-%d")
    def df_show(rows):
        if rows: st.dataframe(pd.DataFrame(rows),use_container_width=True,hide_index=True)
        else: st.info("No records found.")

    st.title("📒 KACHA HISAB")
    st.caption("Party Accounting • Sale / Purchase • Return Note • Payments & Receipts • Ledger • Reports")
    if IS_PG: st.success("Connected to PostgreSQL. Data is stored in your configured database.")
    else: st.warning("SQLite mode: suitable for local testing. Streamlit Community Cloud local files can reset on redeploy/restart. Configure PostgreSQL DATABASE_URL for permanent live data.")

    pages=["Dashboard","Party Master","Sale / Purchase Invoice","Return Note","Payments & Receipts","Party Ledger","Invoice Reports","Utilities"]
    page=st.sidebar.radio("MAIN MENU",pages)
    parties, pmap=party_options()

    if page=="Dashboard":
        st.subheader("Business Overview")
        total_recv=total_pay=0
        rows=[]
        for p in parties:
            r,pay=db.balance(p["id"]); total_recv+=r; total_pay+=pay
            rows.append({"Party":p["name"],"Type":p.get("party_type","SALE"),"Credit Days":p.get("credit_days",0),"Phone":p.get("phone",""),"City":p.get("city",""),"Receivable":rs(r),"Payable":rs(pay)})
        a,b,c=st.columns(3); a.metric("Total Parties",len(parties)); b.metric("Total Receivable",rs(total_recv)); c.metric("Total Payable",rs(total_pay))
        st.subheader("Party-wise Outstanding"); df_show(rows)

    elif page=="Party Master":
        st.subheader("Party Master")
        with st.form("party_form",clear_on_submit=True):
            name=st.text_input("Party Name *"); phone=st.text_input("Phone"); address=st.text_area("Address"); city=st.text_input("City")
            c1,c2=st.columns(2); ptype=c1.selectbox("Party Type",["SALE","PURCHASE"]); credit=c2.number_input("Credit Days",0,3650,0)
            c3,c4=st.columns(2); opening_recv=c3.number_input("Opening Receivable ₹",min_value=0.0,step=100.0); opening_pay=c4.number_input("Opening Payable ₹",min_value=0.0,step=100.0)
            save=st.form_submit_button("Save Party",type="primary")
        if save:
            if not name.strip(): st.error("Party name is required.")
            else:
                try:
                    db.insert("INSERT INTO parties(name,phone,address,city,opening_receivable,opening_payable,party_type,credit_days) VALUES(?,?,?,?,?,?,?,?)",(name.strip(),phone.strip(),address.strip(),city.strip(),opening_recv,opening_pay,ptype,credit))
                    st.success("Party saved."); st.rerun()
                except Exception as e: st.error(f"Could not save party. Party name may already exist. Details: {e}")
        if parties:
            chosen=st.selectbox("Select party to edit",["—"]+[f'{p["name"]} (#{p["id"]})' for p in parties],key="party_edit_pick")
            if chosen!="—":
                p=db.party(pmap[chosen])
                with st.form("edit_party"):
                    en=st.text_input("Party Name",p["name"]); eph=st.text_input("Phone",p.get("phone") or ""); ea=st.text_area("Address",p.get("address") or ""); ec=st.text_input("City",p.get("city") or "")
                    x,y=st.columns(2); et=x.selectbox("Party Type",["SALE","PURCHASE"],index=0 if p.get("party_type","SALE")=="SALE" else 1); ed=y.number_input("Credit Days",0,3650,int(p.get("credit_days") or 0))
                    x,y=st.columns(2); er=x.number_input("Opening Receivable ₹",min_value=0.0,value=float(p.get("opening_receivable") or 0)); ep=y.number_input("Opening Payable ₹",min_value=0.0,value=float(p.get("opening_payable") or 0))
                    upd=st.form_submit_button("Update Party")
                if upd:
                    try:
                        db.run("UPDATE parties SET name=?,phone=?,address=?,city=?,party_type=?,credit_days=?,opening_receivable=?,opening_payable=? WHERE id=?",(en.strip(),eph,ea,ec,et,ed,er,ep,p["id"]))
                        st.success("Party updated."); st.rerun()
                    except Exception as e: st.error(str(e))
        st.divider(); st.subheader("All Parties")
        df_show(parties)

    elif page=="Sale / Purchase Invoice":
        st.subheader("Sale / Purchase Invoice")
        if not parties: st.warning("First add a party in Party Master.")
        else:
            kind=st.selectbox("Invoice Type",["SALE","PURCHASE"])
            voucher_no=st.text_input("Invoice Number",value=db.next_sale() if kind=="SALE" else "")
            psel=st.selectbox("Party",list(pmap.keys()))
            invdate=st.date_input("Invoice Date",date.today(),key="invdate").strftime("%Y-%m-%d")
            credit=int(db.party(pmap[psel]).get("credit_days") or 0)
            due_days=st.number_input("Due Days",0,3650,credit)
            due_date=(datetime.strptime(invdate,"%Y-%m-%d")+timedelta(days=int(due_days))).strftime("%Y-%m-%d")
            st.caption(f"Due Date: {display_date(due_date)}")
            narration=st.text_input("Narration / Notes")
            st.markdown("**Invoice Items**")
            default=pd.DataFrame([{"Description":"","Qty":1.0,"Rate":0.0,"Discount %":0.0}])
            edited=st.data_editor(default,num_rows="dynamic",use_container_width=True,key="invoice_items",column_config={"Qty":st.column_config.NumberColumn(min_value=0.0),"Rate":st.column_config.NumberColumn(min_value=0.0),"Discount %":st.column_config.NumberColumn(min_value=0.0,max_value=100.0)})
            gross=discount=net=0.0; lines=[]
            for i,row in edited.iterrows():
                qty=float(row.get("Qty") or 0); rate=float(row.get("Rate") or 0); disc=float(row.get("Discount %") or 0)
                amount=qty*rate; d=amount*disc/100; n=amount-d
                gross+=amount; discount+=d; net+=n
                if str(row.get("Description") or "").strip() or qty or rate: lines.append((str(row.get("Description") or ""),qty,rate,disc,amount,n))
            roundoff=st.number_input("Round Off (+/-)",value=0.0,step=0.5); total=round(net+roundoff,2)
            c1,c2,c3=st.columns(3); c1.metric("Gross",rs(gross)); c2.metric("Discount",rs(discount)); c3.metric("Invoice Total",rs(total))
            if st.button("Save Invoice",type="primary",disabled=not lines):
                try:
                    vid=db.insert("INSERT INTO vouchers(voucher_no,voucher_date,due_days,due_date,party_id,kind,notes,gross,discount,net,round_off,total,narration) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",(voucher_no.strip(),invdate,int(due_days),due_date,pmap[psel],kind,narration,gross,discount,net,roundoff,total,narration))
                    for i,l in enumerate(lines,1): db.run("INSERT INTO voucher_lines(voucher_id,sr_no,description,qty,rate,discount,amount,net_amount) VALUES(?,?,?,?,?,?,?,?)",(vid,i,*l))
                    st.success(f"Invoice {voucher_no} saved."); st.rerun()
                except Exception as e: st.error(f"Invoice not saved: {e}")

    elif page=="Return Note":
        st.subheader("Sales Return Note")
        if not parties: st.warning("Add a party first.")
        else:
            rno=st.text_input("Return Number",db.next_return()); psel=st.selectbox("Party",list(pmap.keys()),key="return_party")
            rdate=st.date_input("Return Date",date.today(),key="retdate").strftime("%Y-%m-%d")
            narration=st.text_input("Narration",key="ret_narr")
            df=st.data_editor(pd.DataFrame([{"Description":"","Return Piece":"","Qty":1.0,"Rate":0.0,"Discount %":0.0}]),num_rows="dynamic",use_container_width=True,key="return_lines")
            gross=disc=total=0; lines=[]
            for _,r in df.iterrows():
                q=float(r.get("Qty") or 0); rate=float(r.get("Rate") or 0); d=float(r.get("Discount %") or 0); amt=q*rate; net=amt*(1-d/100)
                gross+=amt; disc+=amt-net
                if str(r.get("Description") or "").strip() or q or rate: lines.append((str(r.get("Description") or ""),str(r.get("Return Piece") or ""),q,d,rate,net))
            total=round(gross-disc,2); st.metric("Return Total",rs(total))
            if st.button("Save Return Note",type="primary",disabled=not lines):
                try:
                    rid=db.insert("INSERT INTO return_notes(return_no,return_date,party_id,narration,gross,discount,total) VALUES(?,?,?,?,?,?,?)",(rno,rdate,pmap[psel],narration,gross,disc,total))
                    for i,l in enumerate(lines,1):
                        desc,piece,q,d,rate,net=l
                        db.run("INSERT INTO return_lines(return_id,sr_no,description,return_piece,qty,discount,amount,total_amount) VALUES(?,?,?,?,?,?,?,?)",(rid,i,desc,piece,q,d,rate,net))
                    st.success("Return note saved."); st.rerun()
                except Exception as e: st.error(str(e))

    elif page=="Payments & Receipts":
        st.subheader("Payments & Receipts")
        if not parties: st.warning("Add a party first.")
        else:
            tx_type=st.radio("Transaction",["RECEIPT","PAYMENT"],horizontal=True)
            txno=db.next_tx(); st.text_input("Voucher Number",txno,disabled=True)
            psel=st.selectbox("Party",list(pmap.keys()),key="tx_party")
            txdate=st.date_input("Date",date.today(),key="txdate").strftime("%Y-%m-%d")
            amount=st.number_input("Amount ₹",min_value=0.0,step=100.0)
            mode=st.selectbox("Mode",["Cash","Bank","UPI","Cheque","Other"])
            ref=st.text_input("Reference / UTR / Cheque No."); remarks=st.text_input("Remarks")
            if st.button("Save Transaction",type="primary",disabled=amount<=0):
                db.run("INSERT INTO transactions(tx_date,party_id,tx_type,amount,mode,reference,remarks,tx_no) VALUES(?,?,?,?,?,?,?,?)",(txdate,pmap[psel],tx_type,amount,mode,ref,remarks,txno))
                st.success("Transaction saved."); st.rerun()
        st.subheader("Recent Transactions")
        df_show(db.rows("SELECT t.id,t.tx_no,t.tx_date,p.name party,t.tx_type,t.amount,t.mode,t.reference,t.remarks FROM transactions t JOIN parties p ON p.id=t.party_id ORDER BY t.id DESC LIMIT 300"))

    elif page=="Party Ledger":
        st.subheader("Party Ledger")
        if parties:
            psel=st.selectbox("Select Party",list(pmap.keys()),key="ledger_party"); pid=pmap[psel]; p=db.party(pid)
            recv,pay=db.balance(pid); c1,c2=st.columns(2); c1.metric("Receivable",rs(recv)); c2.metric("Payable",rs(pay))
            rows=[]
            for v in db.rows("SELECT id,voucher_no voucher,voucher_date tx_date,kind type,total amount FROM vouchers WHERE party_id=?",(pid,)):
                rows.append({**v,"source":"Invoice"})
            for t in db.rows("SELECT id,tx_no voucher,tx_date,tx_type type,amount FROM transactions WHERE party_id=?",(pid,)):
                rows.append({**t,"source":"Receipt" if t["type"]=="RECEIPT" else "Payment"})
            for r in db.rows("SELECT id,return_no voucher,return_date tx_date,total amount FROM return_notes WHERE party_id=?",(pid,)):
                rows.append({**r,"type":"RETURN","source":"Return"})
            rows.sort(key=lambda x:(x["tx_date"],x["id"]))
            balance=0; out=[]
            for r in rows:
                amt=float(r["amount"] or 0)
                if r["source"]=="Invoice": balance += amt if r["type"]=="SALE" else -amt
                elif r["source"]=="Receipt": balance-=amt
                elif r["source"]=="Payment": balance+=amt
                elif r["source"]=="Return": balance-=amt
                out.append({"Date":display_date(r["tx_date"]),"Voucher":r["voucher"],"Particulars":r["source"],"Type":r["type"],"Amount":rs(amt),"Running Balance":rs(balance)})
            df_show(out)
        else: st.info("No parties available.")

    elif page=="Invoice Reports":
        st.subheader("Invoice Details / Reports")
        c1,c2=st.columns(2)
        kinds=c1.multiselect("Invoice Type",["SALE","PURCHASE"],default=["SALE","PURCHASE"])
        parties_filter=c2.selectbox("Party Filter",["All Parties"]+[p["name"] for p in parties])
        rows=db.rows("SELECT v.id,v.voucher_no,v.voucher_date,v.kind,p.name party,v.due_date,v.total FROM vouchers v JOIN parties p ON p.id=v.party_id ORDER BY v.id DESC")
        rows=[r for r in rows if r["kind"] in kinds and (parties_filter=="All Parties" or r["party"]==parties_filter)]
        df_show([{**r,"voucher_date":display_date(r["voucher_date"]),"due_date":display_date(r["due_date"]),"total":rs(r["total"])} for r in rows])
        st.subheader("Invoice Detail")
        if rows:
            selected=st.selectbox("Select Invoice",rows,format_func=lambda r:f'{r["voucher_no"]} | {r["party"]} | {rs(r["total"])}')
            lines=db.rows("SELECT sr_no,description,qty,rate,discount,amount,net_amount FROM voucher_lines WHERE voucher_id=?",(selected["id"],))
            df_show(lines)

    elif page=="Utilities":
        st.subheader("Utilities")
        st.markdown("### Export")
        all_tables=["parties","vouchers","voucher_lines","transactions","return_notes","return_lines"]
        for table in all_tables:
            data=db.rows(f"SELECT * FROM {table}")
            if data:
                st.download_button(f"Download {table}.csv",pd.DataFrame(data).to_csv(index=False).encode("utf-8-sig"),file_name=f"{table}.csv",mime="text/csv",key=f"csv_{table}")
        # One-click Excel export containing all accounting tables.
        excel_buffer=io.BytesIO()
        with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
            for table in all_tables:
                data=db.rows(f"SELECT * FROM {table}")
                pd.DataFrame(data).to_excel(writer, sheet_name=table[:31], index=False)
        st.download_button("Download Complete Excel Backup", excel_buffer.getvalue(), file_name="kacha_hisab_export.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        # Full SQLite backup is available only in SQLite mode.
        if not IS_PG and os.path.exists(DEFAULT_DB):
            with open(DEFAULT_DB,"rb") as f: st.download_button("Download Full Database Backup",f.read(),file_name="kacha_hisab_backup.db",mime="application/octet-stream")
        st.markdown("### Restore / Import Existing SQLite Database")
        uploaded=st.file_uploader("Upload previous kacha_hisab.db",type=["db","sqlite","sqlite3"])
        if uploaded and st.button("Import uploaded database into current database",type="primary"):
            if IS_PG:
                tmp=tempfile.NamedTemporaryFile(delete=False,suffix=".db"); tmp.write(uploaded.getvalue()); tmp.close()
                try:
                    src=sqlite3.connect(tmp.name); src.row_factory=sqlite3.Row
                    tables=["parties","vouchers","voucher_lines","transactions","return_notes","return_lines"]
                    for table in tables:
                        try: data=[dict(x) for x in src.execute(f"SELECT * FROM {table}").fetchall()]
                        except Exception: data=[]
                        if not data: continue
                        cols=list(data[0].keys())
                        for row in data:
                            vals=[row.get(k) for k in cols]
                            q=f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join(['?']*len(cols))})"
                            db.run(q,vals)
                    src.close()
                    # Advance PostgreSQL identity sequences after importing preserved IDs.
                    with engine.begin() as c:
                        for table in tables:
                            c.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), COALESCE((SELECT MAX(id) FROM {table}),1), true)"))
                    st.success("Database import completed. Check totals before using.")
                except Exception as e: st.error(f"Import failed: {e}")
                finally: os.unlink(tmp.name)
            else:
                try:
                    # Validate before replacing the current database file.
                    tmp=tempfile.NamedTemporaryFile(delete=False,suffix=".db"); tmp.write(uploaded.getvalue()); tmp.close()
                    test=sqlite3.connect(tmp.name); test.execute("SELECT name FROM sqlite_master WHERE type='table'"); test.close()
                    shutil.copy2(tmp.name,DEFAULT_DB); os.unlink(tmp.name)
                    st.success("Database restored. Reloading app."); st.cache_resource.clear(); st.rerun()
                except Exception as e: st.error(f"Restore failed: {e}")
        st.info("For PostgreSQL, set Streamlit Cloud secret DATABASE_URL to your PostgreSQL connection string. Never put passwords in source code or GitHub.")

    st.sidebar.divider()
    st.sidebar.caption("Kacha Hisab Web Edition")

except Exception as exc:
    st.error("Kacha Hisab could not start. Please copy the complete error below and share it.")
    st.exception(exc)
