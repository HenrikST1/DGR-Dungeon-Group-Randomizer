# pip install -U "discord.py>=2.4"
# Works in multiple servers. Panels are per-channel and stay where /randomize was used.


from __future__ import annotations
import os, random, traceback
from dataclasses import dataclass, field
from typing import Dict, Set, List, Optional, Tuple
from dotenv import load_dotenv; load_dotenv()
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name('.env'))

token = os.getenv("BOT_TOKEN")
if not token:
    raise RuntimeError("BOT_TOKEN is missing. Set it in .env or env vars.")

import discord
from discord import app_commands
from discord.ext import commands

ROLES = ["Leader", "DPS", "Healer", "Tank"]

# Per-channel ephemeral status message for each user (so we can edit it instead of re-sending)
EPHEMERAL_STATUS: dict[tuple[int, int], int] = {}   # (channel_id, user_id) -> webhook message id

ROLE_EMOJIS = {"Leader": "👑", "DPS": "⚔️", "Healer": "💊", "Tank": "🛡️"}

FAKE_NAMES = [
    "Thrall","Jaina","Malfurion","Illidan","Sylvanas","Tyrande","Cenarius","Anduin",
    "Varian","Bolvar","Arthas","Kael'thas","Kel'Thuzad","Gul'dan","Vol'jin","Baine",
    "Cairne","Rexxar","Velen","Medivh","Grommash","Rokhan","Zul'jin","Nazgrel",
    "Kargath","Hakkar","Drek'thar","Gallywix","Lor'themar","Muradin","Magni","Alleria",
    "Turalyon","Valeera","Maiev","Khaz'goroth","Vashj","Anub'arak","Saurfang","Garona",
    "Kil'jaeden","Uther","Yrel","Nozdormu","Alexstrasza","Murozond","Onyxia","Ragnaros"
]

TEAM_ADJS = [
    "Feral","Arcane","Stoic","Iron","Stormforged","Shadowed","Radiant","Mythic",
    "Runic","Titanforged","Felbound","Netherborn","Frosted","Molten","Primal","Wild",
    "Forsaken","Ancient","Infernal","Twilight","Ebon","Obsidian","Sacred","Profane",
    "Chaotic","Warped","Forgotten","Cursed","Blessed","Immortal","Vile","Grim",
    "Critting","Overtuned","Nerfed","Buffed","Patchday","Laggy","Desynced","Scuffed",
    "Sweaty","Yeeted","Budget","Greasy","Crusty","Thirsty","Rubberbanding","Janky",
    "Bugged","Dopey","Omega","Giga","Tiny","Mega","Classic","Retail","Wrathful",
    "Shadowlands","Dragonflight","Prepatch","Beta-Tested","Unsubbed","Lootless",
    "Grilling","Bearded","Balding","Dadbod","Clever","Stout","Chubby","Hungry",
    "Overcaffeinated","Sleepy","Exhausted","SoccerDad","Suburban","Minivan","Boomer",
    "Angry","Drunken","Gigachad","Holy","Blessed","Sinful","Divorced","Alimony-Forged",
    "Meme-Loving","Horny-Toad","Friday-Night","Unholy","Midlife","Patchy","Sweaty-Palmed",
]
TEAM_NOUNS = [
    "Dragons","Titans","Wolves","Owls","Ravens","Sentinels","Wardens","Seafarers",
    "Hammers","Knights","Raiders","Berserkers","Paladins","Shamans","Druids","Necromancers",
    "Warlocks","Liches","Phantoms","Demons","Angels","Seraphs","Juggernauts","Warlords",
    "Hunters","Gladiators","Guardians","Giants","Reavers","Slayers","Raidbosses",
    "Murlocs","Kobolds","Gnolls","Ogres","Voidlings","Tinkers","Raidbots","Elves","Orcs",
    "Hobbits","Goblins","Tauren","Pandaren","Boomkins","Felhunters","Critters","ChickenMounts",
    "Dungeoneers","Wipe-Causers","LootWhores","AFKers","Pullers","DPSmeters","Healers",
    "Bubble-Hearths","OldGods","Tentacles","Trashpacks","Adds","Greens","Whelps","EnrageTimers",
    "Boomers","Gamers","Divorcés","Stepdads","Uncles","Minivans","Grillers","Sausages",
    "Meatballs","Papas","Baldies","Beards","Dadsquads","Beerguts","Chuggers","Lawnmowers",
    "GardenGnomes","Thermostats","RemoteHoarders","TaxEvaders","Pensioners","Couchers",
    "Snacklords","PizzaPockets","LateFees","Lagspikes","WiFi-Leechers","BabyBjorns",
]
TEAM_FORMATS = [
    "{adj} {noun}",
    "The {adj} {noun}",
    "The {noun} of {adj}",
    "{adj}-{noun}",
    "{adj}’s {noun}",
    "Clan {noun}",
    "Order of the {adj} {noun}"
]

