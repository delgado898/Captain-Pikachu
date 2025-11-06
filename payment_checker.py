import os
import re
import json
import imaplib
import email
from email.header import decode_header
from datetime import datetime, timedelta
import asyncio
from typing import Optional, Dict, Tuple, List
import time

import gspread
from google.oauth2.service_account import Credentials
import pytz

from discord.ext import tasks

# ---------- Configuration (env vars) ----------
EMAIL_USER = os.getenv("EMAIL_USER")
EMAIL_PASS = os.getenv("EMAIL_PASS")
DISCORD_CHANNEL_ID = int(os.getenv("PAYMENT_CHANNEL_ID", "0"))

# Google Sheets envs
GOOGLE_CREDENTIALS_JSON = os.getenv("GOOGLE_CREDENTIALS_JSON")
SHEET_NAME = os.getenv("SHEET_NAME", "KCPokemon")
LEGEND_TAB_NAME = os.getenv("LEGEND_TAB_NAME", "Legend")
PAYMENTBOT_TAB_NAME = os.getenv("PAYMENTBOT_TAB_NAME", "PaymentBot")

# Where to persist seen emails
SEEN_STORE = os.getenv("PAYMENT_SEEN_STORE", "seen_emails.json")

# Timezone for timestamps
eastern = pytz.timezone("US/Eastern")

# Polling interval (in minutes)
POLL_MINUTES = int(os.getenv("PAYMENT_POLL_MINUTES", "5"))

# Cache for legend map
_legend_cache = None
_legend_cache_time = None
LEGEND_CACHE_TTL = 300  # 5 minutes

# Discord bot instance
bot = None

# Pre-compiled regex patterns for performance
PAYPAL_RECEIVED = re.compile(r"([A-Z0-9a-z .'\-]+)\s+sent you\s+\$([\d,]+\.\d{2})\s*(?:USD)?", re.IGNORECASE)
PAYPAL_SENT = re.compile(r"You sent (?:(?:a )?payment of\s+)?\$([\d,]+\.\d{2})\s+(?:USD\s+)?to\s+([A-Z0-9a-z .'\-]+?)(?:\.|$)", re.IGNORECASE)
VENMO_RECEIVED = re.compile(r"([A-Z0-9a-z .'\-]+)\s+paid you\s+\$([\d,]+\.\d{2})", re.IGNORECASE)
VENMO_SENT = re.compile(r"You (?:paid|sent)\s+([A-Z0-9a-z .'\-]+)\s+\$([\d,]+\.\d{2})", re.IGNORECASE)
CASHAPP_RECEIVED = re.compile(r"([A-Z0-9a-z$.@_ '\-]+)\s+sent you\s+\$([\d,]+(?:\.\d{0,2})?)", re.IGNORECASE)
CASHAPP_SENT = re.compile(r"You (?:sent|paid)\s+\$([\d,]+(?:\.\d{0,2})?)\s+(?:to|for)\s+([A-Z0-9a-z$.@_'\-]+)", re.IGNORECASE)
ZELLE_RECEIVED = re.compile(r"([A-Z0-9a-z .'\-]+)\s+sent you money.*?Amount\s+\$([\d,]+\.\d{2})", re.IGNORECASE | re.DOTALL)
ZELLE_AMEX = re.compile(r"Amount[:\s]+\$?([\d,]+\.\d{2}).*?From[:\s]+([A-Z0-9a-z .'\-]+)", re.IGNORECASE | re.DOTALL)
ZELLE_SENT = re.compile(r"You sent\s+\$([\d,]+\.\d{2})\s+to\s+([A-Z0-9a-z .'\-]+)", re.IGNORECASE)

# ---------- Helpers for Google Sheets ----------
def get_google_client():
    """Get Google Sheets client with write access for payment logging"""
    if not GOOGLE_CREDENTIALS_JSON:
        raise ValueError("GOOGLE_CREDENTIALS_JSON environment variable is not set")
    creds_dict = json.loads(GOOGLE_CREDENTIALS_JSON)
    creds = Credentials.from_service_account_info(
        creds_dict,
        scopes=[
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive"
        ]
    )
    return gspread.authorize(creds)

