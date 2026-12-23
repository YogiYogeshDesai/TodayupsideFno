from datetime import datetime
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import pandas as pd
import pytz

# ====== CONFIG ======
JSON_KEY_FILE = "gifted-kit-464813-m4.json"

# સોર્સ શીટ (જ્યાંથી 217 FNO સ્ટોક્સ ફિલ્ટર કરવાના છે)
SOURCE_SHEET_NAME = "yogi_3000"
SOURCE_TAB_NAME = "Dashboard"

# ટોકન શીટ (જરૂર પડે તો ભવિષ્યમાં Upstox API માટે)
TOKEN_SHEET_NAME = "Upstox_Option_Chain"
TOKEN_TAB_NAME = "CurrentExp.Dec15"
TOKEN_CELL = "B1"

# ટાર્ગેટ શીટ (જ્યાં FNO અપસાઇડ સ્ટોક્સ મોકલવાના છે)
FNO_SHEET_NAME = "Upstox_FNO_Stocks"
FNO_LIVE_TAB_NAME = "FNO_Upside"  # લાઈવ અપસાઇડ સ્ટોક્સ ટેબ
PREV_DATA_TAB_NAME = "FNO_PrevDay_Backup"  # બેકઅપ ટેબ
# ====================

# 1. Google Sheets સાથે કનેક્ટ કરો
scope = [
    "https://google.com",
    "https://googleapis.com",
]
creds = ServiceAccountCredentials.from_json_keyfile_name(JSON_KEY_FILE, scope)
client = gspread.authorize(creds)

# 2. સોર્સ શીટ (yogi_3000 -> Dashboard) માંથી ડેટા વાંચો
source_ws = client.open(SOURCE_SHEET_NAME).worksheet(SOURCE_TAB_NAME)
all_values = source_ws.get_all_values()

headers = all_values[6][:15]  # Row 7 (A7:O7) હેડર
rows = [row[:15] for row in all_values[7:] if len(row) >= 15]  # Row 8 થી ડેટા

df = pd.DataFrame(rows, columns=headers)

# 3. નંબર કોલમને numeric માં કન્વર્ટ કરો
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
    df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

# 4. FNO અને અપસાઇડ મોમેન્ટમ ફિલ્ટર લગાવો
fno_upside = df[
    (df["FNO"].str.strip() == "FNO")
    & (df["Change %"] >= 0.5)
    & ((df["Day Recovery %"] >= 65) | (df["Volume X"] >= 1.2))
].copy()

# સૌથી વધુ વધેલા (Change %) સ્ટોકને સૌથી ઉપર ગોઠવો
fno_upside = fno_upside.sort_values(by="Change %", ascending=False)

# 5. ટાર્ગેટ શીટ (Upstox_FNO_Stocks) ખોલો
target_spreadsheet = client.open(FNO_SHEET_NAME)


def get_or_create_tab(spreadsheet, tab_name):
  try:
    return spreadsheet.worksheet(tab_name)
  except gspread.WorksheetNotFound:
    return spreadsheet.add_worksheet(title=tab_name, rows="300", cols="20")


live_ws = get_or_create_tab(target_spreadsheet, FNO_LIVE_TAB_NAME)
backup_ws = get_or_create_tab(target_spreadsheet, PREV_DATA_TAB_NAME)

# અપડેટ સમય (IST)
ist = pytz.timezone("Asia/Kolkata")
now_str = datetime.now(ist).strftime("%d-%b-%Y %H:%M:%S")

output_data = (
    [[f"Last Updated: {now_str}", f"Total Stocks: {len(fno_upside)}"]]
    + [headers]
    + fno_upside.astype(str).values.tolist()
)

# લાઈવ ટેબ (FNO_Upside) અપડેટ કરો
live_ws.clear()
live_ws.update(output_data)

# જો માર્કેટ બંધ થવાનો સમય (3:25 PM પછી) હોય તો FNO_PrevDay_Backup માં પણ સેવ કરો
current_time = datetime.now(ist).time()
if current_time.hour == 15 and current_time.minute >= 25:
  backup_ws.clear()
  backup_ws.update(output_data)
  print("Backup also updated in FNO_PrevDay_Backup!")

print(
    f"Success: {len(fno_upside)} FNO upside stocks updated in"
    f" '{FNO_SHEET_NAME} -> {FNO_LIVE_TAB_NAME}'"
)