# ---------------------- Data models / state ----------------------

@dataclass
class Signup:
    user_id: int
    display: str
    roles: Set[str] = field(default_factory=set)

@dataclass
class PanelState:
    guild_id: int
    channel_id: int
    message_id: int
    signups: Dict[int, Signup] = field(default_factory=dict)
    locked: bool = False
    owner_id: Optional[int] = None  # organizer for this channel's panel

    teams_snapshot: List[List[Signup]] = field(default_factory=list)
    team_names: List[str] = field(default_factory=list)
    priority_queue: List[Signup] = field(default_factory=list)
    posted_team_message_ids: List[int] = field(default_factory=list)
    team_assignments: List[Dict[str, List[int] | int]] = field(default_factory=list)

    def snapshot_counts(self) -> Dict[str, int]:
        counts = {r: 0 for r in ROLES}
        for s in self.signups.values():
            for r in s.roles:
                counts[r] += 1
        return counts

# In-memory: message_id -> panel AND channel_id -> message_id
PANELS: Dict[int, PanelState] = {}
ACTIVE_PANEL_BY_CHANNEL: Dict[int, int] = {}

# ---------------------- Helpers ----------------------

def render_user_roles_line(s: Optional[Signup]) -> str:
    if not s or not s.roles:
        return "You're not signed up yet. Click the buttons to add a role."
    parts = []
    if "Leader" in s.roles: parts.append("👑 Leader")
    if "Tank"   in s.roles: parts.append("🛡️ Tank")
    if "Healer" in s.roles: parts.append("💊 Healer")
    if "DPS"    in s.roles: parts.append("⚔️ DPS")
    return "You're signed up as: " + ", ".join(parts) + "."

def bot_has_perms_here(ch: discord.TextChannel, bot_member: discord.Member) -> bool:
    p = ch.permissions_for(bot_member)
    return p.view_channel and p.send_messages and p.embed_links and p.read_message_history

def only_owner(interaction: discord.Interaction, panel: PanelState) -> bool:
    return panel.owner_id is not None and interaction.user.id == panel.owner_id

def team_shortfall(panel: PanelState) -> Optional[str]:
    counts = panel.snapshot_counts()
    missing: List[str] = []

    playable = [s for s in panel.signups.values() if {"Tank", "Healer", "DPS"} & s.roles]
    if len(playable) < 5:
        missing.append("at least **5 players** who selected Tank/Healer/DPS")

    if counts.get("Tank", 0) < 1:
        missing.append("**1 Tank**")
    if counts.get("Healer", 0) < 1:
        missing.append("**1 Healer**")
    if counts.get("DPS", 0) < 3:
        need = 3 - counts.get("DPS", 0)
        missing.append(f"**{max(need,1)} more DPS**")

    leaders_playable = sum(
        1 for s in panel.signups.values()
        if "Leader" in s.roles and (("Tank" in s.roles) or ("Healer" in s.roles) or ("DPS" in s.roles))
    )
    if leaders_playable < 1:
        missing.append("**a Leader** (who is also Tank/Healer/DPS)")

    if missing:
        return "Can't form a full team yet — need " + ", ".join(missing) + "."
    return None