def load_legend_map() -> Dict[str, str]:
    """
    Return a mapping player_name(lowercased) -> discord_id (as str).
    Legend tab: Column A = Discord ID, Column C = Player Name (index 2)
    Uses caching to reduce API calls.
    """
    global _legend_cache, _legend_cache_time
    
    # Check cache
    if _legend_cache and _legend_cache_time:
        if time.time() - _legend_cache_time < LEGEND_CACHE_TTL:
            return _legend_cache
    
    try:
        client = get_google_client()
        sheet = client.open(SHEET_NAME).worksheet(LEGEND_TAB_NAME)
        rows = sheet.get_all_values()[1:]  # skip header
        mapping = {}
        for r in rows:
            if len(r) >= 3 and r[0].strip() and r[2].strip():
                discord_id = r[0].strip()
                player_name = r[2].strip()
                mapping[player_name.lower()] = discord_id
        
        # Update cache
        _legend_cache = mapping
        _legend_cache_time = time.time()
        
        print(f"[PaymentChecker] Loaded {len(mapping)} players from Legend tab")
        return mapping
    except Exception as e:
        print(f"[PaymentChecker] Error loading legend: {e}")
        # Return old cache if available
        return _legend_cache if _legend_cache else {}

def log_payment_to_sheet(record: Dict):
    """
    Append a record to PAYMENTBOT_TAB_NAME.
    Expected record keys: timestamp, platform, type, player_name, amount, counterparty, message_id
    """
    try:
        client = get_google_client()
        sheet = client.open(SHEET_NAME).worksheet(PAYMENTBOT_TAB_NAME)
        row = [
            record.get("timestamp", ""),
            record.get("platform", ""),
            record.get("type", ""),
            record.get("player_name", ""),
            str(record.get("amount", "")),
            record.get("counterparty", ""),
            record.get("message_id", "")
        ]
        sheet.append_row(row, value_input_option="USER_ENTERED")
    except Exception as e:
        print(f"[PaymentChecker] Error logging to PaymentBot sheet: {e}")

# ---------- Seen store (prevent duplicates) ----------
def load_seen_ids() -> set:
    try:
        if os.path.exists(SEEN_STORE):
            with open(SEEN_STORE, "r") as f:
                data = json.load(f)
                return set(data)
    except Exception as e:
        print(f"[PaymentChecker] Error loading seen ids: {e}")
    return set()

def save_seen_ids(seen: set):
    try:
        with open(SEEN_STORE, "w") as f:
            json.dump(list(seen), f)
    except Exception as e:
        print(f"[PaymentChecker] Error saving seen ids: {e}")

# ---------- Email parsing ----------
def extract_text_from_msg(msg) -> str:
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition"))
            if ctype == "text/plain" and "attachment" not in disp:
                try:
                    body += part.get_payload(decode=True).decode(errors="ignore")
                except Exception:
                    pass
    else:
        try:
            body = msg.get_payload(decode=True).decode(errors="ignore")
        except Exception:
            body = ""
    return body

def parse_payment_email(subject: str, body: str) -> Optional[Dict]:
    """
    Parse for PayPal, Venmo, Cash App, Zelle using pre-compiled regex.
    Returns dict: {platform, type ('Sent'/'Received'), amount (float), counterparty (str)}
    """
    text = (subject + "\n" + body).replace("\xa0", " ")
    text = " ".join(text.split())

    # PayPal
    m = PAYPAL_RECEIVED.search(text)
    if m:
        return {"platform": "PayPal", "type": "Received", "amount": float(m.group(2).replace(",", "")), "counterparty": m.group(1).strip()}
    
    m = PAYPAL_SENT.search(text)
    if m:
        return {"platform": "PayPal", "type": "Sent", "amount": float(m.group(1).replace(",", "")), "counterparty": m.group(2).strip()}

    # Venmo
    m = VENMO_RECEIVED.search(text)
    if m:
        return {"platform": "Venmo", "type": "Received", "amount": float(m.group(2).replace(",", "")), "counterparty": m.group(1).strip()}
    
    m = VENMO_SENT.search(text)
    if m:
        return {"platform": "Venmo", "type": "Sent", "amount": float(m.group(2).replace(",", "")), "counterparty": m.group(1).strip()}

    # Cash App
    m = CASHAPP_RECEIVED.search(text)
    if m:
        amount_str = m.group(2).replace(",", "")
        amount = float(amount_str) if '.' in amount_str else float(amount_str + ".00")
        return {"platform": "Cash App", "type": "Received", "amount": amount, "counterparty": m.group(1).strip()}
    
    m = CASHAPP_SENT.search(text)
    if m:
        amount_str = m.group(1).replace(",", "")
        amount = float(amount_str) if '.' in amount_str else float(amount_str + ".00")
        return {"platform": "Cash App", "type": "Sent", "amount": amount, "counterparty": m.group(2).strip()}

    # Zelle
    m = ZELLE_RECEIVED.search(text)
    if m:
        return {"platform": "Zelle", "type": "Received", "amount": float(m.group(2).replace(",", "")), "counterparty": m.group(1).strip()}
    
    # Zelle (American Express format)
    m = ZELLE_AMEX.search(text)
    if m:
        return {"platform": "Zelle", "type": "Received", "amount": float(m.group(1).replace(",", "")), "counterparty": m.group(2).strip()}
    
    m = ZELLE_SENT.search(text)
    if m:
        return {"platform": "Zelle", "type": "Sent", "amount": float(m.group(1).replace(",", "")), "counterparty": m.group(2).strip()}

    return None

