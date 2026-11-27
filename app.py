import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime, date
import io

# ==========================================
# PAGE CONFIG & STYLING
# ==========================================
st.set_page_config(
    page_title="World One | 15,000 MT Steel Structure Control",
    page_icon="🏗️",
    layout="wide"
)

DB_PATH = "world_one_15k.db"

# ==========================================
# ROLE DEFINITIONS
# ==========================================
ROLES = {
    "admin": "Project Head / Admin (Full Access)",
    "pmg": "PMG (Vendor Allocation, Plan vs Actual & Billing)",
    "design": "Design / Tekla (Drg Receipt, Master Marks & BOM/Bolts)",
    "machine": "Machine Shop (Plate & Section Cutting List)",
    "plant_wip": "Plant WIP (Fit-up & Welding Stage)",
    "B&p": "Blasting & Painting (Surface Treatment Stage)",
    "RFD_date": "QA / RFD (Ready for Dispatch Clearance)",
    "Disp_date": "Logistics (Truck No, Packing List & Dispatch)",
    "ERE_date": "Site & Erection (Site Receipt, Discrepancy & Erection)"
}

FAB_VENDORS = ["Vendor-Alpha", "Vendor-Beta", "Vendor-Gamma", "In-House Shop"]
ERE_VENDORS = ["Erector-Prime", "Erector-Skyline", "Erector-Metro"]

