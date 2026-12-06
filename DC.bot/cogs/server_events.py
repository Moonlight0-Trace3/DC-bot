import io, time, random, datetime, aiosqlite, discord
from discord import app_commands
from discord.ext import commands, tasks

class GiveawayJoinView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Join Giveaway", style=discord.ButtonStyle.success, emoji="🎉", custom_id="gw_join_btn")
    async def join_gw(self, interaction: discord.Interaction, button: discord.ui.Button):
        async with aiosqlite.connect("promptly.db") as db:
            async with db.execute("SELECT entries FROM giveaways WHERE msg_id = ? AND ended = 0", (interaction.message.id,)) as cur:
                row = await cur.fetchone()
            if not row:
                return await interaction.response.send_message("❌ Giveaway ended.", ephemeral=True)
            entries = set(row[0].split(",")) if row[0] else set()
            uid = str(interaction.user.id)
            entries.remove(uid) if uid in entries else entries.add(uid)
            await db.execute("UPDATE giveaways SET entries = ? WHERE msg_id = ?", (",".join(filter(None, entries)), interaction.message.id))
            await db.commit()
        await interaction.response.send_message("✅ Updated giveaway entry!", ephemeral=True)

class TicketOpenView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Open Ticket", style=discord.ButtonStyle.primary, emoji="🎫", custom_id="ticket_open_btn")
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        ow = {guild.default_role: discord.PermissionOverwrite(read_messages=False), interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True)}
        ch = await guild.create_text_channel(f"ticket-{interaction.user.name}", overwrites=ow)
        await ch.send(f"🎫 Welcome {interaction.user.mention}! Run `/ticket close` when done.")
        await interaction.response.send_message(f"✅ Created {ch.mention}", ephemeral=True)

class ServerEvents(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.gw_loop.start()

    async def cog_load(self):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("CREATE TABLE IF NOT EXISTS giveaways (msg_id INT PRIMARY KEY, channel_id INT, prize TEXT, winners INT, end_ts INT, entries TEXT DEFAULT '', ended INT DEFAULT 0)")
            await db.execute("CREATE TABLE IF NOT EXISTS welcome_cfg (guild_id INT PRIMARY KEY, welcome_ch INT, autorole INT, ghostping INT DEFAULT 0)")
            await db.commit()
        self.bot.add_view(GiveawayJoinView())
        self.bot.add_view(TicketOpenView())

    gw_group = app_commands.Group(name="giveaway", description="Manage giveaways")
    ticket_group = app_commands.Group(name="ticket", description="Manage support tickets")
    welcome_group = app_commands.Group(name="welcome", description="Configure welcomes and alerts")

    @gw_group.command(name="create", description="Start a giveaway")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def gw_create(self, interaction: discord.Interaction, prize: str, minutes: int, winners: int = 1):
        end_ts = int(time.time()) + (minutes * 60)
        msg = await interaction.channel.send(embed=discord.Embed(title=f"🎉 GIVEAWAY: {prize}", description=f"Winners: **{winners}** | Ends <t:{end_ts}:R>"), view=GiveawayJoinView())
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT INTO giveaways (msg_id, channel_id, prize, winners, end_ts) VALUES (?, ?, ?, ?, ?)", (msg.id, interaction.channel_id, prize, winners, end_ts))
            await db.commit()
        await interaction.response.send_message("✅ Giveaway started!", ephemeral=True)

    @tasks.loop(seconds=20)
    async def gw_loop(self):
        now = int(time.time())
        async with aiosqlite.connect("promptly.db") as db:
            async with db.execute("SELECT msg_id, channel_id, prize, winners, entries FROM giveaways WHERE ended = 0 AND end_ts <= ?", (now,)) as cur:
                rows = await cur.fetchall()
            for mid, ch_id, prize, win_count, entries_str in rows:
                await db.execute("UPDATE giveaways SET ended = 1 WHERE msg_id = ?", (mid,))
                if ch := self.bot.get_channel(ch_id):
                    pool = [e for e in entries_str.split(",") if e]
                    if pool:
                        chosen = ", ".join(f"<@{u}>" for u in random.sample(pool, min(win_count, len(pool))))
                        await ch.send(f"🎉 Congrats {chosen}! You won **{prize}**!")
            await db.commit()

    @ticket_group.command(name="setup", description="Post a ticket panel")
    @app_commands.checks.has_permissions(administrator=True)
    async def ticket_setup(self, interaction: discord.Interaction):
        await interaction.channel.send(embed=discord.Embed(title="🎫 Support Tickets", description="Click below to open a ticket."), view=TicketOpenView())
        await interaction.response.send_message("✅ Sent ticket panel!", ephemeral=True)

    @ticket_group.command(name="close", description="Close this ticket")
    async def ticket_close(self, interaction: discord.Interaction):
        if interaction.channel.name.startswith("ticket-"):
            await interaction.channel.delete()

    @welcome_group.command(name="setup", description="Configure welcome channel, autorole, and ghostping")
    @app_commands.checks.has_permissions(administrator=True)
    async def welcome_cfg(self, interaction: discord.Interaction, channel: discord.TextChannel = None, autorole: discord.Role = None, ghostping: bool = None):
        async with aiosqlite.connect("promptly.db") as db:
            await db.execute("INSERT OR IGNORE INTO welcome_cfg (guild_id) VALUES (?)", (interaction.guild.id,))
            if channel: await db.execute("UPDATE welcome_cfg SET welcome_ch = ? WHERE guild_id = ?", (channel.id, interaction.guild.id))
            if autorole: await db.execute("UPDATE welcome_cfg SET autorole = ? WHERE guild_id = ?", (autorole.id, interaction.guild.id))
            if ghostping is not None: await db.execute("UPDATE welcome_cfg SET ghostping = ? WHERE guild_id = ?", (int(ghostping), interaction.guild.id))
            await db.commit()
        await interaction.response.send_message("✅ Saved settings!")

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        async with aiosqlite.connect("promptly.db") as db:
            async with db.execute("SELECT welcome_ch, autorole FROM welcome_cfg WHERE guild_id = ?", (member.guild.id,)) as cur:
                row = await cur.fetchone()
        if row:
            if row[1] and (r := member.guild.get_role(row[1])): await member.add_roles(r)
            if row[0] and (ch := member.guild.get_channel(row[0])): await ch.send(f"👋 Welcome {member.mention}!")

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.author.bot and message.guild:
            self.bot.snipe_cache.setdefault(message.channel.id, []).insert(0, (str(message.author), message.content, int(time.time())))
    @gw_loop.before_loop
    async def before_gw(self):
        await self.bot.wait_until_ready()

async def setup(bot):
    await bot.add_cog(ServerEvents(bot))