# ---------- IMAP fetching (runs in thread) ----------
def fetch_unseen_payment_emails() -> List[Tuple[str, str, str]]:
    """
    Returns list of tuples: (message_id_header, subject, body)
    Fetches unread emails from common payment senders.
    """
    results = []
    
    if not EMAIL_USER or not EMAIL_PASS:
        return results
    
    try:
        imap = imaplib.IMAP4_SSL("imap.gmail.com")
        imap.login(EMAIL_USER, EMAIL_PASS)
        imap.select("INBOX")

        # Search for unseen emails from each payment platform
        # Combine results to avoid complex OR syntax issues with imaplib
        payment_senders = [
            "service@paypal.com",
            "notification@paypal.com",
            "venmo@venmo.com",
            "support@venmo.com",
            "donotreply@venmo.com",
            "cash@cash.app",
            "cash@square.com",
            "support@zellepay.com",
            "AmericanExpress@welcome.americanexpress.com"
        ]
        
        ids = []
        for sender in payment_senders:
            # Pass search atoms separately to avoid quoting issues
            try:
                status, data = imap.search(None, 'UNSEEN', 'FROM', sender)
                if status == "OK" and data[0]:
                    ids.extend(data[0].split())
            except Exception as e:
                print(f"[PaymentChecker] Error searching sender {sender}: {e}")
        
        # Also search for Zelle payments by subject line (avoid apostrophes due to Gmail IMAP limitations)
        try:
            status, data = imap.search(None, 'UNSEEN', 'SUBJECT', '"received Zelle"')
            if status == "OK" and data[0]:
                ids.extend(data[0].split())
        except Exception as e:
            print(f"[PaymentChecker] Error searching Zelle subject: {e}")
        for num in ids:
            try:
                status, msg_data = imap.fetch(num, "(RFC822)")
                if status != "OK":
                    continue
                raw = msg_data[0][1]
                msg = email.message_from_bytes(raw)
                
                # Decode subject
                subject_header = msg.get("Subject", "")
                if subject_header:
                    decoded = decode_header(subject_header)
                    subject_parts = []
                    for content, encoding in decoded:
                        if isinstance(content, bytes):
                            subject_parts.append(content.decode(encoding or "utf-8", errors="ignore"))
                        else:
                            subject_parts.append(content)
                    subject = " ".join(subject_parts)
                else:
                    subject = ""
                
                body = extract_text_from_msg(msg)
                message_id = msg.get("Message-ID") or msg.get("Message-Id") or num.decode()
                results.append((message_id, subject, body or ""))
                
                # Mark as read to prevent reprocessing
                imap.store(num, '+FLAGS', '\\Seen')
            except Exception as e:
                print(f"[PaymentChecker] Error fetching email {num}: {e}")
        
        imap.logout()
    except Exception as e:
        print(f"[PaymentChecker] IMAP error: {e}")
    return results

