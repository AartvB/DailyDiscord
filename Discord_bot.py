from io import BytesIO
import os
import random
from xmlrpc import client
import discord
import asyncio
from dotenv import load_dotenv
import asyncpraw
import sqlite3
import time
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests
from icalendar import Calendar
from dailyrugby import DailyRugby
from achievements import AchievementManager
import psutil
import json
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, ImageEnhance
import numpy as np
from fontTools.ttLib import TTFont
import geonamescache
import pycountry
import gc as garbage_collector
from functools import wraps
import inspect

restarting = False
counter_commanders = {}
process = psutil.Process(os.getpid())

AMSTERDAM_TZ = ZoneInfo("Europe/Amsterdam")
UTC_TZ = ZoneInfo("UTC")

load_dotenv()
TOKEN = os.getenv('DISCORD_TOKEN')
NEW_POST_CHANNEL_ID = os.getenv('NEW_POST_CHANNEL_ID')
BOT_DOMAIN_CHANNEL_ID = os.getenv('BOT_DOMAIN_CHANNEL_ID')
DAILY_RUGBY_CHANNEL_ID = os.getenv('DAILY_RUGBY_CHANNEL_ID')
DAILY_DATE_CHANNEL_ID = os.getenv('DAILY_DATE_CHANNEL_ID')
TEST_CHANNEL_ID = os.getenv('TEST_CHANNEL_ID')
REPORT_ACTIONS_CHANNEL_ID = os.getenv('REPORT_ACTIONS_CHANNEL_ID')
REPORT_STATUS_CHANNEL_ID = os.getenv('REPORT_STATUS_CHANNEL_ID')
REPORT_ACHIEVEMENTS_CHANNEL_ID = int(os.getenv('REPORT_ACHIEVEMENTS_CHANNEL_ID'))
ADVERTISEMENT_CHANNEL_ID = os.getenv('ADVERTISEMENT_CHANNEL_ID')
COUNT_CHANNEL_ID = int(os.getenv('COUNT_CHANNEL_ID'))
DAILY_XKCD_CHANNEL_ID = int(os.getenv('DAILY_XKCD_CHANNEL_ID'))
HUMAN_OVERLORD_ROLE_ID = int(os.getenv('HUMAN_OVERLORD_ROLE_ID'))
BOTBOUWER_ROLE_ID = int(os.getenv('BOTBOUWER_ROLE_ID'))
DAILY_GAMES_ID = int(os.getenv('DAILY_GAMES_ID'))
DAILYGAMES_BOT_ID = int(os.getenv('DAILYGAMES_BOT_ID'))
ICAL_URL = os.getenv('ICAL_URL')
API_NINJAS_KEY = os.getenv('API_NINJAS_KEY')
HOT_POTATO_CHANNEL_ID = int(os.getenv('HOT_POTATO_CHANNEL_ID'))
HOT_POTATO_COMMAND_ID = int(os.getenv('HOT_POTATO_COMMAND_ID'))
NUMBER_GUESS_CHANNEL_ID = int(os.getenv('NUMBER_GUESS_CHANNEL_ID'))
ZODIAC_SIGNS = ["aries", "taurus", "gemini", "cancer", "leo", "virgo", "libra", "scorpio", "sagittarius", "capricorn", "aquarius", "pisces"]

# Helpers functions
def get_beaufort_wind_scale(wind_speed_kmh):
    thresholds = (2, 5, 11, 19, 28, 38, 49, 61, 74, 88, 102, 117)
    return next((i for i, limit in enumerate(thresholds) if wind_speed_kmh <= limit),12)

def get_beaufort_description(scale):
    descriptions = {0: "Calm", 1: "Light air", 2: "Light breeze", 3: "Gentle breeze", 4: "Moderate breeze", 5: "Fresh breeze", 6: "Strong breeze", 7: "Moderate gale", 8: "Gale", 9: "Severe gale", 10: "Storm", 11: "Violent storm", 12: "Hurricane force",}
    if scale not in descriptions:
        raise ValueError(f"Invalid Beaufort scale: {scale}")
    return descriptions[scale]

async def get_hot_potato_available_users(user_id=None):
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        active_user_ids = [user_id for (user_id,) in cursor.execute("SELECT user_id FROM hot_potato_active").fetchall()]
        guild = client.get_guild(DAILY_GAMES_ID)
        guild_users = [member async for member in guild.fetch_members()]
        users_left = [user_id for user_id in active_user_ids if user_id not in [member.id for member in guild_users]]
        for user_id in users_left:
            cursor.execute("DELETE FROM hot_potato_active WHERE user_id = ?", (user_id,))
        available_users = [id for id in active_user_ids if id not in users_left and id != user_id]
        conn.commit()
    return available_users

async def get_wikipedia_languages():
    response = requests.get("https://en.wikipedia.org/w/api.php",params={"action": "sitematrix", "format": "json", "smtype": "language", "smlangprop": "code|name|localname", "smsiteprop": "url",}, headers={"User-Agent": "DailyDiscordBot/1.0 (https://github.com/AartvB/DailyDiscord)"}, timeout=10)
    response.raise_for_status()
    data = response.json()
    languages = {}
    for key, value in data["sitematrix"].items():
        if not key.isdigit():
            continue

        lang_code = value.get("code")
        lang_name = value.get("localname", lang_code)
        languages[lang_name] = lang_code
    return languages

def get_guess_message():
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        guessed_numbers = [row[0] for row in cursor.execute("SELECT guess FROM number_guess_guesses").fetchall()]
        guessed_numbers.sort()
        guessed_numbers_str = ', '.join(str(num) for num in guessed_numbers)
        if len(guessed_numbers) > 0:
            guessed_numbers_str = '\n\nGuessed numbers: ' + guessed_numbers_str
        now = datetime.now().timestamp()
        guessers = cursor.execute("SELECT user_id, timestamp FROM number_guess_guesses WHERE timestamp >= ?", (now - 5*60,)).fetchall()
        guessers_str = '\n'.join(f"<@{user_id}> can guess again <t:{int(timestamp+5*60)}:R>" for user_id, timestamp in guessers)
        if len(guessers) > 0:
            guessers_str = '\n\n' + guessers_str
        start_number = cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='start_number'").fetchone()[0]
        end_number = cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='end_number'").fetchone()[0]
        return f"Guess the number between {start_number} and {end_number}.{guessed_numbers_str}{guessers_str}"

def get_guess_leaderboard():
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        leaderboard = cursor.execute("SELECT user_id, COUNT(*) as correct_guesses FROM number_correct_guesses WHERE user_id IS NOT NULL GROUP BY user_id ORDER BY correct_guesses DESC").fetchall()
        leaderboard_str = '\n'.join(f"<@{user_id}>: {correct_guesses} correct guesses" for user_id, correct_guesses in leaderboard)
        if len(leaderboard) == 0:
            return "No one has guessed the number correctly yet."
        return f"Number Guess Leaderboard:\n{leaderboard_str}"

async def command_error(interaction: discord.Interaction, error_message: str, report=True, report_to_user_type='response', message_to_edit=None):
    if interaction.guild is not None and interaction.guild.id == DAILY_GAMES_ID:
        await AM.on_command_error(interaction, error_message)
    if report:
        reporting_thread = await client.fetch_channel(REPORT_ACTIONS_CHANNEL_ID)
        await reporting_thread.send(f"Error with command /{interaction.command.name}. User {interaction.user.mention} tried to use it but an error occurred: {error_message}.")
        print(f"Error with command /{interaction.command.name}. User {interaction.user.name} tried to use it but an error occurred: {error_message}.")
    if report_to_user_type == 'response':
        await interaction.response.send_message(error_message, ephemeral=True)
    elif report_to_user_type == 'followup':
        await interaction.followup.send(error_message, ephemeral=True)
    elif report_to_user_type == 'edit':
        if message_to_edit is None:
            await reporting_thread.send(f"Error: Tried to edit a message but no message was provided. Error message: {error_message}.")
            print(f"Error: Tried to edit a message but no message was provided. Error message: {error_message}.")            
        else:
            await message_to_edit.edit(content=error_message)

async def task_error(task_name: str, error_message: str):
    reporting_thread = await client.fetch_channel(REPORT_ACTIONS_CHANNEL_ID)
    await reporting_thread.send(f"Error with task {task_name}. An error occurred: {error_message}.")
    print(f"Error with task {task_name}. An error occurred: {error_message}.")

async def command_result(interaction: discord.Interaction, result: str, report_to_user_type='response', ephemeral=True, report=False, allowed_mentions=discord.AllowedMentions(users=True), embed=None, view=None, file=None, message_to_edit=None):
    if interaction.guild is not None and interaction.guild.id == DAILY_GAMES_ID:
        await AM.on_command_result(interaction, result)
    if report:
        reporting_thread = await client.fetch_channel(REPORT_ACTIONS_CHANNEL_ID)
        await reporting_thread.send(f"Command /{interaction.command.name} used by {interaction.user.mention}.")
        await reporting_thread.send(f"Result: {result}.")
    keyword_values = {k:v for k,v in {'embed':embed, 'view':view, 'file':file}.items() if v is not None}
    if report_to_user_type == 'response':
        await interaction.response.send_message(result, ephemeral=ephemeral, allowed_mentions=allowed_mentions, **keyword_values)
    elif report_to_user_type == 'followup':
        await interaction.followup.send(result, ephemeral=ephemeral, allowed_mentions=allowed_mentions, **keyword_values)
    elif report_to_user_type == 'edit':
        if message_to_edit is None:
            await reporting_thread.send(f"Error: Tried to edit a message caused by command /{interaction.command.name} used by {interaction.user.mention} but no message was provided. Result: {result}.")
            print(f"Error: Tried to edit a message caused by command /{interaction.command.name} used by {interaction.user.name} but no message was provided. Result: {result}.")
        else:
            await message_to_edit.edit(content=result)

# Autocomplete helpers
async def autocomplete_subscribe_rugby_matches(interaction: discord.Interaction, current: str):
    user_id = interaction.user.id
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT matchname FROM rugbymatchsubscriptions WHERE userid = ?", (user_id,))
        subscribed_matches = [row[0] for row in cursor.fetchall()]
        cursor.execute("SELECT matchname FROM rugbymatches WHERE LOWER(matchname) LIKE ? AND matchname NOT IN (SELECT matchname FROM rugbymatchsubscriptions WHERE userid = ?) ORDER BY matchname", (f"{current.lower()}%", user_id))
        matches = [row[0] for row in cursor.fetchall()]
        with sqlite3.connect("rugby.db") as conn2:
            cursor2 = conn2.cursor()
            cursor2.execute("SELECT country FROM teams WHERE LOWER(country) LIKE ?", (f"{current.lower()}%",))
            countries = [row[0] for row in cursor2.fetchall() if row[0] not in subscribed_matches]
            return [discord.app_commands.Choice(name=match, value=match) for match in matches] + [discord.app_commands.Choice(name=country, value=country) for country in countries]

async def autocomplete_unsubscribe_rugby_matches(interaction: discord.Interaction, current: str):
    user_id = interaction.user.id
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT matchname FROM rugbymatchsubscriptions WHERE userid = ? AND LOWER(matchname) LIKE ? ORDER BY matchname", (user_id, f"{current.lower()}%"))
        return [discord.app_commands.Choice(name=row[0], value=row[0]) for row in cursor.fetchall()]

async def autocomplete_subscribe(interaction: discord.Interaction, current: str):
    user_id = interaction.user.id
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM series WHERE LOWER(name) LIKE ? AND name NOT IN (SELECT seriesname FROM subscriptions WHERE userid = ? AND platform = 'discord') ORDER BY name LIMIT 25", (f"{current.lower()}%", user_id))
        return [discord.app_commands.Choice(name=row[0], value=row[0]) for row in cursor.fetchall()]

async def autocomplete_unsubscribe(interaction: discord.Interaction, current: str):
    user_id = interaction.user.id
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT seriesname FROM subscriptions WHERE userid = ? AND LOWER(seriesname) LIKE ? AND platform = 'discord' ORDER BY seriesname LIMIT 25", (user_id, f"{current.lower()}%"))
        return [discord.app_commands.Choice(name=row[0], value=row[0]) for row in cursor.fetchall()]

async def autocomplete_all_series(interaction: discord.Interaction, current: str):
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM series WHERE LOWER(name) LIKE ? ORDER BY name LIMIT 25", (f"{current.lower()}%",))
        return [discord.app_commands.Choice(name=row[0], value=row[0]) for row in cursor.fetchall()]

async def autocomplete_cheer(interaction: discord.Interaction, current: str):
    try:
        dr = DailyRugby()
        if not dr.match_is_ongoing():
            return []
        teamA, teamB = dr.cursor().execute("SELECT teamA, teamB FROM current_match_state").fetchone()
        countries = [dr.get_country(teamA), dr.get_country(teamB)]
        del dr
        return [discord.app_commands.Choice(name=country, value=country) for country in countries if country.lower().startswith(current.lower())]
    except Exception as e:
        print(f"Error in autocomplete_cheer: {e}")
        return []

async def wikipedia_language_autocomplete(interaction: discord.Interaction, current: str):
    return [discord.app_commands.Choice(name=name, value=name) for name in WIKIPEDIA_LANGUAGES.keys() if current.lower() in name.lower()][:25]

async def autocomplete_scream(interaction: discord.Interaction, current: str):
    with open("screams.json", "r") as f:
        screams = json.load(f)
    result = [discord.app_commands.Choice(name=key, value=key) for key, row in screams.items() if current.lower() in key.lower()][:25]
    del screams
    return result

async def autocomplete_horoscope(interaction: discord.Interaction, current: str):
    return [discord.app_commands.Choice(name=sign.capitalize(), value=sign) for sign in ZODIAC_SIGNS if current.lower() in sign.lower()]

async def autocomplete_hot_potato(interaction: discord.Interaction, current: str):
    available_users = await get_hot_potato_available_users(interaction.user.id)
    suggestions = []
    for user_id in available_users:
        user = interaction.guild.get_member(user_id)
        if not user:
            continue
        if user and current.lower() in user.display_name.lower():
            suggestions.append(discord.app_commands.Choice(name=f"{user.display_name} (@{str(user)})", value=str(user.id)))
    return suggestions[:25]

async def achievement_descriptions_autocomplete(interaction: discord.Interaction, current: str):
    return [discord.app_commands.Choice(name=name, value=name) for name in await AM.get_all_found_achievements() if current.lower() in name.lower()][:25]

