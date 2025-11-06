# Discord Balance Bot - KCPokemon

## Overview
A Discord bot designed to manage and distribute Pokemon player balance data. It reads information from Google Sheets, provides daily balance updates via Discord DMs, offers extensive game history and leaderboard functionalities, and includes a comprehensive payment monitoring system. The bot aims to streamline administrative tasks for KCPokemon, enhance player engagement, and provide transparency in game and financial tracking.

## User Preferences
I prefer simple language and detailed explanations. I want iterative development and for you to ask before making major changes. Do not make changes to the `data/` folder, specifically `queue_messages.json`.

## System Architecture
The bot is built with a modular architecture using Discord.py cogs for organized command handling. It leverages Google Sheets as its primary data store for player balances, game history, and leaderboards. A key architectural decision is the implementation of a caching system for frequently accessed Google Sheets data (specifically the 'Legend' tab) to drastically reduce API calls and improve command response times.

**UI/UX Decisions:**
- Discord embeds are extensively used for displaying information (e.g., game history) to provide a structured and visually appealing user experience.
- Balance displays show inverted signs (e.g., -$50 in sheet displays as +$50 to user).

**Technical Implementations & Feature Specifications:**
- **Balance Management:** `/balance` command, daily 9 AM EST DM updates, owner-only `/sendnow` for manual distribution. Skips users with $0.00 balances and missing Discord IDs. Includes comprehensive error handling that detects Discord error 50007 (DMs blocked/disabled) and sends detailed delivery reports to the owner showing successful sends, skipped players, and DM failures.
- **Game History:** `/games` (yesterday's count), `/history` (yesterday's values), `/weekhistory` (last 7 days' values), `/winner` (last 5 games won), `/host` (last 5 games hosted).
- **Payment Monitoring:** Owner-only `/payment` command triggers parsing of Gmail inbox for incoming/outgoing PayPal, Venmo, Cash App, and Zelle payments. Matches payments to players, sends DMs, posts to Discord channel, and logs to Google Sheet. Scans only unopened emails.
- **Winners Circle:** Automated daily summary at 9:05 AM EST posts yesterday's games to a dedicated channel.
- **Configuration:** Utilizes environment variables for sensitive data and customizable settings (e.g., sheet names, channel IDs).

**System Design Choices:**
- **Modularity:** Codebase is structured into `cogs`, `utils`, and a separate `google_client.py`, `cache_manager.py`, and `payment_checker.py` for maintainability.
- **Performance:** Legend tab caching reduces Google Sheets API calls and improves response times.
- **Security:** Google credentials are stored as environment variables.
- **Error Handling:** Comprehensive error handling for DM delivery failures (error 50007 detection), missing Discord IDs, and graceful handling of missing email credentials. Owner receives detailed reports after each balance send.

## External Dependencies
- **Discord API:** For bot interactions, commands, and messaging.
- **Google Sheets API:** Primary data source for all bot operations (balances, game data, leaderboards).
- **Gmail IMAP:** Used by `payment_checker.py` to monitor payment notifications.