# ---------- Notification logic ----------
async def handle_parsed_payment(parsed: Dict, message_id: str, legend_map: Dict[str, str]):
    """
    parsed: {platform, type, amount, counterparty}
    legend_map: player_name(lower) -> discord_id
    """
    platform = parsed["platform"]
    ptype = parsed["type"]
    amount = parsed["amount"]
    counterparty = parsed["counterparty"]

    # Match counterparty to player name
    matched_player = None
    counterparty_norm = counterparty.lower()
    
    # Exact match
    if counterparty_norm in legend_map:
        matched_player = (counterparty_norm, legend_map[counterparty_norm])
    else:
        # Partial match: counterparty contains player name or vice versa
        for pname_lower, did in legend_map.items():
            if pname_lower in counterparty_norm or counterparty_norm in pname_lower:
                matched_player = (pname_lower, did)
                break
        
        # Token-based match (minimum 3 chars to avoid false positives)
        if not matched_player:
            tokens = [t for t in re.split(r"[ ,.@_\-']", counterparty_norm) if len(t) >= 3]
            for pname_lower, did in legend_map.items():
                for t in tokens:
                    if t in pname_lower:
                        matched_player = (pname_lower, did)
                        break
                if matched_player:
                    break

    timestamp = datetime.now(eastern).strftime("%-m/%-d/%Y %I:%M %p %Z")

    # Send DM to matched player
    if matched_player:
        player_name = matched_player[0]
        discord_id = matched_player[1]
        try:
            user = await bot.fetch_user(int(discord_id))
            dm_text = f"💸 **{platform}** — {ptype}: ${amount:.2f} with **{counterparty}**\nTime: {timestamp}"
            await user.send(dm_text)
        except Exception as e:
            print(f"[PaymentChecker] Error DMing user {discord_id}: {e}")
    else:
        player_name = ""
        discord_id = None

    # Send summary to channel
    if DISCORD_CHANNEL_ID > 0:
        try:
            channel = bot.get_channel(DISCORD_CHANNEL_ID)
            if not channel:
                channel = await bot.fetch_channel(DISCORD_CHANNEL_ID)
            
            summary = f"💳 **{platform}** | **{ptype}** | ${amount:.2f} | Counterparty: {counterparty}"
            if player_name:
                summary += f" | Matched Player: **{player_name}**"
            summary += f" | Time: {timestamp}"
            
            await channel.send(summary)
        except Exception as e:
            print(f"[PaymentChecker] Error posting to channel {DISCORD_CHANNEL_ID}: {e}")

    # Log to sheet
    record = {
        "timestamp": timestamp,
        "platform": platform,
        "type": ptype,
        "player_name": player_name,
        "amount": amount,
        "counterparty": counterparty,
        "message_id": message_id
    }
    
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, log_payment_to_sheet, record)

# ---------- Core Payment Check Logic ----------
_check_lock = asyncio.Lock()

async def run_payment_check() -> Tuple[int, int]:
    """
    Run a single payment check cycle.
    Returns (new_payments_found, total_emails_checked)
    """
    if bot is None:
        raise RuntimeError("Bot instance is not initialized.")
    
    async with _check_lock:
        try:
            # Load seen ids and legend map
            seen = load_seen_ids()
            loop = asyncio.get_event_loop()
            legend_map = await loop.run_in_executor(None, load_legend_map)

            # Fetch emails in thread
            fetched = await loop.run_in_executor(None, fetch_unseen_payment_emails)

            if not fetched:
                return (0, 0)

            new_count = 0
            for message_id, subject, body in fetched:
                mid = str(message_id).strip()
                if mid in seen:
                    continue

                parsed = parse_payment_email(subject, body)
                if parsed:
                    new_count += 1
                    try:
                        await handle_parsed_payment(parsed, mid, legend_map)
                    except Exception as e:
                        print(f"[PaymentChecker] Error handling parsed payment: {e}")
                
                seen.add(mid)

            if seen:
                save_seen_ids(seen)
            
            return (new_count, len(fetched))
        except Exception as e:
            print(f"[PaymentChecker] Error in payment check: {e}")
            raise

async def trigger_manual_payment_check(bot_instance):
    """
    Trigger a manual payment check. Call this from a Discord command.
    Returns (new_payments_found, total_emails_checked)
    """
    global bot
    if bot is None:
        bot = bot_instance
    
    # Validate configuration
    if not EMAIL_USER or not EMAIL_PASS:
        raise ValueError("EMAIL_USER and EMAIL_PASS not configured")
    
    return await run_payment_check()

def set_bot_instance(bot_instance):
    """
    Set the bot instance for the payment checker.
    Call this from your bot's on_ready event if you need to initialize the module.
    """
    global bot
    bot = bot_instance
    print("[PaymentChecker] Bot instance set. Use /payment command to check for payments.")

# ---------- Module info ----------
if __name__ == "__main__":
    print("Payment Checker Module")
    print("=" * 50)
    print("This module monitors email for payment notifications.")
    print("\nRequired environment variables:")
    print("  - EMAIL_USER: Gmail address")
    print("  - EMAIL_PASS: Gmail app password")
    print("  - PAYMENT_CHANNEL_ID: Discord channel ID for notifications")
    print("  - PAYMENTBOT_TAB_NAME: Google Sheet tab for logging (default: PaymentBot)")
    print("\nUsage:")
    print("  from payment_checker import init_payment_checker")
    print("  init_payment_checker(bot)")