# ==========================================
# DATABASE INITIALIZATION & SEED DATA
# ==========================================
def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db():
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS master_marks (
            mark_id TEXT PRIMARY KEY,
            unit_name TEXT,
            zone TEXT,
            drg_no TEXT,
            drg_receipt_date TEXT,
            mark_no TEXT,
            description TEXT,
            qty INTEGER,
            unit_wt_kg REAL,
            total_wt_mt REAL,
            fab_vendor TEXT DEFAULT 'Unassigned',
            fab_issue_date TEXT,
            ere_vendor TEXT DEFAULT 'Unassigned',
            current_stage TEXT DEFAULT 'DRG_RECEIVED',
            fab_billed TEXT DEFAULT 'Unbilled',
            ere_billed TEXT DEFAULT 'Unbilled',
            fab_ra_no TEXT,
            ere_ra_no TEXT
        )
    """)

    # Safely add RA columns if upgrading an existing DB
    existing_cols = [row[1] for row in c.execute("PRAGMA table_info(master_marks)").fetchall()]
    if "fab_ra_no" not in existing_cols:
        c.execute("ALTER TABLE master_marks ADD COLUMN fab_ra_no TEXT")
    if "ere_ra_no" not in existing_cols:
        c.execute("ALTER TABLE master_marks ADD COLUMN ere_ra_no TEXT")

    c.execute("""
        CREATE TABLE IF NOT EXISTS bom_bolts (
            bom_id INTEGER PRIMARY KEY AUTOINCREMENT,
            mark_id TEXT,
            item_type TEXT,
            profile_spec TEXT,
            grade TEXT,
            length_mm REAL,
            qty_per_mark INTEGER,
            total_qty INTEGER,
            total_wt_kg REAL,
            machine_cut_status TEXT DEFAULT 'Pending'
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS shop_tracking (
            mark_id TEXT PRIMARY KEY,
            wip_date TEXT,
            bp_date TEXT,
            rfd_date TEXT,
            dispatch_date TEXT,
            truck_no TEXT,
            packing_list_no TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS site_erection (
            mark_id TEXT PRIMARY KEY,
            site_receipt_date TEXT,
            pl_match_status TEXT DEFAULT 'Pending',
            discrepancy_remarks TEXT,
            discrepancy_closed_date TEXT,
            erection_date TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS monthly_plan (
            month_str TEXT PRIMARY KEY,
            plan_drg_mt REAL,
            plan_fab_mt REAL,
            plan_ere_mt REAL
        )
    """)

    # Per-Vendor Rates Table
    c.execute("""
        CREATE TABLE IF NOT EXISTS vendor_rates (
            vendor_name TEXT PRIMARY KEY,
            vendor_category TEXT,
            fab_rate_per_mt REAL DEFAULT 0.0,
            ere_rate_per_mt REAL DEFAULT 0.0
        )
    """)

    c.execute("SELECT COUNT(*) FROM vendor_rates")
    if c.fetchone()[0] == 0:
        seed_rates = [
            ("Vendor-Alpha", "Fabrication", 18500.0, 0.0),
            ("Vendor-Beta",  "Fabrication", 19200.0, 0.0),
            ("Vendor-Gamma", "Fabrication", 17800.0, 0.0),
            ("In-House Shop","Fabrication", 16500.0, 0.0),
            ("Erector-Prime","Erection",     0.0,    9200.0),
            ("Erector-Skyline","Erection",   0.0,    9800.0),
            ("Erector-Metro","Erection",     0.0,    8900.0),
        ]
        c.executemany("INSERT INTO vendor_rates VALUES (?, ?, ?, ?)", seed_rates)

    c.execute("SELECT COUNT(*) FROM monthly_plan")
    if c.fetchone()[0] == 0:
        plans = [
            ("2026-10", 3500.0, 1500.0, 500.0),
            ("2026-11", 5000.0, 3200.0, 1800.0),
            ("2026-12", 4000.0, 4500.0, 3200.0),
            ("2027-01", 2500.0, 3800.0, 4500.0),
            ("2027-02", 0.0,    2000.0, 5000.0),
        ]
        c.executemany("INSERT INTO monthly_plan VALUES (?, ?, ?, ?)", plans)

    c.execute("SELECT COUNT(*) FROM master_marks")
    if c.fetchone()[0] == 0:
        sample_marks = [
            ("TOWER-A|C1", "TOWER-A", "Grid A1-A5", "WO-STR-001", "2026-10-05", "C1", "Main Box Column", 12, 4200.0, 50.40, "Vendor-Alpha", "2026-10-10", "Erector-Prime", "ERECTED", "Billed", "Unbilled", "RA-FAB-001", None),
            ("TOWER-A|B101", "TOWER-A", "Level-1", "WO-STR-002", "2026-10-12", "B101", "Primary Floor Beam", 40, 850.0, 34.00, "Vendor-Alpha", "2026-10-18", "Erector-Prime", "DISCREPANCY", "Billed", "Unbilled", "RA-FAB-001", None),
            ("TOWER-B|C2", "TOWER-B", "Grid B1-B5", "WO-STR-005", "2026-11-02", "C2", "Perimeter Column", 16, 3800.0, 60.80, "Vendor-Beta", "2026-11-06", "Erector-Skyline", "RFD", "Unbilled", "Unbilled", None, None),
            ("PODIUM|TR-01", "PODIUM", "Atrium Roof", "WO-STR-012", "2026-11-15", "TR-01", "Transfer Truss", 4, 14500.0, 58.00, "Vendor-Beta", "2026-11-18", "Unassigned", "WIP", "Unbilled", "Unbilled", None, None),
        ]
        c.executemany("""
            INSERT INTO master_marks
            (mark_id, unit_name, zone, drg_no, drg_receipt_date, mark_no, description, qty, unit_wt_kg, total_wt_mt,
             fab_vendor, fab_issue_date, ere_vendor, current_stage, fab_billed, ere_billed, fab_ra_no, ere_ra_no)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, sample_marks)

        sample_bom = [
            ("TOWER-A|C1", "Plate", "PL 25mm", "IS 2062 E350", 6000, 4, 48, 36000.0, "Completed"),
            ("TOWER-A|C1", "Plate", "PL 16mm", "IS 2062 E250", 6000, 4, 48, 14400.0, "Completed"),
            ("TOWER-A|C1", "Bolt", "M24x80 HSFG", "Class 10.9", 80, 24, 288, 145.0, "N/A"),
            ("TOWER-A|C1", "Nut", "M24 Heavy Hex", "Class 10", 0, 24, 288, 42.0, "N/A"),
            ("TOWER-A|B101", "Section", "ISMB 500", "IS 2062 E250", 9500, 1, 40, 34000.0, "Completed"),
            ("TOWER-A|B101", "Bolt", "M20x65 HSFG", "Class 8.8", 65, 16, 640, 198.0, "N/A"),
            ("TOWER-A|B101", "Nut", "M20 Heavy Hex", "Class 8", 0, 16, 640, 58.0, "N/A"),
        ]
        c.executemany("""
            INSERT INTO bom_bolts (mark_id, item_type, profile_spec, grade, length_mm, qty_per_mark, total_qty, total_wt_kg, machine_cut_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, sample_bom)

        sample_shop = [
            ("TOWER-A|C1", "2026-10-16", "2026-10-20", "2026-10-22", "2026-10-25", "HR-55-AB-4321", "PL-WO-001"),
            ("TOWER-A|B101", "2026-10-24", "2026-10-28", "2026-10-30", "2026-11-03", "DL-01-GC-8899", "PL-WO-002"),
            ("TOWER-B|C2", "2026-11-12", "2026-11-16", "2026-11-19", None, None, None),
            ("PODIUM|TR-01", "2026-11-22", None, None, None, None, None),
        ]
        c.executemany("INSERT INTO shop_tracking VALUES (?, ?, ?, ?, ?, ?, ?)", sample_shop)

        sample_site = [
            ("TOWER-A|C1", "2026-10-27", "Matched", "", None, "2026-11-05"),
            ("TOWER-A|B101", "2026-11-05", "Discrepancy", "2 nos B101 gusset plates bent in transit", None, None),
            ("TOWER-B|C2", None, "Pending", "", None, None),
            ("PODIUM|TR-01", None, "Pending", "", None, None),
        ]
        c.executemany("INSERT INTO site_erection VALUES (?, ?, ?, ?, ?, ?)", sample_site)

    conn.commit()
    conn.close()

init_db()

# ==========================================
# HELPER FUNCTIONS
# ==========================================
def load_full_view():
    conn = get_conn()
    query = """
        SELECT 
            m.mark_id, m.unit_name, m.zone, m.drg_no, m.drg_receipt_date,
            m.mark_no, m.description, m.qty, m.unit_wt_kg, m.total_wt_mt,
            m.fab_vendor, m.fab_issue_date, m.ere_vendor, m.current_stage,
            s.wip_date, s.bp_date, s.rfd_date, s.dispatch_date, s.truck_no, s.packing_list_no,
            e.site_receipt_date, e.pl_match_status, e.discrepancy_remarks, e.discrepancy_closed_date, e.erection_date,
            m.fab_billed, m.ere_billed, m.fab_ra_no, m.ere_ra_no
        FROM master_marks m
        LEFT JOIN shop_tracking s ON m.mark_id = s.mark_id
        LEFT JOIN site_erection e ON m.mark_id = e.mark_id
    """
    df = pd.read_sql_query(query, conn)
    conn.close()
    return df

def load_vendor_rates():
    conn = get_conn()
    df_r = pd.read_sql_query("SELECT * FROM vendor_rates ORDER BY vendor_category, vendor_name", conn)
    conn.close()
    return df_r

def generate_template_excel():
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_m = pd.DataFrame([{
            "unit_name": "TOWER-A", "zone": "Grid C1-C5", "drg_no": "WO-STR-020",
            "drg_receipt_date": "2026-11-26", "mark_no": "C10",
            "description": "Core Column", "qty": 10, "unit_wt_kg": 3500.0
        }])
        df_b = pd.DataFrame([
            {"unit_name": "TOWER-A", "mark_no": "C10", "item_type": "Plate", "profile_spec": "PL 20mm", "grade": "IS 2062 E350", "length_mm": 6000, "qty_per_mark": 4, "total_wt_kg": 28000.0},
            {"unit_name": "TOWER-A", "mark_no": "C10", "item_type": "Bolt", "profile_spec": "M24x75 HSFG", "grade": "Class 10.9", "length_mm": 75, "qty_per_mark": 20, "total_wt_kg": 95.0},
            {"unit_name": "TOWER-A", "mark_no": "C10", "item_type": "Nut", "profile_spec": "M24 Heavy Hex", "grade": "Class 10", "length_mm": 0, "qty_per_mark": 20, "total_wt_kg": 28.0}
        ])
        df_m.to_excel(writer, sheet_name="Master_Marks", index=False)
        df_b.to_excel(writer, sheet_name="BOM_Bolts", index=False)
    return output.getvalue()

def generate_ra_bill_excel(bill_type: str, vendor_name: str, ra_no: str, items_df: pd.DataFrame):
    """Generates a formatted itemized Running Account (RA) Bill Excel statement."""
    output = io.BytesIO()
    total_mt = round(float(items_df["total_wt_mt"].sum()), 3) if not items_df.empty else 0.0
    total_amt = round(float(items_df["Bill_Amount_INR"].sum()), 2) if not items_df.empty else 0.0
    avg_rate = round(total_amt / total_mt, 2) if total_mt > 0 else 0.0

    header_rows = [
        {"Field": "Project Name", "Value": "World One (Delhi) - 15,000 MT Structural Steel"},
        {"Field": "RA Bill No.", "Value": ra_no if ra_no else "DRAFT / UNASSIGNED"},
        {"Field": "Billing Scope", "Value": f"{bill_type} (RFD Cleared)" if bill_type == "Fabrication" else f"{bill_type} (Site Erected)"},
        {"Field": "Vendor Name", "Value": vendor_name},
        {"Field": "Bill Date", "Value": str(date.today())},
        {"Field": "Total Quantity (MT)", "Value": total_mt},
        {"Field": "Effective Rate (INR/MT)", "Value": avg_rate},
        {"Field": "Total Bill Amount (INR)", "Value": total_amt},
    ]
    df_header = pd.DataFrame(header_rows)

    item_cols = [
        "mark_id", "unit_name", "zone", "drg_no", "mark_no", "description",
        "qty", "total_wt_mt", "Milestone_Date", "Rate_INR_MT", "Bill_Amount_INR", "Billing_Status", "RA_No"
    ]
    export_items = items_df[item_cols].copy() if not items_df.empty else pd.DataFrame(columns=item_cols)

    total_row = pd.DataFrame([{
        "mark_id": "TOTAL",
        "unit_name": "",
        "zone": "",
        "drg_no": "",
        "mark_no": "",
        "description": f"{len(export_items)} Line Item(s)",
        "qty": int(export_items["qty"].sum()) if not export_items.empty else 0,
        "total_wt_mt": total_mt,
        "Milestone_Date": "",
        "Rate_INR_MT": avg_rate,
        "Bill_Amount_INR": total_amt,
        "Billing_Status": "",
        "RA_No": ra_no
    }])
    export_items_with_total = pd.concat([export_items, total_row], ignore_index=True)

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_header.to_excel(writer, sheet_name="RA_Bill_Statement", startrow=1, index=False)
        ws = writer.sheets["RA_Bill_Statement"]
        ws["A1"] = f"WORLD ONE - ITEMIZED {bill_type.upper()} RA BILL STATEMENT"
        start_items_row = len(df_header) + 4
        ws.cell(row=start_items_row, column=1, value="ITEMIZED MARK-WISE BREAKDOWN")
        export_items_with_total.to_excel(writer, sheet_name="RA_Bill_Statement", startrow=start_items_row, index=False)

    return output.getvalue()

# ==========================================
# SIDEBAR: LOGIN & ROLE SELECTION
# ==========================================
st.sidebar.title("🏗️ WORLD ONE (Delhi)")
st.sidebar.caption("Target Tonnage: **15,000 MT**")

selected_role = st.sidebar.selectbox(
    "Select Active User Role",
    options=list(ROLES.keys()),
    format_func=lambda x: f"{x} — {ROLES[x].split('(')[0].strip()}"
)
st.sidebar.info(f"**Permissions:** {ROLES[selected_role]}")

# ==========================================
# TOP KPI BANNER
# ==========================================
df_all = load_full_view()
df_rates = load_vendor_rates()
fab_rate_map = dict(zip(df_rates["vendor_name"], df_rates["fab_rate_per_mt"]))
ere_rate_map = dict(zip(df_rates["vendor_name"], df_rates["ere_rate_per_mt"]))

TARGET_MT = 15000.0
drg_mt = df_all["total_wt_mt"].sum()
issued_mt = df_all[df_all["fab_vendor"] != "Unassigned"]["total_wt_mt"].sum()
rfd_mt = df_all[df_all["rfd_date"].notna()]["total_wt_mt"].sum()
disp_mt = df_all[df_all["dispatch_date"].notna()]["total_wt_mt"].sum()
ere_mt = df_all[df_all["erection_date"].notna()]["total_wt_mt"].sum()
open_disc = len(df_all[df_all["pl_match_status"] == "Discrepancy"])

st.title("🏗️ Project World One — Integrated Steel Structure Control")
k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Drg Released (MT)", f"{drg_mt:,.1f}", f"{(drg_mt/TARGET_MT)*100:.1f}% of 15k")
k2.metric("Issued to Fab (MT)", f"{issued_mt:,.1f}")
k3.metric("RFD Cleared (MT)", f"{rfd_mt:,.1f}")
k4.metric("Dispatched (MT)", f"{disp_mt:,.1f}")
k5.metric("Erected at Site (MT)", f"{ere_mt:,.1f}")
k6.metric("Open Site Discrepancies", f"{open_disc}", delta_color="inverse")

st.divider()

# ==========================================
# NAVIGATION TABS
# ==========================================
tabs = st.tabs([
    "📊 1. PMG Dashboard (Plan vs Actual)",
    "📐 2. Master Marks & BOM / Bolts",
    "🏭 3. Fab Issue & Shop Tracking",
    "🚚 4. Dispatch & Site / Erection",
    "💰 5. Fabrication & Erection Billing"
])

# ------------------------------------------
# TAB 1: PMG DASHBOARD (MONTHLY PLAN VS ACTUAL)
# ------------------------------------------
with tabs[0]:
    st.subheader("Monthly Plan vs. Actual Tonnage (MT)")
    conn = get_conn()
    df_plan = pd.read_sql_query("SELECT * FROM monthly_plan ORDER BY month_str", conn)

    def agg_by_month(df, date_col, val_col_name):
        valid = df[df[date_col].notna() & (df[date_col] != "")].copy()
        if valid.empty:
            return pd.DataFrame(columns=["month_str", val_col_name])
        valid["month_str"] = valid[date_col].str.slice(0, 7)
        return valid.groupby("month_str")["total_wt_mt"].sum().reset_index().rename(columns={"total_wt_mt": val_col_name})

    act_drg = agg_by_month(df_all, "drg_receipt_date", "act_drg_mt")
    act_fab = agg_by_month(df_all, "rfd_date", "act_fab_mt")
    act_ere = agg_by_month(df_all, "erection_date", "act_ere_mt")

    df_pva = df_plan.merge(act_drg, on="month_str", how="left") \
                    .merge(act_fab, on="month_str", how="left") \
                    .merge(act_ere, on="month_str", how="left").fillna(0.0)

    df_pva["Cum_Plan_Fab"] = df_pva["plan_fab_mt"].cumsum()
    df_pva["Cum_Act_Fab"] = df_pva["act_fab_mt"].cumsum()
    df_pva["Cum_Plan_Ere"] = df_pva["plan_ere_mt"].cumsum()
    df_pva["Cum_Act_Ere"] = df_pva["act_ere_mt"].cumsum()

    st.dataframe(df_pva, use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Fabrication: Monthly Plan vs Actual (MT)**")
        st.bar_chart(df_pva.set_index("month_str")[["plan_fab_mt", "act_fab_mt"]])
    with c2:
        st.markdown("**Erection: Monthly Plan vs Actual (MT)**")
        st.bar_chart(df_pva.set_index("month_str")[["plan_ere_mt", "act_ere_mt"]])

    if selected_role in ["admin", "pmg"]:
        with st.expander("✏️ Update Monthly Plan Targets (Admin / PMG Only)"):
            edited_plan = st.data_editor(df_plan, num_rows="dynamic", use_container_width=True, key="plan_editor")
            if st.button("Save Monthly Plan"):
                conn.execute("DELETE FROM monthly_plan")
                edited_plan.to_sql("monthly_plan", conn, if_exists="append", index=False)
                conn.commit()
                st.success("Monthly plan updated!")
                st.rerun()

    st.subheader("Live Master Tracker (End-to-End View)")
    st.dataframe(df_all, use_container_width=True, hide_index=True)
    conn.close()

# ------------------------------------------
# TAB 2: MASTER MARKS & BOM / BOLTS (DESIGN / MACHINE)
# ------------------------------------------
with tabs[1]:
    st.subheader("Unit-Wise Master Mark Sheet & BOM / Bolt-Nut Takeoff")
    conn = get_conn()

    if selected_role in ["admin", "design"]:
        col_up, col_add = st.columns([1, 1])
        with col_up:
            st.markdown("#### Bulk Upload Master Marks & BOM (Excel)")
            st.download_button(
                "📥 Download Standard Excel Template",
                data=generate_template_excel(),
                file_name="World_One_Master_BOM_Template.xlsx"
            )
            uploaded = st.file_uploader("Upload Filled Template (.xlsx)", type=["xlsx"])
            if uploaded and st.button("Import Master & BOM Data"):
                xl = pd.ExcelFile(uploaded)
                if "Master_Marks" in xl.sheet_names:
                    m_df = xl.parse("Master_Marks")
                    for _, r in m_df.iterrows():
                        mid = f"{str(r['unit_name']).strip()}|{str(r['mark_no']).strip()}"
                        tot_mt = round((float(r['qty']) * float(r['unit_wt_kg'])) / 1000.0, 3)
                        conn.execute("""
                            INSERT OR REPLACE INTO master_marks 
                            (mark_id, unit_name, zone, drg_no, drg_receipt_date, mark_no, description, qty, unit_wt_kg, total_wt_mt)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (mid, r['unit_name'], r['zone'], r['drg_no'], str(r['drg_receipt_date'])[:10],
                              str(r['mark_no']), r['description'], int(r['qty']), float(r['unit_wt_kg']), tot_mt))
                        conn.execute("INSERT OR IGNORE INTO shop_tracking (mark_id) VALUES (?)", (mid,))
                        conn.execute("INSERT OR IGNORE INTO site_erection (mark_id) VALUES (?)", (mid,))
                if "BOM_Bolts" in xl.sheet_names:
                    b_df = xl.parse("BOM_Bolts")
                    for _, r in b_df.iterrows():
                        mid = f"{str(r['unit_name']).strip()}|{str(r['mark_no']).strip()}"
                        m_qty_row = conn.execute("SELECT qty FROM master_marks WHERE mark_id=?", (mid,)).fetchone()
                        m_qty = m_qty_row[0] if m_qty_row else 1
                        tot_q = int(r['qty_per_mark']) * m_qty
                        conn.execute("""
                            INSERT INTO bom_bolts (mark_id, item_type, profile_spec, grade, length_mm, qty_per_mark, total_qty, total_wt_kg)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """, (mid, r['item_type'], r['profile_spec'], r['grade'], float(r['length_mm']),
                              int(r['qty_per_mark']), tot_q, float(r['total_wt_kg'])))
                conn.commit()
                st.success("Master Marks & BOM imported successfully!")
                st.rerun()

        with col_add:
            st.markdown("#### Quick Entry: Single Mark Number")
            with st.form("add_mark_form"):
                u_name = st.text_input("Unit Name (e.g., TOWER-A)", value="TOWER-A")
                z_name = st.text_input("Zone / Grid", value="Grid A1")
                d_no = st.text_input("Drawing No", value="WO-STR-050")
                d_date = st.date_input("Drawing Receipt Date", value=date.today())
                m_no = st.text_input("Mark No (as text, e.g., 01-B2)")
                desc = st.text_input("Member Description", value="Secondary Beam")
                qty = st.number_input("Mark Quantity", min_value=1, value=4)
                u_wt = st.number_input("Unit Weight (kg)", min_value=1.0, value=450.0)
                if st.form_submit_button("Add Mark to Master"):
                    if m_no.strip():
                        mid = f"{u_name.strip()}|{m_no.strip()}"
                        tot_mt = round((qty * u_wt) / 1000.0, 3)
                        conn.execute("""
                            INSERT OR REPLACE INTO master_marks 
                            (mark_id, unit_name, zone, drg_no, drg_receipt_date, mark_no, description, qty, unit_wt_kg, total_wt_mt)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (mid, u_name.strip(), z_name, d_no, str(d_date), m_no.strip(), desc, qty, u_wt, tot_mt))
                        conn.execute("INSERT OR IGNORE INTO shop_tracking (mark_id) VALUES (?)", (mid,))
                        conn.execute("INSERT OR IGNORE INTO site_erection (mark_id) VALUES (?)", (mid,))
                        conn.commit()
                        st.success(f"Added {mid} ({tot_mt} MT)")
                        st.rerun()
    else:
        st.info("Switch role to **design** or **admin** to upload/add Drawings, Master Marks, and BOM.")

    st.markdown("### Consolidated BOM & Bolt / Nut Requirement Summary")
    df_bom = pd.read_sql_query("SELECT * FROM bom_bolts", conn)
    b1, b2 = st.columns(2)
    with b1:
        st.markdown("**Steel Plates & Sections Summary**")
        steel_bom = df_bom[df_bom["item_type"].isin(["Plate", "Section"])]
        if not steel_bom.empty:
            grp_steel = steel_bom.groupby(["item_type", "profile_spec", "grade"], as_index=False).agg(
                Total_Pieces=("total_qty", "sum"),
                Total_Weight_MT=("total_wt_kg", lambda x: round(x.sum() / 1000.0, 3))
            )
            st.dataframe(grp_steel, use_container_width=True, hide_index=True)
    with b2:
        st.markdown("**Bolts, Nuts & Washers Summary**")
        bolt_bom = df_bom[df_bom["item_type"].isin(["Bolt", "Nut", "Washer"])]
        if not bolt_bom.empty:
            grp_bolts = bolt_bom.groupby(["item_type", "profile_spec", "grade"], as_index=False).agg(
                Total_Nos=("total_qty", "sum"),
                Total_Weight_Kg=("total_wt_kg", "sum")
            )
            st.dataframe(grp_bolts, use_container_width=True, hide_index=True)

    if selected_role in ["admin", "machine"]:
        st.markdown("### Machine Shop: CNC Plate & Section Cutting Status")
        cut_items = df_bom[df_bom["item_type"].isin(["Plate", "Section"])]
        edited_cut = st.data_editor(
            cut_items[["bom_id", "mark_id", "item_type", "profile_spec", "total_qty", "total_wt_kg", "machine_cut_status"]],
            column_config={
                "machine_cut_status": st.column_config.SelectboxColumn("Cutting Status", options=["Pending", "In-Progress", "Completed"])
            },
            disabled=["bom_id", "mark_id", "item_type", "profile_spec", "total_qty", "total_wt_kg"],
            use_container_width=True, hide_index=True
        )
        if st.button("Save Machine Cutting Status"):
            for _, r in edited_cut.iterrows():
                conn.execute("UPDATE bom_bolts SET machine_cut_status=? WHERE bom_id=?", (r["machine_cut_status"], r["bom_id"]))
            conn.commit()
            st.success("Machine cutting statuses updated!")
            st.rerun()
    conn.close()

# ------------------------------------------
# TAB 3: FAB ISSUE & SHOP TRACKING (PMG, WIP, B&P, RFD)
# ------------------------------------------
with tabs[2]:
    st.subheader("Vendor Allocation & Shop Floor Fabrication Stages")
    conn = get_conn()

    if selected_role in ["admin", "pmg"]:
        st.markdown("#### 1. Issue Marks to Fabrication Vendor (PMG / Admin)")
        with st.form("issue_fab_form"):
            marks_list = df_all["mark_id"].tolist()
            sel_marks = st.multiselect("Select Mark IDs to Issue", marks_list)
            c1, c2 = st.columns(2)
            f_vendor = c1.selectbox("Fabrication Vendor", FAB_VENDORS)
            f_date = c2.date_input("Fabrication Issue Date", value=date.today())
            if st.form_submit_button("Issue to Fabrication"):
                for m in sel_marks:
                    conn.execute("""
                        UPDATE master_marks 
                        SET fab_vendor=?, fab_issue_date=?, current_stage=CASE WHEN current_stage='DRG_RECEIVED' THEN 'ISSUED_TO_FAB' ELSE current_stage END
                        WHERE mark_id=?
                    """, (f_vendor, str(f_date), m))
                conn.commit()
                st.success(f"Issued {len(sel_marks)} mark(s) to {f_vendor}")
                st.rerun()

    st.markdown("#### 2. Shop Fabrication Stage Logs (WIP → B&P → RFD)")
    issued_df = df_all[df_all["fab_vendor"] != "Unassigned"][[
        "mark_id", "unit_name", "mark_no", "total_wt_mt", "fab_vendor", "fab_issue_date",
        "wip_date", "bp_date", "rfd_date", "current_stage"
    ]]
    st.dataframe(issued_df, use_container_width=True, hide_index=True)

    stage_role_map = {
        "plant_wip": ("WIP (Fit-up & Welding)", "wip_date", "WIP"),
        "B&p": ("Blasting & Painting (B&P)", "bp_date", "B&P"),
        "RFD_date": ("Ready for Dispatch (RFD)", "rfd_date", "RFD"),
    }

    if selected_role in stage_role_map or selected_role == "admin":
        st.markdown("#### Update Shop Stage Date")
        with st.form("shop_stage_form"):
            if selected_role == "admin":
                stage_choice = st.selectbox("Select Stage to Update", list(stage_role_map.keys()), format_func=lambda k: stage_role_map[k][0])
            else:
                stage_choice = selected_role
                st.write(f"**Active Stage:** {stage_role_map[stage_choice][0]}")

            label, col_name, new_stage = stage_role_map[stage_choice]
            eligible_marks = issued_df["mark_id"].tolist()
            upd_marks = st.multiselect("Select Marks Completed", eligible_marks)
            stage_dt = st.date_input(f"{label} Completion Date", value=date.today())

            if st.form_submit_button(f"Record {label}"):
                for m in upd_marks:
                    conn.execute(f"UPDATE shop_tracking SET {col_name}=? WHERE mark_id=?", (str(stage_dt), m))
                    conn.execute("UPDATE master_marks SET current_stage=? WHERE mark_id=?", (new_stage, m))
                conn.commit()
                st.success(f"Updated {label} for {len(upd_marks)} mark(s).")
                st.rerun()
    conn.close()

# ------------------------------------------
# TAB 4: DISPATCH & SITE / ERECTION
# ------------------------------------------
with tabs[3]:
    st.subheader("Dispatch Logistics, Site Receipt Discrepancy & Erection")
    conn = get_conn()

    if selected_role in ["admin", "Disp_date"]:
        st.markdown("#### 1. Dispatch from Shop (Truck No & Packing List)")
        rfd_ready = df_all[df_all["rfd_date"].notna()]["mark_id"].tolist()
        with st.form("dispatch_form"):
            d_marks = st.multiselect("Select RFD Cleared Marks for Dispatch", rfd_ready)
            c1, c2, c3 = st.columns(3)
            pl_no = c1.text_input("Packing List No", value="PL-WO-003")
            truck = c2.text_input("Truck / Trailer No", value="HR-38-AA-1024")
            d_date = c3.date_input("Dispatch Date", value=date.today())
            if st.form_submit_button("Confirm Dispatch"):
                for m in d_marks:
                    conn.execute("""
                        UPDATE shop_tracking SET dispatch_date=?, truck_no=?, packing_list_no=? WHERE mark_id=?
                    """, (str(d_date), truck, pl_no, m))
                    conn.execute("UPDATE master_marks SET current_stage='DISPATCHED' WHERE mark_id=?", (m,))
                conn.commit()
                st.success(f"Dispatched {len(d_marks)} mark(s) via {truck}")
                st.rerun()

    if selected_role in ["admin", "ERE_date"]:
        st.markdown("#### 2. Site Receipt & Packing List Verification")
        disp_marks = df_all[df_all["dispatch_date"].notna()]["mark_id"].tolist()
        with st.form("site_receipt_form"):
            sr_marks = st.multiselect("Select Received Marks at Delhi Site", disp_marks)
            c1, c2 = st.columns(2)
            sr_date = c1.date_input("Site Receipt Date", value=date.today())
            pl_status = c2.selectbox("Packing List Verification", ["Matched", "Discrepancy"])
            disc_note = st.text_input("Discrepancy Details (if any, e.g., short supply / transit damage)")
            if st.form_submit_button("Record Site Receipt"):
                stage_val = "SITE_RECEIVED" if pl_status == "Matched" else "DISCREPANCY"
                for m in sr_marks:
                    conn.execute("""
                        UPDATE site_erection 
                        SET site_receipt_date=?, pl_match_status=?, discrepancy_remarks=?
                        WHERE mark_id=?
                    """, (str(sr_date), pl_status, disc_note, m))
                    conn.execute("UPDATE master_marks SET current_stage=? WHERE mark_id=?", (stage_val, m))
                conn.commit()
                st.success(f"Site receipt logged as '{pl_status}' for {len(sr_marks)} mark(s).")
                st.rerun()

        open_disc_df = df_all[df_all["pl_match_status"] == "Discrepancy"]
        if not open_disc_df.empty:
            st.warning("⚠️ Open Site Discrepancies (Erection blocked until closed)")
            st.dataframe(open_disc_df[["mark_id", "packing_list_no", "truck_no", "site_receipt_date", "discrepancy_remarks"]], hide_index=True)
            with st.form("close_disc_form"):
                close_m = st.selectbox("Select Mark to Close Discrepancy", open_disc_df["mark_id"].tolist())
                close_dt = st.date_input("Discrepancy Closed Date", value=date.today())
                if st.form_submit_button("Clear & Close Discrepancy"):
                    conn.execute("""
                        UPDATE site_erection SET pl_match_status='Matched', discrepancy_closed_date=? WHERE mark_id=?
                    """, (str(close_dt), close_m))
                    conn.execute("UPDATE master_marks SET current_stage='SITE_RECEIVED' WHERE mark_id=?", (close_m,))
                    conn.commit()
                    st.success(f"Discrepancy closed for {close_m}. Cleared for erection.")
                    st.rerun()

        st.markdown("#### 3. Erection Vendor Assignment & Erection Completion")
        erect_eligible = df_all[(df_all["site_receipt_date"].notna()) & (df_all["pl_match_status"] == "Matched")]["mark_id"].tolist()
        with st.form("erection_form"):
            e_marks = st.multiselect("Select Verified Site Marks Erected", erect_eligible)
            c1, c2 = st.columns(2)
            e_vendor = c1.selectbox("Erection Vendor", ERE_VENDORS)
            e_date = c2.date_input("Erection Completion Date", value=date.today())
            if st.form_submit_button("Confirm Erection"):
                for m in e_marks:
                    conn.execute("UPDATE site_erection SET erection_date=? WHERE mark_id=?", (str(e_date), m))
                    conn.execute("UPDATE master_marks SET ere_vendor=?, current_stage='ERECTED' WHERE mark_id=?", (e_vendor, m))
                conn.commit()
                st.success(f"Erection recorded for {len(e_marks)} mark(s) under {e_vendor}.")
                st.rerun()

    st.markdown("#### Logistics & Site Status Register")
    st.dataframe(df_all[[
        "mark_id", "total_wt_mt", "dispatch_date", "truck_no", "packing_list_no",
        "site_receipt_date", "pl_match_status", "discrepancy_remarks", "discrepancy_closed_date",
        "ere_vendor", "erection_date", "current_stage"
    ]], use_container_width=True, hide_index=True)
    conn.close()

# ------------------------------------------
# TAB 5: FABRICATION & ERECTION BILLING (PER-VENDOR RATES + EXCEL RA BILL)
# ------------------------------------------
with tabs[4]:
    st.subheader("Commercial Billing Control — Per-Vendor Rates & Itemized RA Bills")
    conn = get_conn()

    # 1. Per-Vendor Rate Master Editor (Admin / PMG)
    if selected_role in ["admin", "pmg"]:
        with st.expander("⚙️ Vendor-Specific Fabrication & Erection Rate Master (₹ / MT)"):
            edited_rates = st.data_editor(
                df_rates,
                num_rows="dynamic",
                use_container_width=True,
                hide_index=True,
                key="vendor_rates_editor"
            )
            if st.button("Save Vendor Rates"):
                conn.execute("DELETE FROM vendor_rates")
                edited_rates.to_sql("vendor_rates", conn, if_exists="append", index=False)
                conn.commit()
                st.success("Vendor-specific rates updated!")
                st.rerun()

    # Compute per-mark Fabrication & Erection rates and amounts
    df_bill = df_all.copy()
    df_bill["Fab_Rate_INR_MT"] = df_bill["fab_vendor"].map(fab_rate_map).fillna(0.0)
    df_bill["Fab_Amount_INR"] = (df_bill["total_wt_mt"] * df_bill["Fab_Rate_INR_MT"]).round(2)

    df_bill["Ere_Rate_INR_MT"] = df_bill["ere_vendor"].map(ere_rate_map).fillna(0.0)
    df_bill["Ere_Amount_INR"] = (df_bill["total_wt_mt"] * df_bill["Ere_Rate_INR_MT"]).round(2)

    fab_elig = df_bill[df_bill["rfd_date"].notna()].copy()
    ere_elig = df_bill[df_bill["erection_date"].notna()].copy()

    b1, b2, b3, b4 = st.columns(4)
    b1.metric("Fab Eligible Value (₹)", f"₹ {fab_elig['Fab_Amount_INR'].sum():,.0f}")
    b2.metric("Fab Billed Value (₹)", f"₹ {fab_elig[fab_elig['fab_billed']=='Billed']['Fab_Amount_INR'].sum():,.0f}")
    b3.metric("Ere Eligible Value (₹)", f"₹ {ere_elig['Ere_Amount_INR'].sum():,.0f}")
    b4.metric("Ere Billed Value (₹)", f"₹ {ere_elig[ere_elig['ere_billed']=='Billed']['Ere_Amount_INR'].sum():,.0f}")

    st.divider()

    # 2. Itemized RA Bill Generation & Excel Export
    st.markdown("### 📄 Generate & Export Itemized RA Bill Statement (Excel)")
    r1, r2, r3, r4 = st.columns(4)
    bill_scope = r1.selectbox("RA Bill Type", ["Fabrication", "Erection"])
    if bill_scope == "Fabrication":
        vendor_options = sorted(fab_elig["fab_vendor"].dropna().unique().tolist()) if not fab_elig.empty else FAB_VENDORS
    else:
        vendor_options = sorted(ere_elig["ere_vendor"].dropna().unique().tolist()) if not ere_elig.empty else ERE_VENDORS

    sel_vendor = r2.selectbox("Select Vendor", vendor_options if vendor_options else ["Unassigned"])
    bill_filter = r3.selectbox("Include Marks", ["Unbilled Only", "Billed Only", "All Eligible"])
    ra_number_input = r4.text_input("RA Bill Number", value=f"RA-{'FAB' if bill_scope=='Fabrication' else 'ERE'}-002")

    if bill_scope == "Fabrication":
        sub_df = fab_elig[fab_elig["fab_vendor"] == sel_vendor].copy()
        if bill_filter == "Unbilled Only":
            sub_df = sub_df[sub_df["fab_billed"] == "Unbilled"]
        elif bill_filter == "Billed Only":
            sub_df = sub_df[sub_df["fab_billed"] == "Billed"]

        sub_df["Milestone_Date"] = sub_df["rfd_date"]
        sub_df["Rate_INR_MT"] = sub_df["Fab_Rate_INR_MT"]
        sub_df["Bill_Amount_INR"] = sub_df["Fab_Amount_INR"]
        sub_df["Billing_Status"] = sub_df["fab_billed"]
        sub_df["RA_No"] = sub_df["fab_ra_no"].fillna("")
    else:
        sub_df = ere_elig[ere_elig["ere_vendor"] == sel_vendor].copy()
        if bill_filter == "Unbilled Only":
            sub_df = sub_df[sub_df["ere_billed"] == "Unbilled"]
        elif bill_filter == "Billed Only":
            sub_df = sub_df[sub_df["ere_billed"] == "Billed"]

        sub_df["Milestone_Date"] = sub_df["erection_date"]
        sub_df["Rate_INR_MT"] = sub_df["Ere_Rate_INR_MT"]
        sub_df["Bill_Amount_INR"] = sub_df["Ere_Amount_INR"]
        sub_df["Billing_Status"] = sub_df["ere_billed"]
        sub_df["RA_No"] = sub_df["ere_ra_no"].fillna("")

    st.dataframe(
        sub_df[["mark_id", "unit_name", "drg_no", "mark_no", "description", "qty", "total_wt_mt", "Milestone_Date", "Rate_INR_MT", "Bill_Amount_INR", "Billing_Status", "RA_No"]],
        use_container_width=True,
        hide_index=True
    )

    act_c1, act_c2 = st.columns(2)
    with act_c1:
        excel_bytes = generate_ra_bill_excel(bill_scope, sel_vendor, ra_number_input, sub_df)
        st.download_button(
            label="📥 Export Itemized RA Bill to Excel (.xlsx)",
            data=excel_bytes,
            file_name=f"WorldOne_{bill_scope}_{sel_vendor}_{ra_number_input}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    with act_c2:
        if selected_role in ["admin", "pmg"] and not sub_df.empty:
            if st.button(f"✅ Certify & Lock Selected Marks under {ra_number_input}"):
                mark_ids_to_bill = sub_df["mark_id"].tolist()
                for m in mark_ids_to_bill:
                    if bill_scope == "Fabrication":
                        conn.execute("UPDATE master_marks SET fab_billed='Billed', fab_ra_no=? WHERE mark_id=?", (ra_number_input, m))
                    else:
                        conn.execute("UPDATE master_marks SET ere_billed='Billed', ere_ra_no=? WHERE mark_id=?", (ra_number_input, m))
                conn.commit()
                st.success(f"Certified {len(mark_ids_to_bill)} mark(s) under {ra_number_input}.")
                st.rerun()

    conn.close()