def setup_database():
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        cursor.execute('CREATE TABLE IF NOT EXISTS currentmatch (matchname TEXT PRIMARY KEY)')
        cursor.execute('CREATE TABLE IF NOT EXISTS latest_ad (timestamp INTEGER PRIMARY KEY)')
        cursor.execute('CREATE TABLE IF NOT EXISTS latest_daily_message (date TEXT PRIMARY KEY)')
        cursor.execute('CREATE TABLE IF NOT EXISTS posts (id TEXT PRIMARY KEY, seriesname TEXT)')
        cursor.execute("CREATE TABLE IF NOT EXISTS rugby_messages (id INTEGER PRIMARY KEY, scheduled_time DATETIME NOT NULL, message TEXT NOT NULL, query TEXT NOT NULL DEFAULT '')")
        cursor.execute('CREATE TABLE IF NOT EXISTS rugbymatches (matchname TEXT PRIMARY KEY, timestamp INTEGER)')
        cursor.execute('CREATE TABLE IF NOT EXISTS rugbymatchsubscriptions (userid INTEGER, matchname TEXT, PRIMARY KEY (userid, matchname))')
        cursor.execute('CREATE TABLE IF NOT EXISTS series (name TEXT PRIMARY KEY)')
        cursor.execute('CREATE TABLE IF NOT EXISTS subscriptions (userid INTEGER, seriesname TEXT, platform TEXT, PRIMARY KEY (userid, seriesname, platform))')
        cursor.execute('CREATE TABLE IF NOT EXISTS counts (userid INTEGER, count INTEGER, PRIMARY KEY (count))')
        cursor.execute('CREATE TABLE IF NOT EXISTS count_leaderboard (commentid INTEGER PRIMARY KEY)')
        cursor.execute('CREATE TABLE IF NOT EXISTS mention_settings (userid INTEGER PRIMARY KEY, mention_enabled INTEGER)')
        cursor.execute('CREATE TABLE IF NOT EXISTS secret_santa (userid INTEGER PRIMARY KEY, secret_santa_id INTEGER)')
        cursor.execute('CREATE TABLE IF NOT EXISTS latest_xkcd (comic_number INTEGER PRIMARY KEY)')
        cursor.execute('CREATE TABLE IF NOT EXISTS advertisement_messages (id INTEGER PRIMARY KEY, content TEXT, author_id INTEGER, timestamp DATETIME)')
        cursor.execute("CREATE TABLE IF NOT EXISTS hot_potato_parameters (parameter TEXT PRIMARY KEY, value INTEGER)")
        cursor.execute("CREATE TABLE IF NOT EXISTS hot_potato_active (user_id INTEGER PRIMARY KEY)")
        cursor.execute("CREATE TABLE IF NOT EXISTS hot_potato_winners (user_id INTEGER PRIMARY KEY, win_time INTEGER)")
        cursor.execute("CREATE TABLE IF NOT EXISTS number_guess_parameters (parameter TEXT PRIMARY KEY, value INTEGER)")
        cursor.execute("CREATE TABLE IF NOT EXISTS number_guess_guesses (user_id INTEGER, guess INTEGER, timestamp INTEGER)")
        cursor.execute("CREATE TABLE IF NOT EXISTS number_correct_guesses (user_id INTEGER, guess INTEGER)")
        cursor.execute("CREATE TABLE IF NOT EXISTS potato_reactions (message_id INTEGER PRIMARY KEY)")
        conn.commit()
        if (cursor.execute('SELECT COUNT(*) FROM currentmatch').fetchone()[0] == 0):
            cursor.execute('INSERT INTO currentmatch (matchname) VALUES (?)', ('Test',))
        if (cursor.execute('SELECT COUNT(*) FROM latest_ad').fetchone()[0] == 0):
            cursor.execute('INSERT INTO latest_ad (timestamp) VALUES (?)', (0,))
        if (cursor.execute('SELECT COUNT(*) FROM latest_daily_message').fetchone()[0] == 0):
            cursor.execute('INSERT INTO latest_daily_message (date) VALUES (?)', (datetime.now().strftime("%Y-%m-%d"),))
        cursor.execute("INSERT OR IGNORE INTO hot_potato_parameters (parameter, value) VALUES ('next_guess_time', 0)")
        cursor.execute("INSERT OR IGNORE INTO number_guess_parameters (parameter, value) VALUES ('next_guess_time', 0)")
        conn.commit()

class ConfirmView(discord.ui.View):
    def __init__(self, user_id: int):
        super().__init__(timeout=15)
        self.user_id = user_id
        self.message = None

    async def on_timeout(self):
        if self.message:
            await self.message.edit(content="❌ Cancelled due to timeout.", view=None)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This confirmation isn't for you.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm", emoji="✅", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        with sqlite3.connect("DailyGamesPosts.db") as dg_conn, sqlite3.connect("rugby.db") as rugby_conn:
            dg_cur = dg_conn.cursor()
            rugby_cur = rugby_conn.cursor()
            time_travel_pending, time_travel_activated, timestamp_next_minute, last_minute = rugby_cur.execute('SELECT time_travel_pending_until, time_travel_specialist_activated, timestamp_next_minute, last_minute FROM current_match_state').fetchone()
            if time_travel_activated:
                await interaction.response.send_message("A time travel specialist has already been activated.", ephemeral=True)
                return
            if time_travel_pending <= datetime.now().timestamp():
                await interaction.response.send_message("It took you to long to confirm the time travel. The next minute has already started.", ephemeral=True)
                return
            rugby_cur.execute('UPDATE current_match_state SET time_travel_specialist_activated = 1')
            rugby_cur.execute('UPDATE specialists SET uses_left = uses_left - 1 WHERE discord_user_id = ? AND specialist = "time"', (interaction.user.id,))
            rugby_conn.commit()
            team = rugby_cur.execute("SELECT team FROM specialists WHERE discord_user_id = ? AND specialist = 'time'", (interaction.user.id,)).fetchone()[0]
            dg_cur.execute("INSERT INTO rugby_messages (scheduled_time, message) VALUES (?, ?)", (datetime.fromtimestamp(max(timestamp_next_minute, time_travel_pending + 1), tz=UTC_TZ).isoformat(),  f"<@{interaction.user.id}> ({team}) activated time travel! Minute {last_minute} will be replayed."))
            dg_conn.commit()
            thread = await client.fetch_channel(REPORT_ACTIONS_CHANNEL_ID)
            await thread.send(f"<@{interaction.user.id}> ({team}) activated time travel! Minute {last_minute} will be replayed.")
            await interaction.response.edit_message(content="✅ Time travel confirmed!", embed=None, view=None)

    @discord.ui.button(label="Cancel", emoji="❌", style=discord.ButtonStyle.danger)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        thread = await client.fetch_channel(REPORT_ACTIONS_CHANNEL_ID)
        await thread.send(f"<@{interaction.user.id}> cancelled time travel.")
        await interaction.response.edit_message(content="❌ Time travel cancelled.", embed=None, view=None)

class GuessNumberView(discord.ui.View):
    def __init__(self, thread):
        super().__init__(timeout=60*60*24)
        self.thread = thread

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        with sqlite3.connect("DailyGamesPosts.db") as conn:
            cursor = conn.cursor()
            correct_number = cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='correct_number'").fetchone()[0]
            cursor.execute("INSERT INTO number_correct_guesses (user_id, guess) VALUES (?, ?)", (None, correct_number))
            conn.commit()
            message_id = cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='message_id'").fetchone()[0]
            message = await self.thread.fetch_message(message_id)
            next_guess_timestamp = int((datetime.now() + timedelta(seconds=random.randint(10*60*60, 30*60*60))).timestamp())
            cursor.execute("DELETE FROM number_guess_parameters")
            cursor.execute("INSERT INTO number_guess_parameters (parameter, value) VALUES ('next_guess_time', ?)", (next_guess_timestamp,))
            cursor.execute("DELETE FROM number_guess_guesses")
            conn.commit()
            await message.edit(content=f"Nobody guessed the number. The correct number was {correct_number}.\n\n"+get_guess_leaderboard(), view=None, allowed_mentions=discord.AllowedMentions.none())

    @discord.ui.button(label="Guess the number", style=discord.ButtonStyle.primary)
    async def guess(self, interaction: discord.Interaction, button: discord.ui.Button):
        latest_guess_time = None
        with sqlite3.connect("DailyGamesPosts.db") as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT timestamp FROM number_guess_guesses WHERE user_id=? ORDER BY timestamp DESC LIMIT 1", (interaction.user.id,))
            result = cursor.fetchone()
            if result:
                latest_guess_time = result[0]
                now = datetime.now()
                if latest_guess_time and (now - datetime.fromtimestamp(latest_guess_time)).total_seconds() < 60 * 5:
                    await interaction.response.send_message("You can only guess once every 5 minutes!", ephemeral=True)
                    return
        await interaction.response.send_modal(GuessNumberModal(self))

class GuessNumberModal(discord.ui.Modal):
    def __init__(self, view):
        super().__init__(title="Guess the Number")
        self.view = view

        with sqlite3.connect("DailyGamesPosts.db") as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='start_number'")
            self.start_number = cursor.fetchone()[0]
            cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='end_number'")
            self.end_number = cursor.fetchone()[0]

        self.guess = discord.ui.TextInput(
            label=f"Guess the number ({self.start_number}-{self.end_number})",
            placeholder="Enter your guess here",
            style=discord.TextStyle.short,
            required=True,
            min_length=1,
            max_length=3
        )

        self.add_item(self.guess)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            guess = int(self.guess.value)
            with sqlite3.connect("DailyGamesPosts.db") as conn:
                cursor = conn.cursor()

                latest_guess_time = None
                cursor.execute("SELECT timestamp FROM number_guess_guesses WHERE user_id=? ORDER BY timestamp DESC LIMIT 1", (interaction.user.id,))
                result = cursor.fetchone()
                if result:
                    latest_guess_time = result[0]
                    now = datetime.now()
                    if latest_guess_time and (now - datetime.fromtimestamp(latest_guess_time)).total_seconds() < 60 * 5:
                        await interaction.response.send_message("You can only guess once every 5 minutes!", ephemeral=True)
                        return
                    
                guessed_numbers = [row[0] for row in cursor.execute("SELECT guess FROM number_guess_guesses").fetchall()]
                if guess in guessed_numbers:
                    await interaction.response.send_message("This number has already been guessed! Please try a different number.", ephemeral=True)
                    return
                if self.start_number <= guess <= self.end_number:
                    cursor.execute("INSERT INTO number_guess_guesses (user_id, guess, timestamp) VALUES (?, ?, ?)", (interaction.user.id, guess, int(datetime.now().timestamp())))
                    conn.commit()
                    correct_number = cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='correct_number'").fetchone()[0]
                    message_id = cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='message_id'").fetchone()[0]
                    thread = await interaction.client.fetch_channel(NUMBER_GUESS_CHANNEL_ID)
                    message = await thread.fetch_message(message_id)
                    if guess == correct_number:
                        await interaction.response.send_message(f"Congratulations! You guessed the correct number: {correct_number}.", ephemeral=True)
                        cursor.execute("INSERT INTO number_correct_guesses (user_id, guess) VALUES (?, ?)", (interaction.user.id, guess))
                        cursor.execute("DELETE FROM number_guess_parameters")
                        next_guess_timestamp = int((datetime.now() + timedelta(seconds=random.randint(10*60*60, 30*60*60))).timestamp())
                        cursor.execute("INSERT INTO number_guess_parameters (parameter, value) VALUES ('next_guess_time', ?)", (next_guess_timestamp,))
                        cursor.execute("DELETE FROM number_guess_guesses")
                        conn.commit()
                        await message.edit(content=f"The correct number was {correct_number}. Congratulations to {interaction.user.mention} for guessing it correctly!\n\n"+get_guess_leaderboard(), view=None, allowed_mentions=discord.AllowedMentions.none())
                        self.view.stop()
                    else:
                        await interaction.response.send_message(f"Your guess of {guess} has been recorded. It is not the correct number. Please try again in 5 minutes.", ephemeral=True)
                        await message.edit(content=get_guess_message(), allowed_mentions=discord.AllowedMentions.none())
                else:
                    await interaction.response.send_message(f"Please enter a number between {self.start_number} and {self.end_number}.", ephemeral=True)
        except ValueError:
            await interaction.response.send_message("Please enter a valid number!", ephemeral=True)

def achievement_command(func):
    signature = inspect.signature(func)

    @wraps(func)
    async def wrapper(interaction: discord.Interaction, *args, **kwargs):
        bound = signature.bind(interaction, *args, **kwargs)
        bound.apply_defaults()

        params = dict(bound.arguments)
        params.pop("interaction", None)

        if interaction.guild is not None and interaction.guild.id == DAILY_GAMES_ID:
            await AM.on_calling_command(interaction, params)

        return await func(interaction, *args, **kwargs)

    wrapper.__signature__ = signature
    return wrapper

