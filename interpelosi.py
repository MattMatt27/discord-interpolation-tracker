import discord
import re
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
)
logger = logging.getLogger(__name__)


class MidjourneyTracker(discord.Client):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.MIDJOURNEY_BOT_ID = int(os.getenv('MIDJOURNEY_BOT_ID', '936929561302675456'))

        self.CHECK_EMOJIS = ['✅', '✔️', '☑️', 'white_check_mark', '✔', '☑']

        channels_str = os.getenv('MONITORED_CHANNELS', '')
        if channels_str:
            self.MONITORED_CHANNELS = [int(ch.strip()) for ch in channels_str.split(',') if ch.strip()]
        else:
            self.MONITORED_CHANNELS = []

        output_dir_name = os.getenv('OUTPUT_DIR', 'interpolation_outputs')
        self.output_dir = Path(output_dir_name)
        self.output_dir.mkdir(exist_ok=True)

        self.tracking_db = {}
        self.load_tracking_db()

    def load_tracking_db(self):
        """Load existing tracking database if it exists."""
        db_path = Path('tracking_db.json')
        if db_path.exists():
            with open(db_path, 'r') as f:
                self.tracking_db = json.load(f)

    def save_tracking_db(self):
        """Save tracking database."""
        with open('tracking_db.json', 'w') as f:
            json.dump(self.tracking_db, f, indent=2)

    def parse_thread_name(self, thread_name):
        """Extract source IDs from thread name like 'G1 + T2 + G3 + T4'."""
        source_ids = re.findall(r'([A-Z]\d+)', thread_name)
        if len(source_ids) >= 2:
            return source_ids
        return None

    def extract_weights_and_version_from_prompt(self, content):
        """Extract all weights and MJ version from prompt."""
        weight_pattern = r'::\s*(\d+(?:\.\d+)?)'
        weights = re.findall(weight_pattern, content)

        version_pattern = r'--v\s+(\d+(?:\.\d+)?)'
        version_match = re.search(version_pattern, content)
        version = version_match.group(1) if version_match else None

        return weights, version

    async def on_message(self, message):
        """Monitor messages in threads for MJ outputs."""
        if not isinstance(message.channel, discord.Thread):
            return

        if message.channel.parent_id not in self.MONITORED_CHANNELS:
            return

        source_ids = self.parse_thread_name(message.channel.name)
        if not source_ids:
            return

        if message.author.id == self.MIDJOURNEY_BOT_ID:
            if message.attachments:
                weights, version = await self.find_weights_from_context(message)

                source_str = "_".join(source_ids)
                generation_id = f"{source_str}_{message.id}"

                self.tracking_db[generation_id] = {
                    'source_ids': source_ids,
                    'weights': weights,
                    'mj_version': version,
                    'thread_name': message.channel.name,
                    'message_id': str(message.id),
                    'timestamp': datetime.now().isoformat(),
                    'reactions': [],
                    'image_urls': [att.url for att in message.attachments],
                    'channel_id': str(message.channel.parent_id)
                }

                logger.info("Tracked generation: %s, weights: %s, version: %s",
                            ' + '.join(source_ids), weights, version)
                self.save_tracking_db()

    async def find_weights_from_context(self, mj_message):
        """Look for the prompt in recent messages to extract weights and version."""
        if "Image #" in mj_message.content:
            weights, version = self.extract_weights_and_version_from_prompt(mj_message.content)
            if weights:
                return weights, version

        if mj_message.reference:
            try:
                original_msg = await mj_message.channel.fetch_message(mj_message.reference.message_id)
                return self.extract_weights_and_version_from_prompt(original_msg.content)
            except discord.HTTPException:
                pass

        async for msg in mj_message.channel.history(limit=10, before=mj_message):
            if msg.content.startswith('/imagine'):
                weights, version = self.extract_weights_and_version_from_prompt(msg.content)
                if weights:
                    return weights, version

        return [], None

    async def on_reaction_add(self, reaction, user):
        """Handle reactions to track and download images."""
        if user.bot:
            return

        if isinstance(reaction.message.channel, discord.Thread):
            if reaction.message.channel.parent_id not in self.MONITORED_CHANNELS:
                return

        if reaction.message.author.id == self.MIDJOURNEY_BOT_ID:
            emoji_str = str(reaction.emoji)
            message_id = str(reaction.message.id)

            for gen_id, data in self.tracking_db.items():
                if data['message_id'] == message_id:
                    if 'reactions' not in data:
                        data['reactions'] = []
                    if emoji_str not in data['reactions']:
                        data['reactions'].append(emoji_str)

                    if 'reaction_users' not in data:
                        data['reaction_users'] = {}
                    if emoji_str not in data['reaction_users']:
                        data['reaction_users'][emoji_str] = []
                    data['reaction_users'][emoji_str].append({
                        'user': str(user),
                        'timestamp': datetime.now().isoformat()
                    })

                    if 'local_paths' not in data:
                        await self.download_marked_images(reaction.message, gen_id, data)

                    source_ids = data.get('source_ids', [])
                    logger.info("Reaction %s on %s by %s",
                                emoji_str, ' + '.join(source_ids), user.name)
                    self.save_tracking_db()
                    break

    async def download_marked_images(self, message, generation_id, metadata):
        """Download images that have reactions."""
        thread_dir = self.output_dir / metadata['thread_name'].replace(' ', '_')
        thread_dir.mkdir(exist_ok=True)

        for idx, attachment in enumerate(message.attachments):
            source_ids = metadata.get('source_ids', [])
            weights = metadata.get('weights', [])

            sources_str = "+".join(source_ids)
            weight_str = f"w{'-'.join(str(w) for w in weights)}" if weights else "w0"
            base_name = f"{sources_str}_{weight_str}"

            unique_id = str(message.id)[-8:]
            filename = f"{base_name}_{unique_id}_v{idx+1}.png"
            filepath = thread_dir / filename

            await attachment.save(filepath)
            logger.info("  Downloaded: %s", filename)

            if 'local_paths' not in metadata:
                metadata['local_paths'] = []
            metadata['local_paths'].append(str(filepath))

    async def scan_existing_threads(self):
        """Scan all threads in monitored channels for existing MJ outputs with reactions."""
        logger.info("Scanning existing threads for marked images...")
        total_scanned = 0
        total_marked = 0

        for channel_id in self.MONITORED_CHANNELS:
            channel = self.get_channel(channel_id)
            if not channel:
                continue

            logger.info("Scanning channel: #%s", channel.name)

            all_threads = []

            active_threads = await channel.guild.active_threads()
            for thread in active_threads:
                if thread.parent_id == channel_id:
                    all_threads.append(thread)

            logger.info("  %d active threads", len(all_threads))

            archived_count = 0
            async for thread in channel.archived_threads(limit=100):
                all_threads.append(thread)
                archived_count += 1

            logger.info("  %d archived threads, %d total",
                        archived_count, len(all_threads))

            for thread in all_threads:
                source_ids = self.parse_thread_name(thread.name)
                if not source_ids:
                    logger.debug("Skipping thread '%s' — doesn't match pattern", thread.name)
                    continue

                logger.info("  Processing thread: %s", thread.name)

                async for message in thread.history(limit=None):
                    total_scanned += 1

                    if (message.author.id == self.MIDJOURNEY_BOT_ID
                            and message.attachments
                            and message.reactions):
                        message_id = str(message.id)

                        reaction_emojis = []
                        for reaction in message.reactions:
                            emoji_str = str(reaction.emoji)
                            reaction_emojis.append(emoji_str)

                        already_tracked = any(
                            data['message_id'] == message_id
                            for data in self.tracking_db.values()
                        )

                        if not already_tracked:
                            weights, version = await self.find_weights_from_context(message)

                            source_str = "_".join(source_ids)
                            generation_id = f"{source_str}_{message.id}"
                            self.tracking_db[generation_id] = {
                                'source_ids': source_ids,
                                'weights': weights,
                                'mj_version': version,
                                'thread_name': thread.name,
                                'message_id': message_id,
                                'timestamp': message.created_at.isoformat(),
                                'reactions': reaction_emojis,
                                'image_urls': [att.url for att in message.attachments],
                                'channel_id': str(channel_id)
                            }

                            await self.download_marked_images(
                                message, generation_id, self.tracking_db[generation_id])
                            total_marked += 1
                            logger.info("  Found marked image: %s", ' + '.join(source_ids))

        self.save_tracking_db()
        logger.info("Scan complete: %d messages scanned, %d new marked images",
                     total_scanned, total_marked)

    async def on_ready(self):
        logger.info("Bot logged in as %s", self.user)
        logger.info("Monitoring %d channel(s)", len(self.MONITORED_CHANNELS))

        for channel_id in self.MONITORED_CHANNELS:
            channel = self.get_channel(channel_id)
            if channel:
                logger.info("  #%s (%s)", channel.name, channel_id)
            else:
                logger.warning("  Channel %s not found — check the ID", channel_id)

        logger.info("Output directory: %s", self.output_dir.absolute())
        await self.scan_existing_threads()

    def generate_report(self):
        """Generate a report of all tracked interpolations."""
        report = []
        for gen_id, data in self.tracking_db.items():
            if data.get('reactions'):
                source_ids = data.get('source_ids', [])
                weights = data.get('weights', [])
                report.append({
                    'sources': ' + '.join(source_ids),
                    'weights': weights,
                    'reactions': data.get('reactions', []),
                    'reaction_users': data.get('reaction_users', {}),
                    'mj_version': data.get('mj_version'),
                    'timestamp': data.get('timestamp'),
                    'files': data.get('local_paths', [])
                })

        with open('interpolation_report.json', 'w') as f:
            json.dump(report, f, indent=2)

        logger.info("Generated report with %d tracked interpolations", len(report))
        return report


if __name__ == "__main__":
    intents = discord.Intents.default()
    intents.message_content = True
    intents.reactions = True

    TOKEN = os.getenv('DISCORD_TOKEN')
    if not TOKEN:
        logger.error("DISCORD_TOKEN not found. Create a .env file from .env.example")
        sys.exit(1)

    client = MidjourneyTracker(intents=intents)

    if not client.MONITORED_CHANNELS:
        logger.error("No MONITORED_CHANNELS configured. See .env.example")
        sys.exit(1)

    logger.info("Starting bot with %d monitored channel(s)...", len(client.MONITORED_CHANNELS))
    client.run(TOKEN)