# ---------------------- UI ----------------------

class SignupView(discord.ui.View):
    def __init__(self, panel_state: PanelState, *, timeout: Optional[float] = None):
        super().__init__(timeout=timeout)
        self.panel_state = panel_state

    # Role toggles (anyone)
    @discord.ui.button(label="Leader", custom_id="mm_role_leader", style=discord.ButtonStyle.secondary, emoji=ROLE_EMOJIS["Leader"])
    async def leader_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        await toggle_role(interaction, self.panel_state, "Leader")

    @discord.ui.button(label="DPS", custom_id="mm_role_dps", style=discord.ButtonStyle.secondary, emoji=ROLE_EMOJIS["DPS"])
    async def dps_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        await toggle_role(interaction, self.panel_state, "DPS")

    @discord.ui.button(label="Healer", custom_id="mm_role_healer", style=discord.ButtonStyle.secondary, emoji=ROLE_EMOJIS["Healer"])
    async def healer_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        await toggle_role(interaction, self.panel_state, "Healer")

    @discord.ui.button(label="Tank", custom_id="mm_role_tank", style=discord.ButtonStyle.secondary, emoji=ROLE_EMOJIS["Tank"])
    async def tank_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        await toggle_role(interaction, self.panel_state, "Tank")

    @discord.ui.button(label="Leave", custom_id="mm_leave", style=discord.ButtonStyle.danger)
    async def leave_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        uid = interaction.user.id
        self.panel_state.signups.pop(uid, None)
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True, thinking=False)
        except Exception:
            pass
        await refresh_panel(interaction.client, self.panel_state)

    # Organizer-locked controls
    @discord.ui.button(label="Randomize", custom_id="mm_randomize", style=discord.ButtonStyle.success, emoji="🎲")
    async def randomize_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not only_owner(interaction, self.panel_state):
            return await interaction.response.send_message("Only the organizer can reroll.", ephemeral=True)
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True, thinking=False)
        except Exception:
            pass

        await delete_previous_team_posts(interaction, self.panel_state)

        teams, team_names, priority, assignments = make_teams(self.panel_state)
        self.panel_state.teams_snapshot = teams
        self.panel_state.team_names = team_names
        self.panel_state.priority_queue = priority
        self.panel_state.team_assignments = assignments

        embed = build_panel_embed(self.panel_state, teams=teams, team_names=team_names,
                                  priority=priority, assignments=assignments)
        try:
            channel = interaction.client.get_channel(self.panel_state.channel_id)
            msg = await channel.fetch_message(self.panel_state.message_id)
            await msg.edit(embed=embed, view=self)
        except discord.HTTPException:
            pass

    @discord.ui.button(label="Confirm teams", custom_id="mm_confirm", style=discord.ButtonStyle.primary, emoji="✅")
    async def confirm_button(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not only_owner(interaction, self.panel_state):
            return await interaction.response.send_message("Only the organizer can confirm & post.", ephemeral=True)
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True, thinking=False)
        except Exception:
            pass

        if not self.panel_state.teams_snapshot:
            teams, team_names, priority, assignments = make_teams(self.panel_state)
            self.panel_state.teams_snapshot = teams
            self.panel_state.team_names = team_names
            self.panel_state.priority_queue = priority
            self.panel_state.team_assignments = assignments

        if not self.panel_state.teams_snapshot:
            reason = team_shortfall(self.panel_state) or "Not enough eligible signups yet."
            return await interaction.followup.send(reason, ephemeral=True)

        channel = interaction.channel if isinstance(interaction.channel, discord.TextChannel) else interaction.client.get_channel(self.panel_state.channel_id)

        await delete_previous_team_posts(interaction, self.panel_state)

        final_embed = build_panel_embed(
            self.panel_state,
            teams=self.panel_state.teams_snapshot,
            team_names=self.panel_state.team_names,
            priority=self.panel_state.priority_queue,
            assignments=self.panel_state.team_assignments,
        )
        final_embed.title = "Dungeon Group Randomizer - Teams!"
        final_embed.color = discord.Color.green()

        sent = await channel.send(embed=final_embed, delete_after=43200)  # 12h
        self.panel_state.posted_team_message_ids.append(sent.id)

