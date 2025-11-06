from typing import Optional, Dict, Tuple
from datetime import datetime
from google_client import get_google_client
from config import LEGEND_TAB_NAME, SHEET_NAME

class LegendCache:
    def __init__(self):
        self._cache: Dict[str, Tuple[str, str]] = {}
        self._last_refresh: Optional[datetime] = None
    
    async def load(self):
        """Load Legend tab data into cache"""
        try:
            client = get_google_client()
            sheet = client.open(SHEET_NAME)
            legend_sheet = sheet.worksheet(LEGEND_TAB_NAME)
            
            all_values = legend_sheet.get_all_values()
            
            self._cache.clear()
            
            for row in all_values[1:]:
                if len(row) >= 3:
                    discord_id = row[0].strip()
                    clubgg_name = row[1].strip()
                    player_name = row[2].strip()
                    
                    if discord_id:
                        self._cache[discord_id] = (clubgg_name, player_name)
            
            self._last_refresh = datetime.now()
            print(f"✅ Legend cache loaded: {len(self._cache)} entries at {self._last_refresh.strftime('%Y-%m-%d %H:%M:%S')}")
            
        except Exception as e:
            print(f"❌ Error loading Legend cache: {e}")
            raise
    
    async def refresh(self):
        """Refresh the cache from Google Sheets"""
        await self.load()
    
    def get_clubgg_name(self, discord_id: str) -> Optional[str]:
        """Get ClubGG name by Discord ID"""
        data = self._cache.get(discord_id)
        return data[0] if data else None
    
    def get_player_name(self, discord_id: str) -> Optional[str]:
        """Get Player Name by Discord ID"""
        data = self._cache.get(discord_id)
        return data[1] if data else None
    
    def get_both(self, discord_id: str) -> Tuple[Optional[str], Optional[str]]:
        """Get both ClubGG name and Player Name by Discord ID"""
        data = self._cache.get(discord_id)
        if data:
            return data[0], data[1]
        return None, None
    
    def get_all_data(self) -> Dict[str, Tuple[str, str]]:
        """Get all cached Legend data"""
        return self._cache.copy()
    
    @property
    def last_refresh(self) -> Optional[datetime]:
        """Get the last refresh timestamp"""
        return self._last_refresh
    
    @property
    def size(self) -> int:
        """Get the number of cached entries"""
        return len(self._cache)

legend_cache = LegendCache()
