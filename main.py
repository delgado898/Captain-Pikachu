import discord
from discord.ext import commands
import asyncio
import os
from config import DISCORD_TOKEN, GOOGLE_CREDENTIALS_JSON, OWNER_ID
from cache_manager import legend_cache

# Payment monitoring module
try:
    from payment_checker import set_bot_instance
    PAYMENT_CHECKER_AVAILABLE = True
except ImportError:
    PAYMENT_CHECKER_AVAILABLE = False
    print("⚠️  Payment checker module not available")

# Bot setup
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="/", intents=intents)

@bot.event
async def on_ready():
    print(f"🤖 Logged in as {bot.user}")
    
    # Initialize Legend cache
    try:
        await legend_cache.load()
    except Exception as e:
        print(f"❌ Failed to initialize Legend cache: {e}")
    
    # Set bot instance for payment checker if available
    if PAYMENT_CHECKER_AVAILABLE:
        set_bot_instance(bot)

async def load_cogs():
    """Load all cog modules"""
    cogs = [
        "cogs.balances",
        "cogs.history",
        "cogs.payments"
    ]
    
    for cog in cogs:
        try:
            await bot.load_extension(cog)
            print(f"✅ Loaded {cog}")
        except Exception as e:
            print(f"❌ Failed to load {cog}: {e}")

async def main():
    """Main bot startup"""
    async with bot:
        await load_cogs()
        await bot.start(DISCORD_TOKEN)

if __name__ == "__main__":
    if not DISCORD_TOKEN:
        print("❌ Error: DISCORD_TOKEN environment variable is not set")
        exit(1)
    if not GOOGLE_CREDENTIALS_JSON:
        print("❌ Error: GOOGLE_CREDENTIALS_JSON environment variable is not set")
        exit(1)
    if OWNER_ID == 0:
        print("❌ Error: OWNER_ID environment variable is not set")
        exit(1)
    
    asyncio.run(main())
