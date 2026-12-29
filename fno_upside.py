from datetime import datetime
import json
import os
import time
import gspread
from gspread.exceptions import APIError
import pandas as pd
import pytz

# ====== CONFIG ======
SOURCE_SHEET_ID = "1KPjTSFWFK8HMvQuEKgMecGvGHWAYUPyM4rudv7eradQ"
SOURCE_TAB_NAME = "Dashboard"
TARGET_SHEET_ID = "18JQJ84cl8DusMQZwaG5-llaMg6nltl0dBsFpr91DqZo"
TARGET_SHEET_NAME = "Todayupside_fno"
FNO_LIVE_TAB_NAME = "FNO_Upside"
PREV_DATA_TAB_NAME = "FNO_PrevDay_Backup"
# ====================

creds_dict = json.loads(os.environ["GCP_CREDENTIALS"])
client = gspread.service_account_from_dict(creds_dict)

source_ws = client.open_by_key(SOURCE_SHEET_ID).worksheet(SOURCE_TAB_NAME)
all_values = source_ws.get_all_values()

headers = [h.strip() for h in all_values[6][:15]]  # Row 7 (A7:O7) હેડર
print("Sheet Headers:", headers)

rows = [row[:15] for row in all_values[7:] if len(row) >= 15]  # Row 8 થી ડેટા

df = pd.DataFrame(rows, columns=headers)

# જો 'Volume X' ન હોય પણ 'Vol X' કે 'Volume_X' હોય તો તેનું નામ સરખું કરો
for alt_name in ["Vol X", "Volume_X", "Vol_X", "Volume Ratio"]:
    if alt_name in df.columns and "Volume X" not in df.columns:
        df.rename(columns={alt_name: "Volume X"}, inplace=True)

# જો 'Volume X' કોલમ શીટમાં હોય જ નહીં, તો 0 થી બનાવી દો જેથી KeyError ન આવે
if "Volume X" not in df.columns:
    print("Warning: 'Volume X' column not found in Dashboard! Using 0.")
    df["Volume X"] = 0

if "Day Recovery %" not in df.columns:
    print("Warning: 'Day Recovery %' column not found in Dashboard! Using 0.")
    df["Day Recovery %"] = 0

# '%', ',' અને ખાલી જગ્યા હટાવીને numeric માં કન્વર્ટ કરો
numeric_cols = [
    "Price",
    "Open",
    "High",
    "Low",
    "Change in Rs",
    "Change %",
    "Volume",
    "Volume X",
    "Day Recovery %",
]
for col in numeric_cols:
    if col in df.columns:
        cleaned = (
            df[col]
            .astype(str)
            .str.replace("%", "", regex=False)
            .str.replace(",", "", regex=False)
            .str.strip()
        )
        df[col] = pd.to_numeric(cleaned, errors="coerce").fillna(0)

# FNO અને અપસાઇડ મોમેન્ટમ ફિલ્ટર લગાવો
fno_upside = df[
    (df["FNO"].str.strip().str.upper() == "FNO")
    & (df["Change %"] >= 0.5)
    & ((df["Day Recovery %"] >= 65) | (df["Volume X"] >= 1.2))
].copy()

# સૌથી વધુ વધેલા (Change %) સ્ટોકને સૌથી ઉપર ગોઠવો
fno_upside = fno_upside.sort_values(by="Change %", ascending=False)

target_spreadsheet = client.open_by_key(TARGET_SHEET_ID)


def get_or_create_tab(spreadsheet, tab_name):
    try:
        return spreadsheet.worksheet(tab_name)
    except gspread.WorksheetNotFound:
        return spreadsheet.add_worksheet(title=tab_name, rows="300", cols="20")


def safe_write(func, *args, **kwargs):
    for attempt in range(4):
        try:
            return func(*args, **kwargs)
        except APIError as e:
            if "429" in str(e):
                print("⚠️ Google Sheets Quota (429) hit! Waiting 60s...")
                time.sleep(60)
            else:
                raise e
    raise Exception("Failed after 4 retries due to Google Sheets API Quota.")


live_ws = get_or_create_tab(target_spreadsheet, FNO_LIVE_TAB_NAME)
backup_ws = get_or_create_tab(target_spreadsheet, PREV_DATA_TAB_NAME)

ist = pytz.timezone("Asia/Kolkata")
now_str = datetime.now(ist).strftime("%d-%b-%Y %H:%M:%S")

output_headers = list(fno_upside.columns)
output_data = (
    [[f"Last Updated: {now_str}", f"Total Stocks: {len(fno_upside)}"]]
    + [output_headers]
    + fno_upside.astype(str).values.tolist()
)

# લાઈવ ટેબ (FNO_Upside) અપડેટ કરો (1 જ Write Request માં ડેટા + નીચેની 150 રો સાફ થશે)
padded_data = output_data + [[""] * len(output_headers) for _ in range(150)]
safe_write(
    live_ws.update,
    range_name="A1",
    values=padded_data,
    value_input_option="USER_ENTERED",
)

# જો માર્કેટ બંધ થવાનો સમય (3:25 PM પછી) હોય તો FNO_PrevDay_Backup માં પણ સેવ કરો
current_time = datetime.now(ist).time()
if current_time.hour == 15 and current_time.minute >= 25:
    safe_write(
        backup_ws.update,
        range_name="A1",
        values=padded_data,
        value_input_option="USER_ENTERED",
    )
    print("Backup also updated in FNO_PrevDay_Backup!")

print(
    f"Success: {len(fno_upside)} FNO upside stocks updated in"
    f" '{TARGET_SHEET_NAME} -> {FNO_LIVE_TAB_NAME}'"
)