class MyClient(discord.Client):
    async def setup_hook(self):
        self.reddit = asyncpraw.Reddit('bot1')
        self.subreddit = await self.reddit.subreddit("dailygames")
        
        self.bg_task = self.loop.create_task(background_task(self))
        self.txt_task = self.loop.create_task(process_txt_files(self))
        self.rugby_task = self.loop.create_task(activate_rugby_report(self))
        self.rugby_message_task = self.loop.create_task(send_rugby_message(self))
        self.date_task = self.loop.create_task(send_daily_date_message(self))
        self.rugby_schedule_task = self.loop.create_task(schedule_rugby_matches(self))
        self.xkcd_task = self.loop.create_task(send_latest_xkcd(self))
        self.memory_check = self.loop.create_task(check_memory_status(self))
        self.potato_task = self.loop.create_task(hot_potato(self))
        self.number_guess_task = self.loop.create_task(start_guess_sequence(self))
        self.achievement_task = self.loop.create_task(background_achievement_task(self))

        self.tree = discord.app_commands.CommandTree(self)

        original_command = self.tree.command
        def command(*args, **kwargs):
            def decorator(func):
                return original_command(*args, **kwargs)(
                    achievement_command(func)
                )
            return decorator
        self.tree.command = command

        async def interaction_check(interaction: discord.Interaction):
            global restarting
            if restarting:
                await command_error(interaction, "The bot is currently restarting. Please try again in 15 seconds.", report=False)
                return False
            return True

        self.tree.interaction_check = interaction_check

        @self.tree.command(name="subscribe", description="Subscribe to a DailyGame")
        @discord.app_commands.describe(text="The series to subscribe to")
        @discord.app_commands.autocomplete(text=autocomplete_subscribe)
        async def subscribe(interaction: discord.Interaction, text: str):
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT name FROM series")
                    series_rows = [row[0] for row in cursor.fetchall()]
                    series_map = {name.lower(): name for name in series_rows}
                    if text.lower() not in series_map:
                        message = f"Series '{text}' not found. Available series: {', '.join(series_rows)}"
                        if len(message) > 2000:
                            message = message[:1997] + "..."
                        await command_error(interaction, message, report=False)
                        return
                    actual_name = series_map[text.lower()]
                    cursor.execute("INSERT OR IGNORE INTO subscriptions (userid, seriesname, platform) VALUES (?, ?, 'discord')", (interaction.user.id, actual_name))
                    conn.commit()
                    await command_result(interaction, f"You have subscribed to '{text}'.", report=True)
            except Exception as e:
                await command_error(interaction, f"An error occurred while subscribing: {e}.")

        @self.tree.command(name="unsubscribe", description="Unsubscribe from a DailyGame")
        @discord.app_commands.describe(text="The series to unsubscribe from")
        @discord.app_commands.autocomplete(text=autocomplete_unsubscribe)
        async def unsubscribe(interaction: discord.Interaction, text: str):
            user_id = interaction.user.id
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT seriesname FROM subscriptions WHERE userid = ? AND platform = 'discord'", (user_id,))
                    subs = [row[0] for row in cursor.fetchall()]
                    matching = next((s for s in subs if s.lower() == text.lower()), None)
                    if not matching:
                        await command_error(interaction, f"You are not subscribed to '{text}'.", report=False)
                    else:
                        cursor.execute("DELETE FROM subscriptions WHERE userid = ? AND LOWER(seriesname) = LOWER(?) AND platform = 'discord'", (user_id, text))
                        conn.commit()
                        await command_result(interaction, f"You have unsubscribed from '{text}'.", report=True)
            except Exception as e:
                await command_error(interaction, f"An error occurred while unsubscribing: {e}.")

        @self.tree.command(name="subscriptions", description="Show all DailyGames you are subscribed to")
        async def viewSubscriptions(interaction: discord.Interaction):
            user_id = interaction.user.id
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT seriesname FROM subscriptions WHERE userid = ? AND platform = 'discord'", (user_id,))
                    subscriptions = [row[0] for row in cursor.fetchall()]
                    if subscriptions:
                        await command_result(interaction, f"You are subscribed to: {', '.join(subscriptions)}")
                    else:
                        await command_result(interaction, "You are not subscribed to any series.")
            except Exception as e:
                await command_error(interaction, f"An error occurred while viewing subscriptions: {e}.")

        @self.tree.command(name="rugbysubscribe", description="Subscribe to a rugby match or team")
        @discord.app_commands.describe(text="The match or team to subscribe to")
        @discord.app_commands.autocomplete(text=autocomplete_subscribe_rugby_matches)
        async def rugbysubscribe(interaction: discord.Interaction, text: str):
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn, sqlite3.connect("rugby.db") as conn2:
                    cursor = conn.cursor()
                    cursor.execute("SELECT matchname FROM rugbymatches")
                    match_rows1 = [row[0] for row in cursor.fetchall()]
                    match_map = {name.lower(): name for name in match_rows1}
                    if text.lower() not in match_map:
                        cursor2 = conn2.cursor()
                        cursor2.execute("SELECT country from teams")
                        match_rows2 = [row[0] for row in cursor2.fetchall()]
                        match_map = {name.lower(): name for name in match_rows2}
                        if text.lower() not in match_map:
                            await command_error(interaction, f"Match or team '{text}' not found. Available matches: {', '.join(match_rows1 + match_rows2)}", report=False)
                            return
                        cursor.execute("INSERT OR IGNORE INTO rugbymatchsubscriptions (userid, matchname) SELECT ?, matchname FROM rugbymatches WHERE matchname LIKE ?", (interaction.user.id, f"%{match_map[text.lower()]}%"))
                    cursor.execute("INSERT OR IGNORE INTO rugbymatchsubscriptions (userid, matchname) VALUES (?, ?)", (interaction.user.id, match_map[text.lower()]))
                    conn.commit()
                    await command_result(interaction, f"You have subscribed to '{text}'.", report=True)
            except Exception as e:
                await command_error(interaction, f"An error occurred while subscribing: {e}.")

        @self.tree.command(name="rugbyunsubscribe", description="Unsubscribe from a rugby match or team")
        @discord.app_commands.describe(text="The match or team to unsubscribe from")
        @discord.app_commands.autocomplete(text=autocomplete_unsubscribe_rugby_matches)
        async def rugbyunsubscribe(interaction: discord.Interaction, text: str):
            try:
                user_id = interaction.user.id
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT matchname FROM rugbymatchsubscriptions WHERE userid = ?", (user_id,))
                    subs = [row[0] for row in cursor.fetchall()]                    
                    matching = next((s for s in subs if s.lower() == text.lower()), None)
                    if not matching:
                        await command_error(interaction, f"You are not subscribed to '{text}'.", report=False)
                    else:
                        cursor.execute("DELETE FROM rugbymatchsubscriptions WHERE userid = ? AND LOWER(matchname) = LOWER(?)", (user_id, text))
                        conn.commit()
                        await command_result(interaction, f"You have unsubscribed from '{text}'.", report=True)
            except Exception as e:
                await command_error(interaction, f"An error occurred while unsubscribing: {e}.")

        @self.tree.command(name="getrugbydescription", description="Get the description of a rugby team")
        @discord.app_commands.describe(team="The team to get the description for")
        @discord.app_commands.describe(number="The number of the player to get the description for (if left empty, the team description will be returned)")
        @discord.app_commands.describe(probabilities="Whether to include the current probabilities for the team (only for teams, not players)")
        @discord.app_commands.describe(private="Whether the result should be private")
        @discord.app_commands.autocomplete(team=autocomplete_cheer)
        async def getrugbydescription(interaction: discord.Interaction, team: str, number: int = None, probabilities: bool = False, private: bool = True):
            try:
                dr = DailyRugby()
                if not dr.match_is_ongoing():
                    await command_error(interaction, "There is no ongoing match to get a description for.", report=False)
                    return

                teams = dr.cursor().execute("SELECT teamA, teamB FROM current_match_state").fetchone()
                if team not in teams:
                    await command_error(interaction, f"{team} is not playing in the current match.", report=False)
                    return

                if number is not None:
                    player_numbers = [r[0] for r in dr.cursor().execute("SELECT number FROM players WHERE team = ?", (team,)).fetchall()]
                    if number not in player_numbers:
                        await command_error(interaction, f"Player number {number} is not in the team {team}. Available player numbers: {', '.join(map(str, player_numbers))}", report=False)
                        return
                    await command_result(interaction, dr.get_player_description_long(team, number), ephemeral=private, report=True)
                else:
                    await command_result(interaction, dr.get_team_description(team, probabilities), ephemeral=private, report=True)
                del dr
            except Exception as e:
                await command_error(interaction, f"An error occurred while fetching the description: {e}.")

        @self.tree.command(name="cheer", description="Cheer for a rugby team")
        @discord.app_commands.describe(team="The team to cheer for")
        @discord.app_commands.describe(yell="The cheer to yell")
        @discord.app_commands.autocomplete(team=autocomplete_cheer)
        async def cheer(interaction: discord.Interaction, team: str, yell: str = None):
            try:
                if interaction.guild.id != DAILY_GAMES_ID:
                    await command_error(interaction, "You can only cheer from the official DailyDiscord server.", report=False)
                    return
                dr = DailyRugby()
                if not dr.match_is_ongoing() or dr.cursor().execute("SELECT last_minute FROM current_match_state").fetchone()[0] == 79:
                    await command_error(interaction, "There is no ongoing match to cheer for.", report=False)
                    return

                if yell is not None and len(yell) > 1500:
                    await command_error(interaction, "Your yell is too long. Please limit it to 1500 characters.", report=False)
                    return
                
                teams = dr.cursor().execute("SELECT teamA, teamB FROM current_match_state").fetchone()
                if team not in teams:
                    await command_error(interaction, f"{team} is not playing in the current match.", report=False)
                    return

                user_id = interaction.user.id
                number_of_cheers = dr.cursor().execute("SELECT COUNT(minutes_left) FROM cheers WHERE user_id = ?", (user_id,)).fetchone()[0]
                has_supporter_specialist = 'supporter' in [s[0] for s in dr.cursor().execute('SELECT specialist FROM specialists WHERE discord_user_id = ?', (user_id,)).fetchall()]
                bonus_cheers = (has_supporter_specialist) * 2
                bonus_minutes = (has_supporter_specialist) * 1
                if number_of_cheers >= 3 + bonus_cheers:
                    await command_error(interaction, f"You have already cheered {3 + bonus_cheers} times, you can only cheer {3 + bonus_cheers} times per match.", report=False)
                    return

                user_is_cheering = dr.cursor().execute("SELECT COUNT(minutes_left) FROM cheers WHERE user_id = ? AND minutes_left > 0", (user_id,)).fetchone()[0] > 0
                if user_is_cheering:
                    await command_error(interaction, f"You are still cheering, you can only cheer once per {'two' if bonus_minutes == 0 else 'three'} minutes.", report=False)
                    return
                
                next_minute = dr.cursor().execute("SELECT last_minute FROM current_match_state").fetchone()[0] + 1
                dr.cursor().execute("INSERT INTO cheers (user_id, minute, minutes_left, team, yell, strength) VALUES (?, ?, ?, ?, ?, ?)", (user_id, next_minute, 2 + bonus_minutes, team, yell, 1 + has_supporter_specialist))
                dr.conn().commit()
                await command_result(interaction, f"Your cheer for {team} has been scheduled! You have {3 + bonus_cheers - number_of_cheers - 1} cheer{'s' if 3 + bonus_cheers - number_of_cheers - 1 != 1 else ''} left.", ephemeral=True, report=True)
                del dr
            except Exception as e:
                await command_error(interaction, f"An error occurred while cheering: {e}.")

        @self.tree.command(name="rugbyrewind", description="Rewind one minute of the rugby match")
        async def rugbyrewind(interaction: discord.Interaction):
            try:
                dr = DailyRugby()
                if not dr.match_is_ongoing() or dr.cursor().execute("SELECT match_has_finished FROM current_match_state").fetchone()[0] == 1:
                    await command_error(interaction, "There is no ongoing match to rewind.", report=False)
                    return

                user_id = interaction.user.id
                has_active_time_specialist = 'time' in [s[0] for s in dr.cursor().execute('SELECT specialist FROM specialists WHERE discord_user_id = ? AND uses_left > 0', (user_id,)).fetchall()]
                if not has_active_time_specialist:
                    await command_error(interaction, "You do not have a time specialist to rewind the match, or you have used all of your uses.", report=False)
                    return

                minute = dr.cursor().execute('SELECT last_minute FROM current_match_state').fetchone()[0]
                if minute == -1:
                    await command_error(interaction, "There is no ongoing match to rewind.", report=False)
                    return

                time_till = int(datetime.now().timestamp()) + 15
                dr.cursor().execute(f"UPDATE current_match_state SET time_travel_pending_until = {time_till}")
                dr.conn().commit()

                embed = discord.Embed(
                    title="Confirm time travel",
                    description=f"Are you sure you want to travel back in time to repeat minute {minute}? This will use one of your time specialist's uses. You currently have {dr.cursor().execute('SELECT uses_left FROM specialists WHERE discord_user_id = ? AND specialist = ?', (user_id, 'time')).fetchone()[0]} use(s) left. You have to decide before <t:{time_till}:R>.",
                    color=discord.Color.orange(),
                )

                view = ConfirmView(user_id=interaction.user.id)
                await command_result(interaction, "", embed=embed, view=view, report=True)
                view.message = await interaction.original_response()
                del dr
            except Exception as e:
                await command_error(interaction, f"An error occurred while requesting a rewind of the match: {e}.")

        @self.tree.command(name="addseries", description="Add a new DailyGame to subscribe to")
        @discord.app_commands.describe(text="The name of the new series")
        @discord.app_commands.checks.has_role(HUMAN_OVERLORD_ROLE_ID)
        async def addSeries(interaction: discord.Interaction, text: str):
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT name FROM series WHERE LOWER(name) = LOWER(?)", (text,))
                    existing = cursor.fetchone()
                    if existing:
                        await command_error(interaction, f"Series '{text}' already exists as '{existing[0]}'.", report=False)
                    else:
                        cursor.execute("INSERT INTO series (name) VALUES (?)", (text,))
                        conn.commit()
                        await command_result(interaction, f"Users can now subscribe to series '{text}'.", report=True)
                        thread = await client.fetch_channel(NEW_POST_CHANNEL_ID)
                        await thread.send(f"It is now possible to subscribe to the series named {text}!")
            except Exception as e:
                await command_error(interaction, f"An error occurred while adding the series: {e}.")

        @self.tree.command(name="renameseries", description="Rename a DailyGame")
        @discord.app_commands.describe(old_name="The current name of the series", new_name="The new name for the series")
        @discord.app_commands.autocomplete(old_name=autocomplete_all_series)
        @discord.app_commands.checks.has_role(HUMAN_OVERLORD_ROLE_ID)
        async def renameSeries(interaction: discord.Interaction, old_name: str, new_name: str):
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT name FROM series WHERE LOWER(name) = LOWER(?)", (old_name,))
                    old_row = cursor.fetchone()
                    old_exists = old_row is not None
                    if old_row:
                        old_name = old_row[0]
                    if not old_exists:
                        await command_error(interaction, f"Series '{old_name}' not found.", report=False)
                    else:
                        cursor.execute("SELECT name FROM series WHERE LOWER(name) = LOWER(?)", (new_name,))
                        new_row = cursor.fetchone()
                        new_exists = new_row is not None
                        if new_exists and (new_row[0].lower() != old_name.lower()):
                            await command_error(interaction, f"Series '{new_name}' already exists.", report=False)
                        else:
                            cursor.execute("UPDATE series SET name = ? WHERE LOWER(name) = LOWER(?)", (new_name, old_name))
                            cursor.execute("UPDATE subscriptions SET seriesname = ? WHERE LOWER(seriesname) = LOWER(?)", (new_name, old_name))
                            cursor.execute("UPDATE posts SET seriesname = ? WHERE LOWER(seriesname) = LOWER(?)", (new_name, old_name))
                            conn.commit()
                            await command_result(interaction, f"You renamed Series '{old_name}' to '{new_name}'.", report=True)
                            thread = await client.fetch_channel(NEW_POST_CHANNEL_ID)
                            await thread.send(f"The series '{old_name}' has been renamed to '{new_name}'.")
            except Exception as e:
                await command_error(interaction, f"An error occurred while renaming the series: {e}.")

        @self.tree.command(name="addposttoseries", description="Add a post to a series if it was not correctly recognized")
        @discord.app_commands.describe(series_name="The name of the series to add the post to")
        @discord.app_commands.describe(reddit_link="The link to the Reddit post")
        @discord.app_commands.autocomplete(series_name=autocomplete_all_series)
        @discord.app_commands.checks.has_role(HUMAN_OVERLORD_ROLE_ID)
        async def addposttoseries(interaction: discord.Interaction, series_name: str, reddit_link: str):
            match = re.search(r'comments/([a-z0-9]+)/', reddit_link)
            if not match:
                await command_error(interaction, "Invalid Reddit link format. Please provide a link to a DailyGames post.", report=False)
                return
            postid = match.group(1)

            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT 1 FROM posts WHERE id = ?", (postid,))
                    post_exists = cursor.fetchone()
                    cursor.execute("SELECT name FROM series WHERE LOWER(name) = LOWER(?)", (series_name,))
                    series_row = cursor.fetchone()
                    series_exists = series_row is not None
                    if series_row:
                        series_name = series_row[0]
                    if post_exists and series_exists:
                        cursor.execute("UPDATE posts SET seriesname = ? WHERE id = ?",(series_name, postid))
                        conn.commit()
                        await command_result(interaction, f"Post '{postid}' assigned to series '{series_name}'.", report=True)

                        cursor.execute("SELECT userid FROM subscriptions WHERE LOWER(seriesname) = LOWER(?) AND platform = 'discord'", (series_name,))
                        user_ids = [int(row[0]) for row in cursor.fetchall()]
                        if (len(user_ids) > 0):
                            thread = await client.fetch_channel(NEW_POST_CHANNEL_ID)
                            # Find the original bot message about this post
                            async for msg in thread.history(limit=100):
                                if postid in msg.content and msg.author == client.user:
                                    tags = [f"<@{uid}>" for uid in user_ids]
                                    reply = f"I first did not (correctly) recognize the series of this post, but I do recognize it now.\nIt is part of the series named {series_name}."
                                    if len(tags) > 0:
                                        reply += f"\nCircadians subscribed to this series: " + " ".join(tags)
                                    await msg.reply(reply)
                                    break
                    else:
                        if not post_exists:
                            await command_error(interaction, f"Post with ID '{postid}' not found in the database.", report=False)
                        if not series_exists:
                            await command_error(interaction, f"Series '{series_name}' not found.", report=False)
                    conn.commit()
            except Exception as e:
                await command_error(interaction, f"An error occurred while adding the post to the series: {e}.")

        @self.tree.command(name="screamifyoulove", description="Scream if you love something!")
        @discord.app_commands.describe(subject="What you love")
        @discord.app_commands.describe(love="Do you love it?")
        @discord.app_commands.autocomplete(subject=autocomplete_scream)
        async def screamifyoulove(interaction: discord.Interaction, subject: str, love: bool = True):
            with open("screams.json", "r") as f:
                screams = json.load(f)
            lower = {key.lower(): key for key in screams.keys()}
            if subject.lower() not in lower:
                input_gif = f"{'love' if love else 'hate'}.gif"

                if len(subject) < 15:
                    text = f"Scream if you love {subject.replace('\n',' ')}"
                elif len(subject) < 28:
                    text = f"Scream if you love\n{subject.replace('\n',' ')}"
                else:
                    await command_error(interaction, f"Sorry <@{interaction.user.id}>, the thing you love can be at most 27 characters long.", report=False)
                    return
                await interaction.response.defer(thinking=True)

                font_size_original = 30
                try:
                    font = ImageFont.truetype("arial.ttf", font_size_original)
                except OSError:
                    font = ImageFont.load_default(size=font_size_original)

                gif = Image.open(input_gif)
                width, _ = gif.size
                frames = []
                durations = []

                for frame_index in range(gif.n_frames):
                    gif.seek(frame_index)
                    frame = gif.convert("RGBA")
                    draw = ImageDraw.Draw(frame)

                    if not love:
                        draw.rectangle([(0, 60), (width, 120)], fill="white")

                    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=2)
                    text_width = bbox[2] - bbox[0]
                    text_height = bbox[3] - bbox[1]

                    scale_factor = width / text_width * 1.003
                    font_size = int(font_size_original * scale_factor)
                    try:
                        new_font = ImageFont.truetype("arial.ttf", font_size)
                    except OSError:
                        new_font = ImageFont.load_default(size=font_size)

                    bbox = draw.textbbox((0, 0), text, font=new_font, stroke_width=2)
                    text_width = bbox[2] - bbox[0]
                    text_height = bbox[3] - bbox[1]

                    x = (width - text_width) / 2
                    if love:
                        y = 35 - text_height / 2
                    else:
                        y = 90 - text_height / 2

                    draw.text((x, y), text, font=new_font, fill="white", stroke_width=2, stroke_fill="black")

                    easter_eggs = json.load(open("easter_eggs/easter_eggs.json", "r"))
                    for easter_egg in easter_eggs:
                        if easter_egg in subject.lower():
                            img = Image.open('easter_eggs/' + easter_eggs[easter_egg]['image']).convert("RGB")
                            img = img.resize(easter_eggs[easter_egg]['resize']['love' if love else 'hate'], Image.LANCZOS)
                            frame.paste(img, easter_eggs[easter_egg]['position']['love' if love else 'hate'])
                            break

                    frames.append(frame.convert("P", palette=Image.Palette.ADAPTIVE))
                    durations.append(gif.info.get("duration", 100))

                buffer = BytesIO()

                frames[0].save(buffer, format="GIF", save_all=True, append_images=frames[1:], duration=durations, loop=gif.info.get("loop", 0), optimize=False, disposal=2)

                buffer.seek(0)
                del screams
                await command_result(interaction, f"<@{interaction.user.id}> {'loves' if love else "doesn't love"} {subject}!", file=discord.File(buffer, filename="screamifyoulove.gif"), report_to_user_type = 'followup', ephemeral=False)
                return
            embed = discord.Embed()
            embed.set_image(url=screams[lower[subject.lower()]]["Love" if love else "Hate"])
            del screams
            await command_result(interaction, f"<@{interaction.user.id}> {'loves' if love else "doesn't love"} {subject}!", embed=embed, ephemeral=False)

        @self.tree.command(name="punish", description="Punish a user!")
        @discord.app_commands.describe(user="The user to punish")
        @discord.app_commands.describe(reason="You want to punish them because ...")
        async def punish(interaction: discord.Interaction, user: discord.User, reason: str = None):
            if reason and len(reason) > 1500:
                await command_error(interaction, "Reason is too long. Please keep it under 1500 characters.", report=False)
                return
            with open("punishments.json", "r") as f:
                p = json.load(f)

            PLACEHOLDER = re.compile(r"\{(\w+)\}")
            def format_recursive(text, values, max_depth=20):
                for _ in range(max_depth):
                    changed = False
                    def replace(match):
                        nonlocal changed
                        key = match.group(1)
                        if key not in values:
                            return match.group(0)
                        changed = True
                        return str(values[key])
                    new_text = PLACEHOLDER.sub(replace, text)
                    if not changed or new_text == text:
                        return new_text
                    text = new_text
                raise ValueError(
                    f"Maximum template nesting depth ({max_depth}) exceeded. "
                    "Possible circular reference."
                )

            punishment = random.choice(p['templates'])
            source = interaction.user.id
            target = user.id
            if target == DAILYGAMES_BOT_ID:
                target = source
                source = DAILYGAMES_BOT_ID
                reason = f"they tried to punish me{f' because {reason}' if reason else ''}"
            if random.random() < 0.5:
                punishment += " " + random.choice(p['flavors'])
            punishment = format_recursive(punishment, {'actionA': random.choice(p['actionsA']), 'actionB': random.choice(p['actionsB']), 'object': random.choice(p['objects']), 'punishment': random.choice(p['punishments']), 'series': random.choice(p['series']), 'a': f"<@{source}>", 'b': f"<@{target}>"})
            if reason:
                punishment += f", because {reason}"

            punishment += "."
            del p
            await command_result(interaction, punishment, ephemeral=False)

        @self.tree.command(name="slotmachine", description="Spin the slot machine!")
        async def slotmachine(interaction: discord.Interaction):
            emojis = [
                "<:Evan:1314782841229414521>",
                "<:idol:1560456411203371108>",
                "<:logo:1411160574456238090>",
                "<:Thomas:1325912840321630250>",
                "<:michael:1542337310358642758>",
                "<:cooler_michael:1542337348484726805>",
                "<:Zizi:1314781050991280211>",
                "<:pumpkin:1555366731264823357>",
                ":carousel_horse:",
                ":rugby_football:"
            ]
        
            result = " ".join(random.choices(emojis, k=3))
            await command_result(interaction, result, ephemeral=False)

        @self.tree.command(name='count', description='Count')
        async def count(interaction: discord.Interaction):
            channel_id = interaction.channel.id
            if channel_id != COUNT_CHANNEL_ID:
                await command_error(interaction, f"This command can only be used in <#{COUNT_CHANNEL_ID}>.", report=False)
                return
            with sqlite3.connect("DailyGamesPosts.db") as conn:
                cursor = conn.cursor()
                attempts = 0
                while attempts < 8:
                    attempts += 1
                    userid = interaction.user.id
                    latest_count = cursor.execute("SELECT userid, count FROM counts ORDER BY count DESC LIMIT 1").fetchone()
                    if latest_count:
                        if latest_count[0] == userid:
                            await command_error(interaction, f"You were the last person to count, please wait for someone else to count.", report=False)
                            return
                        new_count = latest_count[1] + 1
                    else:
                        new_count = 1
                    cursor.execute("INSERT INTO counts (userid, count) VALUES (?, ?)", (userid, new_count))
                    conn.commit()
                    leaderboard_text = "Count Leaderboard:\n"
                    leaderboard = cursor.execute("SELECT userid, COUNT(*) FROM counts GROUP BY userid ORDER BY COUNT(*) DESC LIMIT 10").fetchall()
                    for user, count in leaderboard:
                        leaderboard_text += f"<@{user}>: {count}\n"
                    leaderboard_comment_id = cursor.execute("SELECT commentid FROM count_leaderboard").fetchone()
                    if leaderboard_comment_id:
                        comment = await interaction.channel.fetch_message(leaderboard_comment_id[0])
                        await comment.edit(content=leaderboard_text, allowed_mentions=discord.AllowedMentions.none())
                    else:
                        comment = await interaction.channel.send(leaderboard_text, allowed_mentions=discord.AllowedMentions.none())
                        cursor.execute("INSERT INTO count_leaderboard (commentid) VALUES (?)", (comment.id,))
                        conn.commit()
                    await command_result(interaction, new_count, ephemeral=False)
                    return
                await command_error(interaction, "Failed to count after 8 attempts.")

        @self.tree.command(name="restart", description="Restart the bot")
        @discord.app_commands.checks.has_role(BOTBOUWER_ROLE_ID)
        async def restart(interaction: discord.Interaction):
            await command_result(interaction, "Restarting the bot in 5 seconds.", report=True)
            await graceful_restart(client)
            await client.close()

        @self.tree.context_menu(name="Remove bot message")
        @discord.app_commands.checks.has_role(BOTBOUWER_ROLE_ID)
        async def removebotmessage(interaction: discord.Interaction, message: discord.Message,):
            try:
                if message.author != client.user:
                    await command_error(interaction, "I can only delete my own messages.", report=False)
                    return
                await message.delete()
                await command_result(interaction, f"Message deleted successfully.\nContent: {message.content}", report=True)
            except Exception as e:
                await command_error(interaction, f"Error deleting message: {e}")

        @self.tree.command(name="talkasbot", description="Talk as the bot")
        @discord.app_commands.describe(message="The message to send as the bot")
        @discord.app_commands.checks.has_role(BOTBOUWER_ROLE_ID)
        async def talkasbot(interaction: discord.Interaction, message: str):
            if len(message) > 2000:
                await command_error(interaction, "Message is too long. Please keep it under 2000 characters.", report=False)
                return
            channel = interaction.channel
            await channel.send(message)
            await command_result(interaction, "Message sent as the bot.")

        @self.tree.command(name="detectad", description="Let me know when you found a reddit post containing an advertisement")
        @discord.app_commands.describe(post_link="The link to the reddit post containing the advertisement")
        @discord.app_commands.checks.has_role(HUMAN_OVERLORD_ROLE_ID)
        async def detectad(interaction: discord.Interaction, post_link: str):
            match = re.search(r'reddit\.com/r/dailygames/comments/([a-z0-9]+)', post_link)
            if not match:
                await command_error(interaction, "Invalid Reddit link format. Please provide a link to a DailyGames reddit post.", report=False)
                return
            postid = match.group(1)

            try:
                post = await self.reddit.submission(postid)
                post_time = post.created_utc
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT timestamp FROM latest_ad")
                    latest_ad_timestamp = cursor.fetchone()[0]
                    if post_time < latest_ad_timestamp:
                        await command_error(interaction, "This post is older than the latest advertisement I have recorded.", report=False)
                        return
                    if post_time == latest_ad_timestamp:
                        await command_error(interaction, "This post was already reported as an advertisement.", report=False)
                        return
                    cursor.execute("UPDATE latest_ad SET timestamp = ?", (post_time,))
                    cursor.execute("DELETE FROM advertisement_messages WHERE timestamp < ?", (datetime.now(UTC_TZ) - timedelta(days=4),))
                    conn.commit()
                delta = int(post_time - latest_ad_timestamp); days, rem = divmod(delta, 24 * 60 * 60); hours, rem = divmod(rem, 60 * 60); minutes, seconds = divmod(rem, 60)
                delta_since_post = int(time.time() - post_time); days_since_post, rem_since_post = divmod(delta_since_post, 24 * 60 * 60); hours_since_post, rem_since_post = divmod(rem_since_post, 60 * 60); minutes_since_post, seconds_since_post = divmod(rem_since_post, 60)
                thread = await self.fetch_channel(ADVERTISEMENT_CHANNEL_ID)
                await thread.send(f"A new advertisement was posted on r/dailygames {int(days_since_post)} days, {int(hours_since_post)} hours, {int(minutes_since_post)} minutes, and {int(seconds_since_post)} seconds ago. It has been {int(days)} days, {int(hours)} hours, {int(minutes)} minutes, and {int(seconds)} seconds since the last one.")
                await command_result(interaction, f"Thank you for reporting the [advertisement]({post_link}). I have recorded it and notified the appropriate channel.", report=True)
            except Exception as e:
                await command_error(interaction, f"An error occurred while processing the advertisement: {e}.")

        @self.tree.command(name="mentionsettings", description="Set your mention settings for bot games")
        @discord.app_commands.describe(mention="Participate in bot game mentions or not")
        async def mentionsettings(interaction: discord.Interaction, mention: bool):
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("INSERT OR REPLACE INTO mention_settings (userid, mention_enabled) VALUES (?, ?)", (interaction.user.id, int(mention)))
                    if not mention:
                        cursor.execute("DELETE FROM hot_potato_active WHERE user_id = ?", (interaction.user.id,))
                    conn.commit()
                await command_result(interaction, f"Your mention settings have been updated to {'participate' if mention else 'not participate'} in bot game mentions.", report=True)
            except Exception as e:
                await command_error(interaction, f"An error occurred while updating your mention settings: {e}.")

        @self.tree.command(name="getsecretsanta", description="Who is your secret santa?")
        async def getsecretsanta(interaction: discord.Interaction):
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT secret_santa_id FROM secret_santa WHERE userid = ?", (interaction.user.id,))
                    result = cursor.fetchone()
                    if result:
                        secret_santa_id = result[0]
                        await command_result(interaction, f"Your secret santa is <@{secret_santa_id}>.")
                    else:
                        await command_error(interaction, "You do not have a secret santa assigned.")
            except Exception as e:
                await command_error(interaction, f"An error occurred while fetching your secret santa: {e}.")

        @self.tree.command(name="splittext", description="Increase the Discord character limit by up to 300%!")
        @discord.app_commands.describe(text="The text to split")
        async def splittext(interaction: discord.Interaction, text: str):
            text = f"<@{interaction.user.id}> says: {text}"
            if len(text) <= 2000:
                await command_result(interaction, text, ephemeral=False)
            else:
                chunks = []
                while len(text) > 2000:
                    split_index_space = text.rfind(' ', 0, 2000)
                    split_index_newline = text.rfind('\n', 0, 2000)
                    split_index = split_index_space if split_index_space - 400 > split_index_newline else split_index_newline
                    if split_index == -1:
                        split_index = 2000
                    chunks.append(text[:split_index])
                    text = text[split_index:].lstrip()
                if text:
                    chunks.append(text)
                for i, chunk in enumerate(chunks, start=1):
                    if i == 1:
                        await command_result(interaction, chunk, ephemeral=False)
                    else:
                        await interaction.channel.send(chunk)

        @self.tree.command(name="rocket", description="When is the next rocket launch?")
        async def rocket(interaction: discord.Interaction):
            await interaction.response.defer()  # Defer the response to give more time for processing
            try:
                response = requests.get("https://fdo.rocketlaunch.live/json/launches/next/")
                response.raise_for_status()  # Raise an error for bad responses
                data = response.json()['result'][0]
                timestamp = data['sort_date']
                code = data['name']
                organisation = data['provider']['name']
                rocket_name = data['vehicle']['name']
                takeoff_location = f"{data['pad']['location']['name']} in {data['pad']['location']['statename']}, {data['pad']['location']['country']}"

                temperatureF = float(data['weather_temp'])
                temperatureC = (temperatureF - 32) * 5 / 9
                condition = str(data['weather_condition'])
                wind_speed_mph = float(data['weather_wind_mph'])
                wind_speed_kmh = wind_speed_mph * 1.609344
                wind_speed_scale = get_beaufort_wind_scale(wind_speed_kmh)
                wind_speed_description = get_beaufort_description(wind_speed_scale)
                
                weather_summary = f"{condition}, Temp: {temperatureF:.1f} ºF/{temperatureC:.1f} ºC, Wind: {wind_speed_description} ({wind_speed_mph:.1f} mph/{wind_speed_kmh:.1f} kmh)"
                description = f"**Next Rocket Launch:** A {organisation} {rocket_name} rocket will launch the {code} mission on <t:{timestamp}:F> (<t:{timestamp}:R>) from {takeoff_location}. Weather conditions at the launch site are expected to be: {weather_summary}."
                await command_result(interaction, description, report_to_user_type = 'followup', ephemeral=False)
            except requests.RequestException as e:
                await command_error(interaction, f"Error fetching rocket launch data: {e}", report_to_user_type = 'followup')

        @self.tree.command(name="roll", description="Roll dice")
        @discord.app_commands.describe(sides="The number of sides on the dice")
        @discord.app_commands.describe(number_of_dice="The number of dice to roll")
        async def roll(interaction: discord.Interaction, sides: int = 6, number_of_dice: int = 1):
            try:
                if sides < 1:
                    await command_error(interaction, "The number of sides must be at least 1.", report=False)
                    return
                if number_of_dice < 1:
                    await command_error(interaction, "The number of dice must be at least 1.", report=False)
                    return
                if number_of_dice > 20:
                    await command_error(interaction, "You can roll a maximum of 20 dice at once.", report=False)
                    return
                results = [random.randint(1, sides) for _ in range(number_of_dice)]
                if number_of_dice == 1:
                    result = results[0]
                    await command_result(interaction, f"You rolled a {result} on a {sides}-sided dice.", ephemeral=False)
                else:
                    results_str = ', '.join(str(r) for r in results)
                    await command_result(interaction, f"You rolled {number_of_dice} dice with {sides} sides: {results_str}. Total: {sum(results)}", ephemeral=False)
            except Exception as e:
                await command_error(interaction, f"An error occurred while rolling the dice: {e}.", report=False)

        @self.tree.command(name="countmessages", description="Count the messages/reactions/substring occurrences in the server/channel before calling this command")
        @discord.app_commands.describe(channel="The channel to count in")
        @discord.app_commands.describe(type="What do you want to count?")
        @discord.app_commands.describe(user="The user to filter by")
        @discord.app_commands.describe(keyword="The substring/reaction to search for")
        @discord.app_commands.choices(type=[
            discord.app_commands.Choice(name="Messages", value="Messages"),
            discord.app_commands.Choice(name="Reactions", value="Reactions"),
            discord.app_commands.Choice(name="Substring", value="Substring")
        ])
        async def countmessages(interaction: discord.Interaction, channel: discord.TextChannel | discord.Thread | discord.VoiceChannel = None, user: discord.User = None, type: str = "Messages", keyword: str = None):
            if type == "Messages" and keyword:
                await command_error(interaction, f"Keyword is not applicable when counting messages. Please leave the keyword field empty.", report=False)
                return
            if (type == "Substring") and not keyword:
                await command_error(interaction, f"Keyword is required when counting substrings. Please provide a keyword.", report=False)
                return
            global counter_commanders
            if counter_commanders.get(interaction.user.id, 0) == 2:
                await command_error(interaction, f"You are already running 2 /countmessages commands. Please wait for one of them to finish before starting a new one.", report=False)
                return
            counter_commanders[interaction.user.id] = counter_commanders.get(interaction.user.id, 0) + 1
            if channel:
                channels = [channel]
            else:
                channels = [c for c in interaction.guild.channels if isinstance(c, (discord.TextChannel, discord.VoiceChannel))]
                channels.extend([c for c in interaction.guild.threads])
            
            total = 0
            total_checked = 0
            channel_str = channel.mention if len(channels) == 1 else "the whole server"
            by_str = f" by {user.mention}" if user else ""
            type_str = type.lower()
            if type_str == 'reactions':
                type_str += ' to messages'
                if keyword:
                    type_str = f"'{keyword}' " + type_str
            elif type_str == 'substring':
                type_str = f"appearances of '{keyword}'"
            await interaction.response.send_message(f"Counting {type_str} in {channel_str}{by_str}.", ephemeral=True)
            progress_message = await interaction.channel.send(f"<@{interaction.user.id}> is counting {type_str} in {channel_str}{by_str}...")
            try:
                for channel in channels:
                    if not channel.permissions_for(interaction.guild.me).read_message_history:
                        continue
                    channel_str = channel.mention if len(channels) == 1 else f"the whole server (currently counting {channel.mention})"
                    await progress_message.edit(content=f"<@{interaction.user.id}> is counting {type_str} in {channel_str}{by_str}: ⏳ Counted **{total:,}** {type_str} so far...")
                    async for message in channel.history(limit=None):
                        if message.created_at >= interaction.created_at or message.id == progress_message.id:
                            continue
                        total_checked += 1
                        if total_checked % 500 == 0:
                            await progress_message.edit(content=f"<@{interaction.user.id}> is counting {type_str} in {channel_str}{by_str}: ⏳ Counted **{total:,}** {type_str} so far...")
                            if restarting:
                                await command_error(interaction, f"<@{interaction.user.id}> is counting {type_str} in {channel_str}{by_str}: ⚠️ Bot is restarting, stopping the count at **{total:,}** {type_str}. Please try again after the bot has restarted.", report_to_user_type='edit', message_to_edit=progress_message)
                                return
                        if type.lower() == "messages":
                            if user:
                                if message.author == user:
                                    total += 1
                            else:
                                total += 1
                        elif type.lower() == "substring":
                            if user:
                                if message.author == user:
                                    total += message.content.lower().count(keyword.lower())
                            else:
                                total += message.content.lower().count(keyword.lower())
                        elif type.lower() == "reactions":
                            if user:
                                for reaction in message.reactions:
                                    async for reactor in reaction.users():
                                        if reactor == user and (keyword is None or str(reaction.emoji) == keyword):
                                            total += 1
                            else:
                                for reaction in message.reactions:
                                    if keyword is None or str(reaction.emoji) == keyword:
                                        total += reaction.count

                channel_str = channel.mention if len(channels) == 1 else "The whole server"
                await command_result(interaction, f"<@{interaction.user.id}> was counting {type_str} in {channel_str}{by_str}: **{total:,}** {type_str} found.", report_to_user_type='edit', message_to_edit=progress_message)
                counter_commanders[interaction.user.id] -= 1
            except Exception as e:
                await command_error(interaction, f"An error occurred while counting {type_str} in {channel_str}{by_str}: {e}.", report_to_user_type='edit', message_to_edit=progress_message)
                counter_commanders[interaction.user.id] -= 1
                return

        @self.tree.command(name="amionline", description="Am I online?")
        async def amionline(interaction: discord.Interaction):
            await command_result(interaction, f"Yes {interaction.user.mention}, you are online!", report=True)

        @self.tree.command(name="reverse", description="Reverse your text")
        @discord.app_commands.describe(text="The text to reverse")
        async def reverse(interaction: discord.Interaction, text: str):
            result = []
            last = 0

            for match in re.finditer(r'<@!?[0-9]+>|<@&[0-9]+>|<#[0-9]+>|<a?:[a-zA-Z0-9_]+:[0-9]+>|<t:[0-9]+(?::[tTdDfFR])?>|@everyone|@here', text):
                result.append(text[last:match.start()][::-1])
                result.append(match.group(0))
                last = match.end()

            result.append(text[last:][::-1])
            result.reverse()
            reversed_text = ''.join(result)
            if len(reversed_text) > 2000:
                await command_error(interaction, "Reversed text is too long. Please keep it under 2000 characters.", report=False)
                return
            await command_result(interaction, reversed_text, ephemeral=False)

        @self.tree.command(name="horoscope", description="Get your daily horoscope")
        @discord.app_commands.autocomplete(sign=autocomplete_horoscope)
        async def horoscope(interaction: discord.Interaction, sign: str):
            if sign.lower() not in ZODIAC_SIGNS:
                await command_error(interaction, f"Invalid zodiac sign. Please choose from: {', '.join(ZODIAC_SIGNS)}", report=False)
                return
            try:
                response = requests.get(f"https://freehoroscopeapi.com/api/v1/get-horoscope/daily?sign={sign.lower()}")
                response.raise_for_status()
                data = response.json()
                horoscope_text = data['data']['horoscope']
                await command_result(interaction, f"**{sign.capitalize()} Horoscope:** {horoscope_text}", ephemeral=False)
            except requests.RequestException as e:
                await command_error(interaction, f"Error fetching horoscope: {e}")

        @self.tree.command(name="imbored", description="Get an activity suggestion to do when you're bored")
        @discord.app_commands.describe(activitytype="Type of activity")
        @discord.app_commands.choices(activitytype=[
            discord.app_commands.Choice(name="Education", value="education"),
            discord.app_commands.Choice(name="Recreational", value="recreational"),
            discord.app_commands.Choice(name="Social", value="social"),
            discord.app_commands.Choice(name="Charity", value="charity"),
            discord.app_commands.Choice(name="Cooking", value="cooking"),
            discord.app_commands.Choice(name="Relaxation", value="relaxation"),
            discord.app_commands.Choice(name="Busywork", value="busywork")
        ])
        @discord.app_commands.describe(participants="Number of participants")
        @discord.app_commands.choices(participants=[
            discord.app_commands.Choice(name="1", value=1),
            discord.app_commands.Choice(name="2", value=2),
            discord.app_commands.Choice(name="3", value=3),
            discord.app_commands.Choice(name="4", value=4),
            discord.app_commands.Choice(name="5", value=5),
            discord.app_commands.Choice(name="6", value=6),
            discord.app_commands.Choice(name="8", value=8)
        ])
        async def im_bored(interaction: discord.Interaction, activitytype: str = None, participants: int = None):
            url = "https://bored-api.appbrewery.com/"
            if activitytype or participants:
                url += 'filter?'
                if activitytype:
                    url += f'type={activitytype}'
                    if participants:
                        url += f'&participants={participants}'
                else:
                    url += f'participants={participants}'
            else:
                url += 'random'
            try:
                response = requests.get(url)
                response.raise_for_status()  # Raise an error for bad responses
                data = response.json()
                if activitytype or participants:
                    data = random.choice(data)
                activity = data['activity']
                participants = f"{data['participants']} participant{'s' if data['participants'] > 1 else ''}"
                accessibility = data['accessibility']
                duration = data['duration']
                kidFriendly = 'kid-friendly' if data['kidFriendly'] else 'not kid-friendly'
                await command_result(interaction, f"You can {activity[0].lower()+activity[1:]}! You can do it with {participants} and has {accessibility[0].lower()+accessibility[1:]}. It takes a few {duration} and is {kidFriendly}.", ephemeral=False)
            except requests.RequestException as e:
                print(f"Error fetching activity: {e}")
                if str(e).startswith("404 Client Error: Not Found for url: "):
                    await command_error(interaction, f"No activities found with the specified criteria (activity type: {activitytype}, participants: {participants}). Please try different options.", report=False)
                else:
                    await command_error(interaction, "Failed to fetch an activity. Please try again later.", report=False)

        @self.tree.command(name="passpotato", description="Pass the hot potato to another user.")
        @discord.app_commands.describe(user="The user to pass the hot potato to.")
        @discord.app_commands.autocomplete(user=autocomplete_hot_potato)
        async def passpotato(interaction: discord.Interaction, user: str):
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='current_user'")
                    current_user = cursor.fetchone()
                    if current_user is None or current_user[0] != interaction.user.id:
                        await command_error(interaction, "You don't have the hot potato!", report=False)
                        return

                    user = interaction.guild.get_member(int(user))
                    if not user:
                        await command_error(interaction, "User not found in this server.", report=False)
                        return
                    
                    if user.id == interaction.user.id:
                        await command_error(interaction, "You cannot pass the hot potato to yourself!", report=False)
                        return

                    available_users = await get_hot_potato_available_users(interaction.user.id)
                    if user.id not in available_users:
                        await command_error(interaction, f"{user.mention} is not eligible to receive the hot potato.", report=False)
                        return

                    cursor.execute("UPDATE hot_potato_parameters SET value=? WHERE parameter='current_user'", (user.id,))
                    conn.commit()

                    thread = await client.fetch_channel(HOT_POTATO_CHANNEL_ID)
                    message_id = cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='message_id'").fetchone()
                    message = await thread.fetch_message(message_id[0])
                    message = await thread.send(f"<@{interaction.user.id}> has given the hot potato to <@{user.id}>. Pass it on to a new user using </passpotato:{HOT_POTATO_COMMAND_ID}> before it explodes!")
                    cursor.execute("UPDATE hot_potato_parameters SET value=? WHERE parameter='message_id'", (message.id,))
                    conn.commit()
                    await command_result(interaction, f"You have successfully passed the hot potato to <@{user.id}>.")
            except Exception as e:
                await command_error(interaction, f"An error occurred while trying to pass the hot potato: {e}")

        @self.tree.command(name="checkpotato", description="What is the current status of the potato?")
        async def checkpotato(interaction: discord.Interaction):
            try:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='next_guess_time'")
                    next_guess_time = cursor.fetchone()
                    cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='earliest_time'")
                    earliest_time = cursor.fetchone()
                    cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='latest_time'")
                    latest_time = cursor.fetchone()
                    cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='end_time'")
                    end_time = cursor.fetchone()
                    if not earliest_time or not latest_time or not earliest_time[0] or not latest_time[0]:
                        await command_error(interaction, "I cannot give you the current status of the hot potato.", report=False)
                        return
                    earliest_time = int(earliest_time[0])
                    latest_time = int(latest_time[0])
                    now = datetime.now().timestamp()
                    if next_guess_time is not None and next_guess_time[0] is not None:
                        if latest_time < now:
                            await command_result(interaction, f"The next hot potato will be given to a random player within a few seconds.", ephemeral=False)
                        elif earliest_time < now:
                            await command_result(interaction, f"The next hot potato will be given to a random player between now and <t:{latest_time}:t> (<t:{latest_time}:R>).", ephemeral=False)
                        else:
                            await command_result(interaction, f"The next hot potato will be given to a random player between <t:{earliest_time}:t> (<t:{earliest_time}:R>) and <t:{latest_time}:t> (<t:{latest_time}:R>).", ephemeral=False)
                    elif end_time is not None and end_time[0] is not None:
                        cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='current_user'")
                        current_user = cursor.fetchone()
                        if latest_time < now:
                            await command_result(interaction, f"<@{current_user[0]}> is currently holding the hot potato. It will explode within a few seconds.", ephemeral=False)
                        elif earliest_time < now:
                            await command_result(interaction, f"<@{current_user[0]}> is currently holding the hot potato. It will explode between now and <t:{latest_time}:t> (<t:{latest_time}:R>). The current explosion risk is {10*60*60/(latest_time - now):.2f} times as high as when the potato was first given.", ephemeral=False)
                        else:
                            await command_result(interaction, f"<@{current_user[0]}> is currently holding the hot potato. It will explode between <t:{earliest_time}:t> (<t:{earliest_time}:R>) and <t:{latest_time}:t> (<t:{latest_time}:R>).", ephemeral=False)
                    else:
                        await command_error(interaction, "I cannot give you the current status of the hot potato.", report=False)
            except Exception as e:
                await command_error(interaction, f"An error occurred while checking the hot potato: {e}")

        @self.tree.command(name="coinflip", description="Flip a coin")
        async def coinflip(interaction: discord.Interaction):
            rand_value = random.random()
            if rand_value < 0.495:
                result = "heads"
            elif rand_value < 0.99:
                result = "tails"
            else:
                result = "its side!"
            await command_result(interaction, f"The coin landed on {result}", ephemeral=False)

        @self.tree.command(name='detectlove', description='Do these two users love each other?')
        @discord.app_commands.describe(user1="The first user")
        @discord.app_commands.describe(user2="The second user")
        async def lovedetect(interaction: discord.Interaction, user1: discord.User, user2: discord.User):
            id_sum = user1.id + user2.id
            days_since_epoch = (discord.utils.utcnow() - discord.utils.snowflake_time(0)).days
            id_sum *= days_since_epoch
            love_percentage = (id_sum % 101)
            if user1.id == user2.id:
                text = f"<@{user1.id}> loves themselves {love_percentage}%!"
            else:
                text = f"<@{user1.id}> and <@{user2.id}> love each other {love_percentage}%!"
            await command_result(interaction, text, ephemeral=False)

        @self.tree.command(name="tarot", description="Draw a tarot card")
        async def tarot(interaction: discord.Interaction):
            await interaction.response.defer()  # Defer the response to allow time for processing
            cards = json.load(open("DailyTarot/DailyTarot.json", "r"))
            card = random.choice(list(cards.keys()))
            image_path = f"DailyTarot/{card}.webp"
            file = discord.File(fp=image_path, filename="tarot_card.webp")
            await command_result(interaction, f"You drew '{card}'.\n\n{cards[card]}", file=file, report_to_user_type='followup')

        @self.tree.command(name="wikipedia", description="Get a random Wikipedia article")
        @discord.app_commands.describe(language="The language edition of Wikipedia to fetch the article from")
        @discord.app_commands.autocomplete(language=wikipedia_language_autocomplete)
        async def wikipedia(interaction: discord.Interaction, language: str = "English"):
            try:
                if not language:
                    language = "English"  # Default to English if no language is provided
                language_code = WIKIPEDIA_LANGUAGES.get(language)
                if not language_code:
                    await command_error(interaction, f"Invalid language selected.", report=False)
                    return

                response = requests.get(f"https://{language_code}.wikipedia.org/w/api.php?action=query&list=random&rnnamespace=0&rnlimit=1&format=json",headers={"User-Agent": "DailyDiscordBot/1.0 (https://github.com/AartvB/DailyDiscord)"})
                response.raise_for_status()  # Raise an error for bad responses
                data = response.json()
                random_article = data['query']['random'][0]
                title = random_article['title']
                url = f"https://{language_code}.wikipedia.org/wiki/{title.replace(' ', '_')}"
                await command_result(interaction, f"Here's a random {f'{language} ' if language else ''}Wikipedia article: {url}", ephemeral=False)
            except Exception as e:
                await command_error(interaction, f"An error occurred while fetching a random Wikipedia article: {e}")

        @self.tree.command(name="wanted", description="Create a wanted poster.")
        @discord.app_commands.describe(user="The user to create a wanted poster for.")
        @discord.app_commands.describe(crime="The crime the user committed.")
        @discord.app_commands.describe(bounty="The bounty on the user's head.")
        async def wanted(interaction: discord.Interaction, user: discord.Member, crime: str, bounty: str):
            bounty = bounty.replace("\n", " ").strip()
            crime = crime.replace("\n", " ").strip()
            if len(bounty) > 15:
                await command_error(interaction, "The bounty text is too long. It can be no more than 15 characters.", report=False)
                return
            if len(crime) > 44:
                await command_error(interaction, "The crime text is too long. It can be no more than 60 characters.", report=False)
                return
            cmap = TTFont("Helldorado-eVrp.ttf").getBestCmap()
            for char in set(crime + bounty):
                if ord(char) not in cmap:
                    await command_error(interaction, f"The character '{char}' is not supported by the font. Please use only supported characters.", report=False)
                    return
            def get_font(size, version='normal'):
                if version == 'bounty':
                    return ImageFont.truetype("Helldorado-eVrp.ttf", size)
                else:
                    return ImageFont.truetype("Nashville-z8w0.ttf", size)

            try:
                await interaction.response.defer()
                width, height = 900, 1200
                img = Image.new("RGB", (width, height), (218, 190, 143))
                pixels = img.load()
                for y in range(height):
                    for x in range(width):
                        noise = random.randint(-15, 15)
                        r, g, b = (218 + noise, 190 + noise, 143 + noise)
                        pixels[x, y] = (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))
                draw = ImageDraw.Draw(img)
                draw.rectangle((25, 25, width - 25, height - 25), outline=(85, 48, 27), width=12)
                draw.rectangle((42, 42, width - 42, height - 42), outline=(120, 75, 40), width=3)
                title_font = get_font(105)
                title = "WANTED"
                bbox = draw.textbbox((0, 0), title, font=title_font)
                title_width = bbox[2] - bbox[0]
                draw.text(((width - title_width) / 2, 65), title, fill=(65, 30, 18), font=title_font)
                subtitle_font = get_font(38)
                subtitle = "DEAD OR ALIVE"
                bbox = draw.textbbox((0, 0), subtitle, font=subtitle_font)
                draw.text(((width - (bbox[2] - bbox[0])) / 2, 180), subtitle, fill=(95, 38, 22), font=subtitle_font)

                avatar_bytes = await user.display_avatar.with_size(512).read()
                avatar = Image.open(BytesIO(avatar_bytes))
                size = 480
                avatar = ImageOps.fit(avatar.convert("RGB"), (size, size))
                gray = ImageOps.grayscale(avatar)
                inverted = ImageOps.invert(gray)
                blurred = inverted.filter(ImageFilter.GaussianBlur(radius=12))
                gray_array = np.asarray(gray, dtype=np.float32)
                blur_array = np.asarray(blurred, dtype=np.float32)
                sketch_array = np.minimum(255, gray_array * 255 / np.maximum(1, 255 - blur_array))
                sketch = Image.fromarray(sketch_array.astype("uint8"))
                sketch = ImageEnhance.Contrast(sketch).enhance(1.5)
                sketch = ImageEnhance.Sharpness(sketch).enhance(2)
                sketch = ImageOps.colorize(sketch, black=(55, 32, 20), white=(224, 199, 155))
                y, x = np.ogrid[:size, :size]
                distance = np.sqrt(((x - size / 2) / (size * 0.64)) ** 2 + ((y - size / 2) / (size * 0.64)) ** 2)
                fade_start = 0.48
                fade_end = 0.95
                mask_array = np.clip((fade_end - distance) / (fade_end - fade_start), 0, 1) ** 3
                mask = Image.fromarray((mask_array * 255).astype("uint8"))
                mask = mask.filter(ImageFilter.GaussianBlur(radius=15))
                sketch.putalpha(mask)
                avatar_x = (width - 480) // 2
                avatar_y = 265
                img.paste(sketch, (avatar_x, avatar_y), sketch)
                
                name_font = get_font(52)
                text_font = get_font(34)

                def centered_text(text, y, font, fill=(65, 30, 18)):
                    bbox = draw.textbbox((0, 0), text, font=font)
                    text_width = bbox[2] - bbox[0]
                    draw.text(((width - text_width) / 2, y), text, fill=fill, font=font)

                centered_text(user.display_name[:25], 760, name_font)
                centered_text("CRIME:", 840, text_font)
                centered_text(crime, 880, get_font(27, 'bounty'))
                centered_text("BOUNTY", 980, text_font, (100, 25, 15))
                centered_text(bounty, 1030, get_font(75, 'bounty'))
                centered_text("BY ORDER OF THE DAILYGAMES SHERIFF", 1120, get_font(23))
                img = img.filter(ImageFilter.GaussianBlur(0.25))
                output = BytesIO()
                img.save(output, format="PNG")
                output.seek(0)

                file = discord.File(output, filename="wanted_poster.png")
                await command_result(interaction, f"{user.mention} is wanted!", file=file, report_to_user_type='followup')
            except Exception as e:
                await command_error(interaction, f"An error occurred while creating the wanted poster: {e}", report_to_user_type='followup')

        @self.tree.command(name="mostlikely", description="Who is most likely to do something?")
        @discord.app_commands.describe(question="Who is the most likely to ...?")
        async def mostlikely(interaction: discord.Interaction, question: str):
            guild = interaction.guild
            with sqlite3.connect("DailyGamesPosts.db") as conn:
                cursor = conn.cursor()
                forbidden_users = cursor.execute("SELECT userid FROM mention_settings WHERE mention_enabled=0").fetchall()
                forbidden_user_ids = [user_id for (user_id,) in forbidden_users]
            members = [member for member in guild.members if not member.bot and member.id not in forbidden_user_ids]
            if not members:
                await command_error(interaction, "No members found in the server.", report=False)
                return
            random.seed(question.lower())
            selected_member = random.choice(members)
            random.seed()
            response_message = f"The most likely person to {question} is {selected_member.mention}."
            await command_result(interaction, response_message, ephemeral=False)

        @self.tree.command(name="whattimeisit", description="What time is it?")
        async def whattimeisit(interaction: discord.Interaction):
            await interaction.response.defer()
            
            cache = geonamescache.GeonamesCache()
            cities = cache.get_cities()
            for i, candidate in enumerate(cities.values()):
                if random.randrange(i + 1) == 0:
                    city = candidate
            country = pycountry.countries.lookup(city["countrycode"])
            current_time = datetime.now(ZoneInfo(city["timezone"]))
            await command_result(interaction, f"The current time in {city['name']}, {country.name} ({country.flag}) is {current_time.strftime('%H:%M:%S')}", report_to_user_type='followup', ephemeral=False)
            del cities
            del cache
            del city
            del candidate
            del country
            garbage_collector.collect()

        @self.tree.command(name="stats", description="Generate stats for someone!")
        @discord.app_commands.describe(user="The user to generate stats for")
        async def stats(interaction: discord.Interaction, user: discord.User = None):
            if user is None:
                user = interaction.user
            percentage_stats = ["Funnyness", "Main Character Energy", "Yap Level", "Delusion", "Cooking Skills", "Hygiene", "Grass Touching", "Productivity", "Diet Quality", "Survival Skills", "Criminal Potential", "Mental Stability", "Violence Level", "Sleep Deprivation", "Internet Addiction", "War Crime Potential", "Can Be Trusted With A Nuclear Weapon", "Chance of Losing A Fight To A Goose", "Chance of Being A Government Experiment", "Yapping Efficiency", "Attention Span", "Drama Attraction", "Overthinking", "Sarcasm Level", "Common Sense", "Navigation Skills", "Alarm Clock Resistance", "Procrastination Rate", "Spawn Rate", "Villain Origin Potential", "Skill Issue Multiplier", "Conspiracy Level", "Unemployment Energy", "Public Menace Rating"]
            range_stats = {"Braincell Count": (0, 1000000), "IQ": (0, 200), "Daily Sleep Hours": (0, 20), "Showers Per Week": (0, 14), "Daily Screen Time (Hours)": (0, 24), "Daily Coffee Intake (Cups)": (0, 20), "Daily Exercise Minutes": (0, 180)}
            all_stats = percentage_stats + list(range_stats.keys())
            stats = random.sample(all_stats, 4)
            embed = discord.Embed(title=f"Stats for {user.display_name}", color=discord.Color.blue())
            for stat in stats:
                random.seed(user.id + hash(stat))
                if stat in range_stats:
                    min_val, max_val = range_stats[stat]
                    embed.add_field(name=stat, value=random.randint(min_val, max_val), inline=True)
                else:
                    embed.add_field(name=stat, value=f"{random.randint(0, 100)}%", inline=True)

            random.seed()
            await command_result(interaction, "", embed=embed, ephemeral=False)

        @self.tree.command(name="cat", description="Give me a cat!")
        async def cat(interaction: discord.Interaction):
            try:
                response = requests.get("https://api.thecatapi.com/v1/images/search")
                response.raise_for_status()
                data = response.json()
                if not data:
                    await command_error(interaction, "No cat image found.")
                    return
                cat_image_url = data[0]["url"]
                cat_fact = requests.get("https://catfact.ninja/fact").json().get("fact", "Here's a cat for you!")
                embed = discord.Embed(color=discord.Color.blue(), description=cat_fact)
                embed.set_image(url=cat_image_url)
                await command_result(interaction, cat_fact, embed=embed, ephemeral=False)
            except requests.RequestException as e:
                await command_error(interaction, "Failed to fetch a cat image. Please try again later.")

        @self.tree.context_menu(name="Vibe check")
        async def vibecheck(interaction: discord.Interaction, message: discord.Message,):
            message_id = message.id
            vibe_score = (message_id % 101)
            await command_result(interaction, f"The vibe score for [this]({message.jump_url}) message is: {vibe_score}%", ephemeral=False)

        @self.tree.command(name="scream", description="Scream!")
        @discord.app_commands.describe(message="The message to scream")
        async def scream(interaction: discord.Interaction, message: str):
            result = f"**{re.sub(r'\*\*(.*?)\*\*', r'\1', message).upper()}**"
            if len(result) > 2000:
                await command_error(interaction, "Message is too long.", report=False)
                return
            await command_result(interaction, result, ephemeral=False)

        @self.tree.command(name="fact", description="Give me a useless fact!")
        async def fact(interaction: discord.Interaction):
            try:
                response = requests.get("https://uselessfacts.jsph.pl/api/v2/facts/random?language=en")
                response.raise_for_status()
                data = response.json()
                if not data:
                    await command_error(interaction, "No useless fact found.")
                    return
                await command_result(interaction, data["text"], ephemeral=False)
            except requests.RequestException as e:
                await command_error(interaction, "Failed to fetch a useless fact. Please try again later.")

        @self.tree.command(name="achievementdescriptions", description="What does this achievement mean?")
        @discord.app_commands.describe(name="The name of the achievement you want to know about.")
        @discord.app_commands.autocomplete(name=achievement_descriptions_autocomplete)
        async def achievementdescriptions(interaction: discord.Interaction, name: str):
            await interaction.response.defer(ephemeral=True)
            user_id = interaction.user.id
            has_achievement = await AM.has_achievement(user_id, name)
            description = AM.achievements.get(name)
            if name not in await AM.get_all_found_achievements() or not description:
                await command_error(interaction, f"No description found for achievement: {name}.", report_to_user_type='followup')
                return

            n_people_with_achievement = await AM.count_users_with_achievement(name)
            total_users = len([member for member in interaction.guild.members if not member.bot])
            if not has_achievement:
                await command_result(interaction, f"You don't have the achievement named {name}, so you can't see its description. {n_people_with_achievement} out of {total_users} users have this achievement.", report_to_user_type='followup')
                return

            await command_result(interaction, f"**{name}**: {description}\n\n{n_people_with_achievement} out of {total_users} users have this achievement.", report=True, report_to_user_type='followup')

        @self.tree.command(name="myachievements", description="Check your achievements.")
        @discord.app_commands.describe(user="The user to check achievements for")
        async def myachievements(interaction: discord.Interaction, user: discord.User = None):
            if user is None:
                user = interaction.user
            if user.bot:
                await command_error(interaction, "Bots don't have achievements.", report=False)
                return
            user_id = user.id
            achievements = await AM.get_user_achievements(user_id)
            if not achievements:
                result = f"You don't have any achievements yet." if user_id == interaction.user.id else f"<@{user_id}> doesn't have any achievements yet."
                await command_error(interaction, result, report=False)
                return
            achievement_list = "\n".join([f"- {achievement} ({await AM.count_users_with_achievement(achievement)} user{'' if await AM.count_users_with_achievement(achievement) == 1 else 's'})" for achievement in achievements])
            total_number_of_achievements = await AM.get_number_of_achievements()
            result = f"You have {len(achievements)}/{total_number_of_achievements} achievements:\n{achievement_list}" if user_id == interaction.user.id else f"<@{user_id}> has {len(achievements)}/{total_number_of_achievements} achievements:\n{achievement_list}"
            await command_result(interaction, result)

        @self.tree.command(name="achievementleaderboard", description="Check the achievement leaderboard.")
        @discord.app_commands.describe(leaderboard_subject="Do you want to list the achievements or the users? (default: users)")
        @discord.app_commands.choices(leaderboard_subject=[
            discord.app_commands.Choice(name="achievements", value="achievements"),
            discord.app_commands.Choice(name="users", value="users"),
        ])
        async def achievementleaderboard(interaction: discord.Interaction, leaderboard_subject: str = "users"):
            await interaction.response.defer()
            if leaderboard_subject == "achievements":
                achievements = await AM.get_all_found_achievements()
                counts = {achievement: await AM.count_users_with_achievement(achievement) for achievement in achievements}
                achievements.sort(key=lambda x: counts[x], reverse=True)
                if not achievements:
                    await command_error(interaction, "No achievements found.", report=False, report_to_user_type='followup')
                    return
                messages = []
                current_message = f"{len(achievements)} achievements found, {await AM.get_number_of_achievements_not_found()} not found.\nTop achievements:\n"
                for achievement in achievements:
                    count = counts[achievement]
                    current_message += f"- {achievement} ({count} user{'' if count == 1 else 's'})\n"
                    if len(current_message) > 1900:
                        messages.append(current_message)
                        current_message = ""
                if current_message:
                    messages.append(current_message)
                await command_result(interaction, messages[0], ephemeral=False, report_to_user_type='followup')
                for message in messages[1:]:
                    await interaction.channel.send(message)
            else:
                users = await AM.get_users_with_achievements()
                counts = {user: len(await AM.get_user_achievements(user)) for user in users}
                users.sort(key=lambda x: counts[x], reverse=True)
                if not users:
                    await command_error(interaction, "No users found.", report=False, report_to_user_type='followup')
                    return
                user_list = "\n".join([f"- {(await client.fetch_user(user)).mention} ({len(await AM.get_user_achievements(user))} achievement{'' if len(await AM.get_user_achievements(user)) == 1 else 's'})" for user in users])
                await command_result(interaction, f"Top users:\n{user_list}", ephemeral=False, allowed_mentions=discord.AllowedMentions(users=False), report_to_user_type='followup')

async def background_task(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    posts = []
                    async for post in client.subreddit.new(limit=20):
                        posts.append(post)
                    for post in reversed(posts):
                        cursor.execute("SELECT COUNT(*) FROM posts WHERE id = ?", (post.id,))
                        linked_to_post = cursor.fetchone()[0] > 0
                        if not linked_to_post and int(post.created_utc) < int(time.time()) - 5*60:
                            message = 'u/{author} has created a new post called "{title}". You can find it here: https://www.reddit.com/r/dailygames/comments/{id}/'.format(author=post.author.name.translate(str.maketrans({'_':  r'\_', '*':  r'\*', '~':  r'\~'})) if post.author else '[deleted]',title=post.title.translate(str.maketrans({'_':  r'\_', '*':  r'\*', '~':  r'\~'})),id=post.id)
        
                            # Detect series
                            cursor.execute("SELECT name FROM series")
                            series_names = [row[0] for row in cursor.fetchall()]
                            matched_series = [series_name for series_name in series_names if series_name.lower() in post.title.lower()]
                            if (len(matched_series) == 0 or len(matched_series) > 1):
                                cursor.execute("INSERT INTO posts (id) VALUES (?)", (post.id,))
                            else:
                                message += f"\nI think it is part of the series named {matched_series[0]}."
                                cursor.execute("INSERT INTO posts (id, seriesname) VALUES (?, ?)", (post.id,matched_series[0]))
                                cursor.execute("SELECT userid FROM subscriptions WHERE LOWER(seriesname) = LOWER(?) AND platform = 'discord'", (matched_series[0],))
                                user_ids = [int(row[0]) for row in cursor.fetchall()]
                                tags = [f"<@{uid}>" for uid in user_ids]
                                if len(tags) > 0:
                                    message += f"\nCircadians subscribed to this DailyGame: " + " ".join(tags)
                            conn.commit()
                            thread = await client.fetch_channel(NEW_POST_CHANNEL_ID)
                            await thread.send(message)
        except Exception as e:
            await task_error('New post link task', str(e))
        await asyncio.sleep(60)

async def process_txt_files(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                filename = 'bot_domain_message.txt'
                if os.path.isfile(filename):
                    with open(filename, 'r', encoding='utf-8') as f:
                        content = f.read()
                    print(f"About to send message to #bot-domain:\n{content}")
                    thread = await client.fetch_channel(BOT_DOMAIN_CHANNEL_ID)
                    # Discord messages have a 2000 character limit
                    for chunk in [content[i:i+2000] for i in range(0, len(content), 2000)]:
                        await thread.send(chunk)
                    os.remove(filename)
        except Exception as e:
            await task_error('Process domain message task', str(e))
        await asyncio.sleep(10)

async def schedule_rugby_matches(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                dr = DailyRugby()
                if not dr.match_is_ongoing():
                    with sqlite3.connect("DailyGamesPosts.db") as dg_conn, sqlite3.connect("rugby.db") as rugby_conn:
                        dg_cur = dg_conn.cursor()
                        rugby_cur = rugby_conn.cursor()

                        stored_matches = dg_cur.execute("SELECT matchname, timestamp FROM rugbymatches").fetchall()
                        scheduled_matches = rugby_cur.execute("SELECT teamA, teamB, timestamp, round FROM scheduled_matches ORDER BY timestamp ASC").fetchall()

                        now = datetime.now(UTC_TZ)
                        if len(scheduled_matches) > 0:
                            current_round = scheduled_matches[0][3]
                            if dr.all_matches_scheduled():
                                updated = False
                                for teamA, teamB, timestamp, _ in scheduled_matches:
                                    match_name = f"{dr.get_country(teamA)} vs {dr.get_country(teamB)}"
                                    if ((match_name, timestamp) not in stored_matches) and (timestamp > now.timestamp()):
                                        print(f"Updating rugby matches: {match_name} at {timestamp}")
                                        dg_cur.execute("INSERT OR REPLACE INTO rugbymatches (matchname, timestamp) VALUES (?, ?)", (match_name, timestamp))
                                        updated = True

                                if updated:
                                    print("Rugby matches updated in DailyGamesPosts.db")
                                    dg_cur.execute("DELETE FROM rugby_messages")
                                    dg_conn.commit()
                                    played_matches = rugby_cur.execute("SELECT teamA, teamB, teamA_points, teamB_points FROM matches WHERE round = ?", (current_round,)).fetchall()
                                    schedule_message = "These are the matches of this round:\n"

                                    played_lookup = {(pm[0], pm[1]): (pm[2], pm[3]) for pm in played_matches}
                                    for teamA, teamB, timestamp, _ in scheduled_matches:
                                        if (teamA, teamB) in played_lookup:
                                            teamA_points, teamB_points = played_lookup[(teamA, teamB)]
                                            schedule_message += f"\nFinal Score: {dr.get_country(teamA)} {teamA_points} - {teamB_points} {dr.get_country(teamB)}"
                                        else:
                                            schedule_message += f"\n{dr.get_country(teamA)} vs {dr.get_country(teamB)} at <t:{timestamp}:f> (<t:{timestamp}:R>)"

                                            game_start = datetime.fromtimestamp(timestamp, tz=UTC_TZ)
                                            if game_start - timedelta(hours=1, minutes=30) > now:
                                                dg_cur.execute("INSERT INTO rugby_messages (scheduled_time, message) VALUES (?, ?)", ((game_start - timedelta(hours=1, minutes=30)).isoformat(),  f"Reminder: {dr.get_country(teamA)} vs {dr.get_country(teamB)} starts in 1 hour and 30 minutes!"))
                                            if game_start - timedelta(minutes=45) > now:
                                                dg_cur.execute("INSERT INTO rugby_messages (scheduled_time, message) VALUES (?, ?)", ((game_start - timedelta(minutes=45)).isoformat(),  f"Reminder: {dr.get_country(teamA)} vs {dr.get_country(teamB)} starts in 45 minutes!"))
                                            if game_start - timedelta(minutes=10) > now:
                                                dg_cur.execute("INSERT INTO rugby_messages (scheduled_time, message) VALUES (?, ?)", ((game_start - timedelta(minutes=10)).isoformat(),  f"Reminder: {dr.get_country(teamA)} vs {dr.get_country(teamB)} starts in 10 minutes!"))
                                    dg_cur.execute("INSERT INTO rugby_messages (scheduled_time, message) VALUES (?, ?)", (now.isoformat(), schedule_message))
                                    dg_conn.commit()
                del dr
        except Exception as e:
            await task_error('Schedule rugby matches task', str(e))
        await asyncio.sleep(60)

async def graceful_restart(client):
    global restarting
    restarting = True
    print("Restart requested.")
    thread = await client.fetch_channel(REPORT_ACTIONS_CHANNEL_ID)
    await thread.send("Restart requested. The bot will restart in 5 seconds.")

    # Wait for running commands
    await asyncio.sleep(5)
    global counter_commanders
    counter_commanders = {}
    await client.reddit.close()
    await client.close()

async def check_memory_status(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                memory_usage = process.memory_info().rss/1024/1024
                if memory_usage > 185:
                    await graceful_restart(client)
                    return
        except Exception as e:
            await task_error('Check memory status task', str(e))
        await asyncio.sleep(300)

async def activate_rugby_report(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                dr = DailyRugby()
                messages = dr.handle_live_match()
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cur = conn.cursor()
                    # Insert into database
                    for scheduled_time, message, query in messages:
                        cur.execute("INSERT INTO rugby_messages (scheduled_time, message, query) VALUES (?, ?, ?)", (scheduled_time, message, query))
                    conn.commit()
                del dr
        except Exception as e:
            await task_error('Process rugby report task', str(e))
        await asyncio.sleep(1)

async def send_rugby_message(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cur = conn.cursor()

                    cur.execute("""
                    SELECT id, message, query
                    FROM rugby_messages
                    WHERE scheduled_time <= ?
                    ORDER BY scheduled_time
                    """, (datetime.now(UTC_TZ).isoformat(),))

                    messages = cur.fetchall()
                    for message_id, message, query in messages:
                        thread = await client.fetch_channel(DAILY_RUGBY_CHANNEL_ID)

                        is_first_reminder = re.match(r"Reminder: (.+) vs (.+) starts in 1 hour and 30 minutes!", message)
                        is_game_start = re.match(r"The game between (.+) and (.+) starts in 1 minute!", message)
                        is_end_of_break = re.match(r"The second half begins in 1 minute!", message)
                        is_end_of_game = re.match(r"The match is over!", message)
                        if is_first_reminder:
                            cur.execute("UPDATE currentmatch SET matchname = ?", (f"{is_first_reminder.group(1)} vs {is_first_reminder.group(2)}",))
                        if is_game_start:
                            cur.execute("UPDATE currentmatch SET matchname = ?", (f"{is_game_start.group(1)} vs {is_game_start.group(2)}",))
                        currentmatch = cur.execute("SELECT matchname FROM currentmatch").fetchone()[0]
                        countryA, countryB = currentmatch.split(" vs ")
                        if is_first_reminder or is_game_start or is_end_of_break or is_end_of_game:
                            cur.execute("SELECT userid FROM rugbymatchsubscriptions WHERE LOWER(matchname) = LOWER(?) OR LOWER(matchname) = LOWER(?) OR LOWER(matchname) = LOWER(?)", (currentmatch, countryA, countryB))
                            user_ids = [int(row[0]) for row in cur.fetchall()]

                            if is_end_of_game:
                                cur.execute("DELETE FROM rugbymatchsubscriptions WHERE LOWER(matchname) = LOWER(?)", (currentmatch,))
                                cur.execute("DELETE FROM rugbymatches WHERE LOWER(matchname) = LOWER(?)", (currentmatch,))

                            tags = list(set([f"<@{uid}>" for uid in user_ids]))
                            if len(tags) > 0:
                                message += f"\nCircadians subscribed to this match: " + " ".join(tags)

                        if len(message) != 0:
                            await thread.send(message)
                        with sqlite3.connect("rugby.db") as rugby_conn:
                            rugby_cur = rugby_conn.cursor()
                            rugby_cur.executescript(query)
                            rugby_conn.commit()
                        cur.execute("DELETE FROM rugby_messages WHERE id = ?", (message_id,))
                        conn.commit()

        except Exception as e:
            await task_error('Send rugby message task', str(e))
        await asyncio.sleep(1)

async def send_daily_date_message(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                today = datetime.now(UTC_TZ).strftime('%d %B')
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT date FROM latest_daily_message")
                    last_date = cursor.fetchone()[0]

                    if today != last_date:
                        response = await asyncio.to_thread(requests.get, ICAL_URL)
                        cal = Calendar.from_ical(response.content)
                        del response

                        print(f"Looking for calendar events on {today}")
                        for component in cal.walk():
                            if component.name == "VEVENT":
                                if component.get('dtstart').dt.strftime('%d %B') == today:
                                    title = component.get('summary')
                                    description = component.get('description')

                                    message = f"Today ({today}) is called {title}.\n\nThis day was named by {description.split('Named by ')[1].strip().split()[0]}"

                                    thread = await client.fetch_channel(DAILY_DATE_CHANNEL_ID)
                                    await thread.send(message)   
                                    cursor.execute("UPDATE latest_daily_message SET date = ?", (today,))             
                                    conn.commit()
                                    break
        except Exception as e:
            await task_error('Send daily date message task', str(e))
        await asyncio.sleep(60)

async def send_latest_xkcd(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    latest_posted_comic = cursor.execute("SELECT MAX(comic_number) FROM latest_xkcd").fetchone()
                    latest_posted_comic_number = latest_posted_comic[0] if latest_posted_comic else 0
                    response = await asyncio.to_thread(requests.get, "https://xkcd.com/info.0.json")
                    response.raise_for_status()
                    latest_comic_data = response.json()
                    latest_comic_number = latest_comic_data['num']
                    if latest_comic_number > latest_posted_comic_number:
                        channel = client.get_channel(DAILY_XKCD_CHANNEL_ID)
                        comic_title = latest_comic_data['title']
                        comic_img_url = latest_comic_data['img']

                        embed = discord.Embed(title=comic_title, color=discord.Color.blue(), description=f"A new XKCD comic has been published!")
                        embed.set_image(url=comic_img_url)
                        await channel.send(embed=embed)

                        cursor.execute("INSERT OR REPLACE INTO latest_xkcd (comic_number) VALUES (?)", (latest_comic_number,))
                        conn.commit()
                        thread = await client.fetch_channel(REPORT_ACTIONS_CHANNEL_ID)
                        await thread.send(f"The latest posted XKCD comic was {latest_posted_comic_number}. I found a new one, which is comic number {latest_comic_number}. I have posted it.")
        except Exception as e:
            await task_error('Send latest xkcd comic task', str(e))
        await asyncio.sleep(60)
        
async def hot_potato(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                now = datetime.now()
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='next_guess_time'")
                    next_guess_time = cursor.fetchone()
                    cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='end_time'")
                    end_time = cursor.fetchone()
                    if next_guess_time is not None and next_guess_time[0] is not None and next_guess_time[0] <= now.timestamp():
                        user = random.choice(await get_hot_potato_available_users())
                        end_time = (now + timedelta(seconds=random.randint(60*60*10, 60*60*20))).timestamp()
                        cursor.execute("DELETE FROM hot_potato_parameters")
                        cursor.execute("INSERT INTO hot_potato_parameters (parameter, value) VALUES ('end_time', ?)", (end_time,))
                        cursor.execute("INSERT INTO hot_potato_parameters (parameter, value) VALUES ('next_guess_time', ?)", (None,))
                        cursor.execute("INSERT INTO hot_potato_parameters (parameter, value) VALUES ('current_user', ?)", (user,))
                        conn.commit()
                        thread = await client.fetch_channel(HOT_POTATO_CHANNEL_ID)
                        early_time = int((now + timedelta(seconds=60*60*10)).timestamp())
                        late_time = int((now + timedelta(seconds=60*60*20)).timestamp())
                        message = await thread.send(f"<@{user}> has the hot potato! Pass it on to a new user using </passpotato:{HOT_POTATO_COMMAND_ID}> before it explodes! It will explode between <t:{early_time}:t> (<t:{early_time}:R>) and <t:{late_time}:t> (<t:{late_time}:R>).")
                        cursor.execute("INSERT INTO hot_potato_parameters (parameter, value) VALUES ('message_id', ?)", (message.id,))
                        cursor.execute("INSERT INTO hot_potato_parameters (parameter, value) VALUES ('earliest_time', ?)", (early_time,))
                        cursor.execute("INSERT INTO hot_potato_parameters (parameter, value) VALUES ('latest_time', ?)", (late_time,))
                        conn.commit()
                    elif end_time is not None and end_time[0] is not None and end_time[0] <= now.timestamp():
                        cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='current_user'")
                        current_user = cursor.fetchone()
                        cursor.execute("DELETE FROM hot_potato_active WHERE user_id=?", (current_user[0],))
                        cursor.execute("UPDATE hot_potato_parameters SET value = NULL WHERE parameter='current_user'")
                        conn.commit()
                        thread = await client.fetch_channel(HOT_POTATO_CHANNEL_ID)
                        message_id = cursor.execute("SELECT value FROM hot_potato_parameters WHERE parameter='message_id'").fetchone()
                        message = await thread.fetch_message(message_id[0])
                        # await message.delete()
                        text = f"The potato exploded while <@{current_user[0]}> had it! They are eliminated from the game."
                        await thread.send(text)
                        players_left = await get_hot_potato_available_users()
                        if len(players_left) == 1:
                            winner = players_left[0]
                            text = f"\n\n<@{winner}> is the last player standing and wins the hot potato game!"
                            isWinner = cursor.execute("SELECT user_id FROM hot_potato_winners WHERE user_id=?", (winner,)).fetchone()
                            if isWinner is None:
                                cursor.execute("INSERT INTO hot_potato_winners (user_id, win_time) VALUES (?, ?)", (winner, 1))
                            else:
                                cursor.execute("UPDATE hot_potato_winners SET win_time = win_time + 1 WHERE user_id=?", (winner,))
                            cursor.execute("DELETE FROM hot_potato_active")
                            guild = client.get_guild(DAILY_GAMES_ID)
                            guild_users = [member async for member in guild.fetch_members()]
                            users_in_guild = [member.id for member in guild_users if not member.bot]
                            users_not_mentioned = cursor.execute("SELECT userid FROM mention_settings WHERE mention_enabled=0").fetchall()
                            players = [user_id for user_id in users_in_guild if user_id not in [u[0] for u in users_not_mentioned]]
                            for user_id in players:
                                cursor.execute("INSERT OR IGNORE INTO hot_potato_active (user_id) VALUES (?)", (user_id,))
                            winners = cursor.execute("SELECT user_id, win_time FROM hot_potato_winners ORDER BY win_time DESC").fetchall()
                            text += f"\n\nWinner leaderboard:\n{'\n'.join([f'<@{user_id}>: {win_time} wins' for user_id, win_time in winners])}"
                        else:
                            text = f"{len(players_left)} players left: {', '.join([f'<@{user_id}>' for user_id in players_left])}"
                        await thread.send(text, allowed_mentions=discord.AllowedMentions(users=False))
                        next_guess_time = (now + timedelta(seconds=random.randint(60*60*10, 60*60*20))).timestamp()
                        cursor.execute("DELETE FROM hot_potato_parameters")
                        cursor.execute("INSERT OR REPLACE INTO hot_potato_parameters (parameter, value) VALUES ('next_guess_time', ?)", (next_guess_time,))
                        conn.commit()
                        early_time = int((now + timedelta(seconds=60*60*10)).timestamp())
                        late_time = int((now + timedelta(seconds=60*60*20)).timestamp())
                        await thread.send(f"The next potato will be given to a random player between <t:{early_time}:t> (<t:{early_time}:R>) and <t:{late_time}:t> (<t:{late_time}:R>).")
                        cursor.execute("INSERT INTO hot_potato_parameters (parameter, value) VALUES ('earliest_time', ?)", (early_time,))
                        cursor.execute("INSERT INTO hot_potato_parameters (parameter, value) VALUES ('latest_time', ?)", (late_time,))
                        conn.commit()
        except Exception as e:
            await task_error('Hot potato task', str(e))
        await asyncio.sleep(60)

async def start_guess_sequence(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            global restarting
            if not restarting:
                now = datetime.now()
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='next_guess_time'")
                    next_guess_time = cursor.fetchone()
                    if next_guess_time[0] is None:
                        message_id = cursor.execute("SELECT value FROM number_guess_parameters WHERE parameter='message_id'").fetchone()[0]
                        if message_id:
                            try:
                                thread = await client.fetch_channel(NUMBER_GUESS_CHANNEL_ID)
                                message = await thread.fetch_message(message_id)
                                await message.edit(content=get_guess_message(), allowed_mentions=discord.AllowedMentions.none())
                            except discord.NotFound:
                                print(f"Message with ID {message_id[0]} not found. It may have been deleted.")
                    elif next_guess_time[0] <= now.timestamp():
                        start_number = random.randint(1, 939)
                        n_numbers = random.randint(30, 60)
                        end_number = start_number + n_numbers
                        correct_number = random.randint(start_number, end_number)
                        cursor.execute("DELETE FROM number_guess_parameters")
                        cursor.execute("INSERT INTO number_guess_parameters (parameter, value) VALUES ('start_number', ?)", (start_number,))
                        cursor.execute("INSERT INTO number_guess_parameters (parameter, value) VALUES ('end_number', ?)", (end_number,))
                        cursor.execute("INSERT INTO number_guess_parameters (parameter, value) VALUES ('correct_number', ?)", (correct_number,))
                        cursor.execute("INSERT INTO number_guess_parameters (parameter, value) VALUES ('next_guess_time', ?)", (None,))
                        conn.commit()
                        thread = await client.fetch_channel(NUMBER_GUESS_CHANNEL_ID)
                        view = GuessNumberView(thread)
                        message = await thread.send(get_guess_message(), view=view, allowed_mentions=discord.AllowedMentions.none())
                        cursor.execute("INSERT INTO number_guess_parameters (parameter, value) VALUES ('message_id', ?)", (message.id,))
                        conn.commit()
        except Exception as e:
            await task_error('Start guess sequence task', str(e))
        await asyncio.sleep(60)

async def background_achievement_task(client):
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            await AM.passive_achievement_check(UTC_TZ)
        except Exception as e:
            if str(e) == "name 'AM' is not defined":
                print("AchievementManager is not defined yet. Skipping this iteration.")
            else:
                await task_error("background_achievement_task", str(e))
        await asyncio.sleep(3600)  # Check every hour

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.reactions = True
client = MyClient(intents=intents)

@client.event
async def on_ready():
    global AM
    AM = AchievementManager(client)
    await AM.initialize()

    setup_database()
    print(f'Logged in as {client.user} (ID: {client.user.id})')

    global WIKIPEDIA_LANGUAGES
    WIKIPEDIA_LANGUAGES = await get_wikipedia_languages()

    advertisement_channel = await client.fetch_channel(ADVERTISEMENT_CHANNEL_ID)
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        async for message in advertisement_channel.history(limit=None):
            message_stored = cursor.execute("SELECT COUNT(*) FROM advertisement_messages WHERE id = ?", (message.id,)).fetchone()[0] > 0
            if message_stored or message.created_at < datetime.now(UTC_TZ) - timedelta(days=4):
                break
            if message.author.id != client.user.id:
                cursor.execute("INSERT OR IGNORE INTO advertisement_messages (id, author_id, content, timestamp) VALUES (?, ?, ?, ?)", (message.id, message.author.id, message.content, message.created_at))
        conn.commit()

    potato_channel = await client.fetch_channel(HOT_POTATO_CHANNEL_ID)
    with sqlite3.connect("DailyGamesPosts.db") as conn:
        cursor = conn.cursor()
        async for message in potato_channel.history(limit=None):
            message_stored = cursor.execute("SELECT COUNT(*) FROM potato_reactions WHERE message_id = ?", (message.id,)).fetchone()[0] > 0
            if message_stored:
                break
            await message.add_reaction("🥔")
            cursor.execute("INSERT INTO potato_reactions (message_id) VALUES (?)", (message.id,))
        conn.commit()

    await client.tree.sync()
    print("Slash commands synced globally.")

    print("Registered slash commands:")
    commands = await client.tree.fetch_commands()
#    for cmd in commands:
#        print(f"- </{cmd.name}:{cmd.id}>: {cmd.description}")
    print("These were all of the registered slash commands.")

    thread = await client.fetch_channel(REPORT_STATUS_CHANNEL_ID)
    await thread.send(f"Bot has (re)started successfully.")
    thread = await client.fetch_channel(REPORT_ACTIONS_CHANNEL_ID)
    await thread.send(f"Bot has (re)started successfully.")

    print('Guilds the bot is in:')
    for guild in client.guilds:
        client.tree.clear_commands(guild=guild)  # Clear global commands
        await client.tree.sync(guild=guild)  # Sync to clear guild-specific commands
        print(f"- {guild.name} (ID: {guild.id})")

@client.event
async def on_message(message):
    if message.channel.id == int(ADVERTISEMENT_CHANNEL_ID):
        with sqlite3.connect("DailyGamesPosts.db") as conn:
            cursor = conn.cursor()
            if message.author.id != client.user.id:
                cursor.execute("INSERT OR IGNORE INTO advertisement_messages (id, author_id, content, timestamp) VALUES (?, ?, ?, ?)", (message.id, message.author.id, message.content, message.created_at))
            conn.commit()
    if message.channel.id == int(HOT_POTATO_CHANNEL_ID):
        with sqlite3.connect("DailyGamesPosts.db") as conn:
            cursor = conn.cursor()
            has_reacted = cursor.execute("SELECT COUNT(*) FROM potato_reactions WHERE message_id = ?", (message.id,)).fetchone()[0] > 0
            if not has_reacted:
                await message.add_reaction("🥔")
                cursor.execute("INSERT INTO potato_reactions (message_id) VALUES (?)", (message.id,))
            conn.commit()
    if not message.author.bot and message.guild and message.guild.id == DAILY_GAMES_ID:
        await AM.on_message(message)

@client.event
async def on_thread_create(thread):
    if not thread.owner.bot and thread.guild and thread.guild.id == DAILY_GAMES_ID:
        await AM.on_thread_create(thread)

@client.event
async def on_raw_message_delete(payload):
    if payload.channel_id == int(ADVERTISEMENT_CHANNEL_ID):
        message = payload.cached_message
        if message:
            author_id = message.author.id
            content = message.content
        else:
            with sqlite3.connect("DailyGamesPosts.db") as conn:
                cursor = conn.cursor()
                row = cursor.execute("SELECT author_id, content FROM advertisement_messages WHERE id = ?", (payload.message_id,)).fetchone()
                if row:
                    author_id, content = row
                else:
                    author_id = None
                    content = None
        if author_id and content:
            if author_id != client.user.id:
                if message:
                    await message.channel.send(f"<@{author_id}> is trying to cheat! They removed a message with content: '{content}'.")
                else:
                    await client.get_channel(payload.channel_id).send(f"<@{author_id}> is trying to cheat! They removed a message with content: '{content}'.")
        else:
            reporting_thread = await client.fetch_channel(REPORT_ACTIONS_CHANNEL_ID)
            await reporting_thread.send(f"Someone is trying to cheat! They removed a message in <#{payload.channel_id}> but the content was not cached nor stored.")
    
@client.event
async def on_raw_message_edit(payload):
    if payload.channel_id == int(ADVERTISEMENT_CHANNEL_ID):
        old_message = payload.cached_message
        new_message = payload.message
        author_id = new_message.author.id
        if new_message.author.id != client.user.id:
            if old_message:
                old_content = old_message.content
            else:
                with sqlite3.connect("DailyGamesPosts.db") as conn:
                    cursor = conn.cursor()
                    row = cursor.execute("SELECT content FROM advertisement_messages WHERE id = ?", (payload.message_id,)).fetchone()
                    if row:
                        old_content = row[0]
                    else:
                        old_content = None
            if old_content:
                if author_id != client.user.id:
                    try:
                        await new_message.reply(f"<@{author_id}> is trying to cheat! They edited this message! It originally said: '{old_content}'.")
                    except discord.NotFound:
                        await new_message.channel.send(f"<@{author_id}> is trying to cheat! They edited a message that originally said: '{old_content}'. The new content is '{new_message.content}'")
            else:
                if author_id != client.user.id:
                    try:
                        await new_message.reply(f"<@{author_id}> is trying to cheat! They edited this message but the original content was not cached.")
                    except discord.NotFound:
                        await new_message.channel.send(f"<@{author_id}> is trying to cheat! They edited a message but the original content was not cached. The new content is '{new_message.content}'")

@client.event
async def on_raw_reaction_add(payload):
    if not payload.member.bot and payload.guild_id and payload.guild_id == DAILY_GAMES_ID:
        await AM.on_raw_reaction_add(payload)

client.run(TOKEN)