# ---------------------- Core actions ----------------------

async def toggle_role(interaction: discord.Interaction, panel: PanelState, role: str):
    if panel.locked:
        return await interaction.response.send_message("Signups are locked.", ephemeral=True)

    uid = interaction.user.id
    disp = interaction.user.mention
    s = panel.signups.get(uid) or Signup(user_id=uid, display=disp)

    if role in s.roles:
        s.roles.remove(role)
    else:
        s.roles.add(role)

    if s.roles:
        panel.signups[uid] = s
    else:
        panel.signups.pop(uid, None)

    new_embed = build_panel_embed(panel)
    new_view = SignupView(panel)

    try:
        if not interaction.response.is_done():
            await interaction.response.edit_message(embed=new_embed, view=new_view)
        else:
            await interaction.message.edit(embed=new_embed, view=new_view)
    except Exception:
        try:
            channel = interaction.client.get_channel(panel.channel_id)
            if channel:
                msg = await channel.fetch_message(panel.message_id)
                await msg.edit(embed=new_embed, view=new_view)
        except Exception:
            pass

    try:
        status_text = render_user_roles_line(panel.signups.get(uid))
        key = (panel.channel_id, uid)

        if key in EPHEMERAL_STATUS:
            msg_id = EPHEMERAL_STATUS[key]
            try:
                await interaction.followup.edit_message(message_id=msg_id, content=status_text)
            except discord.NotFound:
                m = await interaction.followup.send(status_text, ephemeral=True)
                EPHEMERAL_STATUS[key] = m.id
        else:
            m = await interaction.followup.send(status_text, ephemeral=True)
            EPHEMERAL_STATUS[key] = m.id
    except Exception:
        pass

async def delete_previous_team_posts(interaction: discord.Interaction, panel: PanelState):
    if not panel.posted_team_message_ids:
        return
    ch = interaction.channel if isinstance(interaction.channel, discord.TextChannel) else interaction.guild.get_channel(panel.channel_id)
    if ch:
        for mid in panel.posted_team_message_ids:
            try:
                m = await ch.fetch_message(mid)
                await m.delete()
            except Exception:
                pass
    panel.posted_team_message_ids.clear()

