import os
import pytz

# Discord Configuration
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))

# Google Sheets Configuration
GOOGLE_CREDENTIALS_JSON = os.getenv("GOOGLE_CREDENTIALS_JSON")
SHEET_NAME = os.getenv("SHEET_NAME", "KCPokemon")
TAB_NAME = os.getenv("TAB_NAME", "MasterTabs")
LEGEND_TAB_NAME = os.getenv("LEGEND_TAB_NAME", "Legend")
GAMES_TAB_NAME = os.getenv("GAMES_TAB_NAME", "AllData ByPlayer")

# Channel Configuration
WINNERSCIRCLE_CHANNEL_NAME = os.getenv("WINNERSCIRCLE_CHANNEL_NAME", "💫-winners-circle")

# Timezone
EASTERN = pytz.timezone("US/Eastern")