def make_teams(panel: PanelState) -> Tuple[List[List[Signup]], List[str], List[Signup], List[Dict[str, List[int] | int]]]:
    """Form as many full teams as possible while minimizing the priority queue."""
    users = list(panel.signups.values())
    random.shuffle(users)

    playable = [u for u in users if {"Tank","Healer","DPS"} & u.roles]
    if not playable:
        return [], [], [], []

    T = [u for u in playable if "Tank" in u.roles]
    H = [u for u in playable if "Healer" in u.roles]
    D = [u for u in playable if "DPS" in u.roles]
    Lp = [u for u in playable if "Leader" in u.roles]

    ub = min(len(T), len(H), len(D) // 3, len(playable) // 5, len(Lp))
    if ub <= 0:
        return [], [], playable, []

    def flex_score(u: Signup, primary: str) -> int:
        cnt = 0
        if primary != "Tank" and "Tank" in u.roles:   cnt += 1
        if primary != "Healer" and "Healer" in u.roles: cnt += 1
        if primary != "DPS" and "DPS" in u.roles:     cnt += 1
        return cnt

    def pick(pool: List[Signup], n: int, primary: str, taken: Set[int]) -> Optional[List[Signup]]:
        avail = [u for u in pool if u.user_id not in taken]
        avail.sort(key=lambda u: (flex_score(u, primary), ("Leader" in u.roles)))
        if len(avail) < n:
            return None
        return avail[:n]

    id_to_signup = {u.user_id: u for u in users}

    for k in range(ub, 0, -1):
        taken: Set[int] = set()

        tanks = pick(T, k, "Tank", taken)
        if tanks is None:
            continue
        taken.update(u.user_id for u in tanks)

        heals = pick(H, k, "Healer", taken)
        if heals is None:
            continue
        taken.update(u.user_id for u in heals)

        leaders_so_far = sum(1 for u in tanks if "Leader" in u.roles) + \
                         sum(1 for u in heals if "Leader" in u.roles)
        leaders_needed_from_dps = max(0, k - leaders_so_far)

        dps_avail = [u for u in D if u.user_id not in taken]
        if len(dps_avail) < 3 * k:
            continue

        dps_avail.sort(key=lambda u: (flex_score(u, "DPS"), ("Leader" in u.roles)))
        dps_leaders = [u for u in dps_avail if "Leader" in u.roles]
        dps_nonleaders = [u for u in dps_avail if "Leader" not in u.roles]

        if len(dps_leaders) + len(dps_nonleaders) < 3 * k:
            continue

        teams: List[List[Signup]] = []
        assignments: List[Dict[str, List[int] | int]] = []

        need_leader = []
        for i in range(k):
            t = tanks[i]
            h = heals[i]
            has_lead = ("Leader" in t.roles) or ("Leader" in h.roles)
            need_leader.append(not has_lead)
            teams.append([t, h])
            assignments.append({
                "Tank":   [t.user_id],
                "Healer": [h.user_id],
                "DPS":    [],
            })

        for i in range(k):
            if need_leader[i]:
                if not dps_leaders:
                    teams = []
                    break
                l = dps_leaders.pop(0)
                assignments[i]["DPS"].append(l.user_id)
                teams[i].append(l)
                assignments[i]["Leader"] = l.user_id
        if not teams:
            continue

        for i in range(k):
            while len(assignments[i]["DPS"]) < 3:
                if dps_nonleaders:
                    d = dps_nonleaders.pop(0)
                else:
                    if not dps_leaders:
                        teams = []
                        break
                    d = dps_leaders.pop(0)
                    if "Leader" in d.roles and "Leader" not in assignments[i]:
                        assignments[i]["Leader"] = d.user_id
                assignments[i]["DPS"].append(d.user_id)
                teams[i].append(d)
            if not teams:
                break
        if not teams:
            continue

        for i in range(k):
            if "Leader" not in assignments[i]:
                t_id = assignments[i]["Tank"][0]
                h_id = assignments[i]["Healer"][0]
                t = id_to_signup[t_id]
                h = id_to_signup[h_id]
                if "Leader" in t.roles:
                    assignments[i]["Leader"] = t_id
                elif "Leader" in h.roles:
                    assignments[i]["Leader"] = h_id
                else:
                    teams = []
                    break
        if not teams:
            continue

        used_ids = {m.user_id for team in teams for m in team}
        priority = [u for u in users if u.user_id not in used_ids]

        taken_names = set()
        names: List[str] = []
        for _ in range(len(teams)):
            for _ in range(50):
                fmt = random.choice(TEAM_FORMATS)
                adj = random.choice(TEAM_ADJS)
                noun = random.choice(TEAM_NOUNS)
                cand = fmt.format(adj=adj, noun=noun)
                if cand not in taken_names:
                    taken_names.add(cand)
                    names.append(cand)
                    break
            else:
                names.append(f"Team {len(names) + 1}")

        return teams, names, priority, assignments

    return [], [], playable, []

# ---------------------- Embeds ----------------------

def build_panel_embed(
    panel: PanelState,
    *,
    teams: Optional[List[List[Signup]]] = None,
    team_names: Optional[List[str]] = None,
    priority: Optional[List[Signup]] = None,
    assignments: Optional[List[Dict[str, List[int] | int]]] = None,
) -> discord.Embed:
    counts = panel.snapshot_counts()
    title = "Dungeon Group Randomizer" if not teams else "Dungeon Group Randomizer — Teams (Preview)"
    color = discord.Color.blurple() if not teams else discord.Color.gold()
    embed = discord.Embed(title=title, color=color)

    desc_lines: List[str] = []
    desc_lines.append(f"**Channel:** <#{panel.channel_id}>  |  **Status:** {'🔒 Locked' if panel.locked else '🟢 Open'}")
    desc_lines.append("")
    desc_lines.append("**Role Pool** (click buttons to toggle):")
    for r in ROLES:
        desc_lines.append(f"{ROLE_EMOJIS[r]} **{r}:** {counts.get(r, 0)}")
    desc_lines.append("")

    if panel.signups:
        names_only = [s.display for s in panel.signups.values()]
        desc_lines.append(f"**Signed Up ({len(names_only)}):** " + ", ".join(names_only))
    else:
        desc_lines.append("*No one yet. Click a role to join.*")

    embed.description = "\n".join(desc_lines)

    if teams is not None and team_names is not None:
        id_to_signup = panel.signups

        def shiny_name(name: str, is_leader: bool) -> str:
            return f"✨👑 {name} ✨" if is_leader else name

        for i, team in enumerate(teams, start=1):
            tn = team_names[i - 1] if i - 1 < len(team_names) else f"Team {i}"

            if assignments and i - 1 < len(assignments):
                a = assignments[i - 1]
                leader_id = a.get("Leader", 0) if isinstance(a, dict) else 0

                def fmt_uid(uid: int) -> str:
                    m = id_to_signup.get(uid)
                    if not m:
                        return "—"
                    return shiny_name(m.display, leader_id and uid == leader_id)

                tanks = [fmt_uid(uid) for uid in (a.get("Tank", []) or [])]
                heals = [fmt_uid(uid) for uid in (a.get("Healer", []) or [])]
                dps   = [fmt_uid(uid) for uid in (a.get("DPS", []) or [])]
            else:
                def fmt_member(m: Signup) -> str:
                    return shiny_name(m.display, "Leader" in m.roles)
                tanks = [fmt_member(m) for m in team if "Tank" in m.roles]
                heals = [fmt_member(m) for m in team if "Healer" in m.roles]
                dps   = [fmt_member(m) for m in team if "DPS" in m.roles]

            field_name = f"__**#{i} — {tn}**__"
            field_val = (
                f"{ROLE_EMOJIS['Tank']} **Tank:** {', '.join(tanks) or '—'}\n"
                f"{ROLE_EMOJIS['Healer']} **Healer:** {', '.join(heals) or '—'}\n"
                f"{ROLE_EMOJIS['DPS']} **DPS:** {', '.join(dps) or '—'}"
            )
            embed.add_field(name=field_name, value=field_val, inline=False)

            if i != len(teams):
                embed.add_field(name="\u200B", value="────────────", inline=False)

        if priority is not None:
            embed.add_field(name="\u200B", value="\u200B", inline=False)
            embed.add_field(
                name="**Priority Queue**",
                value=", ".join(s.display for s in priority) if priority else "—",
                inline=False,
            )

    return embed

async def refresh_panel(bot: commands.Bot, panel: PanelState):
    channel = bot.get_channel(panel.channel_id) or await bot.fetch_channel(panel.channel_id)
    try:
        msg = await channel.fetch_message(panel.message_id)
    except discord.NotFound:
        return
    embed = build_panel_embed(panel)
    view = SignupView(panel)
    await msg.edit(embed=embed, view=view)

# ---------------------- Cog / Commands ----------------------

class MythicMonday(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        traceback.print_exception(type(error), error, error.__traceback__)
        try:
            msg = f"⚠️ I hit an error: **{type(error).__name__}** — {error}"
            if not interaction.response.is_done():
                await interaction.response.send_message(msg, ephemeral=True)
            else:
                await interaction.followup.send(msg, ephemeral=True)
        except Exception:
            pass

    @app_commands.command(name="randomize", description="Post or refresh the signup panel in THIS channel and preview teams.")
    async def randomize(self, interaction: discord.Interaction):
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True, thinking=True)
        except Exception:
            return

        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.followup.send("Please use this in a text channel.", ephemeral=True)
        ch: discord.TextChannel = interaction.channel
        me: discord.Member = interaction.guild.me  # type: ignore
        if not bot_has_perms_here(ch, me):
            return await interaction.followup.send(
                "I need **View Channel, Send Messages, Embed Links, Read Message History** here.",
                ephemeral=True
            )

        existing_id = ACTIVE_PANEL_BY_CHANNEL.get(ch.id)
        panel_msg = None
        if existing_id:
            try:
                panel_msg = await ch.fetch_message(existing_id)
            except (discord.NotFound, discord.Forbidden):
                panel_msg = None

        if panel_msg and existing_id in PANELS:
            panel = PANELS[existing_id]
            panel.owner_id = interaction.user.id
            await panel_msg.edit(embed=build_panel_embed(panel), view=SignupView(panel))
            await interaction.followup.send("Updated the signup panel and set you as organizer.", ephemeral=True)
        else:
            temp = PanelState(guild_id=interaction.guild_id, channel_id=ch.id, message_id=0, owner_id=interaction.user.id)
            sent = await ch.send(embed=build_panel_embed(temp), view=SignupView(temp))
            panel = PanelState(guild_id=interaction.guild_id, channel_id=ch.id, message_id=sent.id, owner_id=interaction.user.id)
            PANELS[sent.id] = panel
            ACTIVE_PANEL_BY_CHANNEL[ch.id] = sent.id
            await sent.edit(embed=build_panel_embed(panel), view=SignupView(panel))
            await interaction.followup.send("Signup panel posted here. You are the organizer.", ephemeral=True)

    @app_commands.command(name="teamnames", description="Post the current teams (from this channel's panel). Auto-deletes after 12h.")
    async def teamnames(self, interaction: discord.Interaction):
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True, thinking=True)
        except Exception:
            return
        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.followup.send("Please use this in the same text channel as the panel.", ephemeral=True)

        ch: discord.TextChannel = interaction.channel
        mid = ACTIVE_PANEL_BY_CHANNEL.get(ch.id)
        if not mid or mid not in PANELS:
            return await interaction.followup.send("No active panel in this channel.", ephemeral=True)
        panel = PANELS[mid]

        if not panel.teams_snapshot:
            teams, team_names, priority, assignments = make_teams(panel)
            panel.teams_snapshot = teams
            panel.team_names = team_names
            panel.priority_queue = priority
            panel.team_assignments = assignments

        if not panel.teams_snapshot:
            reason = team_shortfall(panel) or "Not enough eligible signups yet."
            return await interaction.followup.send(reason, ephemeral=True)

        if not only_owner(interaction, panel):
            return await interaction.followup.send("Only the organizer can post the teams.", ephemeral=True)

        embed = build_panel_embed(panel, teams=panel.teams_snapshot, team_names=panel.team_names,
                                  priority=panel.priority_queue, assignments=panel.team_assignments)
        m = await ch.send(embed=embed, delete_after=43200)
        panel.posted_team_message_ids.append(m.id)
        await interaction.followup.send("Posted current teams.", ephemeral=True)

    @app_commands.command(
        name="randomizetest",
        description="(Debug) Seed fake players here and preview teams."
    )
    @app_commands.describe(count="How many fake players to seed (default 20)")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def randomizetest(self, interaction: discord.Interaction, count: Optional[int] = 20):
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True, thinking=True)
        except Exception:
            return

        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.followup.send("Use this in a text channel.", ephemeral=True)
        ch: discord.TextChannel = interaction.channel

        existing_id = ACTIVE_PANEL_BY_CHANNEL.get(ch.id)
        panel_msg = None
        if existing_id:
            try:
                panel_msg = await ch.fetch_message(existing_id)
            except (discord.NotFound, discord.Forbidden):
                panel_msg = None

        if panel_msg and existing_id in PANELS:
            panel = PANELS[existing_id]
        else:
            temp = PanelState(guild_id=interaction.guild_id, channel_id=ch.id, message_id=0,
                              owner_id=interaction.user.id)
            sent = await ch.send(embed=build_panel_embed(temp), view=SignupView(temp))
            panel = PanelState(guild_id=interaction.guild_id, channel_id=ch.id, message_id=sent.id,
                               owner_id=interaction.user.id)
            PANELS[sent.id] = panel
            ACTIVE_PANEL_BY_CHANNEL[ch.id] = sent.id
            await sent.edit(embed=build_panel_embed(panel), view=SignupView(panel))

        panel.owner_id = interaction.user.id
        panel.signups.clear()
        n = max(5, int(count or 20))
        base_id = 20_000_000
        playable_choices = ["DPS", "DPS", "DPS", "Healer", "Tank"]

        for i in range(n):
            uid = base_id + i + 1
            name = FAKE_NAMES[i % len(FAKE_NAMES)]
            if n > len(FAKE_NAMES):
                name = f"{name}{(i // len(FAKE_NAMES)) + 2}"
            roles = set()
            primary = random.choice(playable_choices)
            roles.add(primary)
            if random.random() < 0.22:
                roles.add(random.choice([r for r in ["DPS", "Healer", "Tank"] if r != primary]))
            if random.random() < 0.4:
                roles.add("Leader")
            panel.signups[uid] = Signup(user_id=uid, display=name, roles=roles)

        await refresh_panel(self.bot, panel)

        teams, team_names, priority, assignments = make_teams(panel)
        panel.teams_snapshot = teams
        panel.team_names = team_names
        panel.priority_queue = priority
        panel.team_assignments = assignments

        try:
            msg = await ch.fetch_message(panel.message_id)
            preview = build_panel_embed(panel, teams=teams, team_names=team_names,
                                        priority=priority, assignments=assignments)
            await msg.edit(embed=preview, view=SignupView(panel))
        except Exception:
            pass

        await interaction.followup.send("Seeded and previewed teams. Press ✅ Confirm to post here.", ephemeral=True)

    @app_commands.command(name="mm_clear", description="Clear this channel's signup panel & teams (organizer or staff).")
    async def mm_clear(self, interaction: discord.Interaction):
        try:
            if not interaction.response.is_done():
                await interaction.response.defer(ephemeral=True, thinking=True)
        except Exception:
            return
        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.followup.send("Use this in the channel with the panel.", ephemeral=True)
        ch: discord.TextChannel = interaction.channel

        mid = ACTIVE_PANEL_BY_CHANNEL.get(ch.id)
        if not mid or mid not in PANELS:
            return await interaction.followup.send("No active panel in this channel.", ephemeral=True)

        panel = PANELS[mid]
        if not only_owner(interaction, panel) and not interaction.user.guild_permissions.manage_guild:
            return await interaction.followup.send("Only the organizer (or server staff) can clear.", ephemeral=True)

        panel.signups.clear()
        panel.teams_snapshot.clear()
        panel.team_names.clear()
        panel.priority_queue.clear()
        panel.team_assignments.clear()
        await delete_previous_team_posts(interaction, panel)
        await refresh_panel(self.bot, panel)
        await interaction.followup.send("Cleared.", ephemeral=True)

# ---------------------- Bot runner ----------------------

INTENTS = discord.Intents.default()
INTENTS.message_content = False  # not needed
INTENTS.members = True  # safe to keep; provides guild.me details

class MMClient(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix=commands.when_mentioned_or("!"), intents=INTENTS)

    async def setup_hook(self):
        await self.add_cog(MythicMonday(self))
        try:
            await self.tree.sync()
            print("Slash commands synced globally.")
        except Exception as e:
            print("Slash sync failed:", e)

if __name__ == "__main__":
    import os
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise SystemExit("BOT_TOKEN is not set. Add it to your env or .env file.")
    bot = MMClient()
    bot.run(token)