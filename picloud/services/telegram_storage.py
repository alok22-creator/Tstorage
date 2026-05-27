import asyncio
from pathlib import Path

from flask import current_app
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError


class TelegramStorageError(RuntimeError):
    pass


class TelegramAuthRequired(TelegramStorageError):
    pass


# Global tracker for progress monitoring (per worker process)
TELEGRAM_UPLOAD_TRACKER = {}


class TelegramStorage:
    def __init__(self):
        self.api_id = current_app.config["TELEGRAM_API_ID"]
        self.api_hash = current_app.config["TELEGRAM_API_HASH"]
        self.storage_chat = current_app.config["TELEGRAM_STORAGE_CHAT"]
        self.session_name = current_app.config["TELEGRAM_SESSION_NAME"]
        self.workdir = Path(current_app.config["UPLOAD_FOLDER"]) / ".sessions"

    def _validate_config(self):
        missing = [
            name for name, value in {
                "TELEGRAM_API_ID": self.api_id,
                "TELEGRAM_API_HASH": self.api_hash,
            }.items()
            if not value
        ]
        if missing:
            raise TelegramStorageError(f"Missing Telegram settings: {', '.join(missing)}")

    def _client(self):
        self._validate_config()
        self.workdir.mkdir(parents=True, exist_ok=True)
        session_path = str(self.workdir / self.session_name)
        return TelegramClient(session_path, int(self.api_id), self.api_hash)

    @staticmethod
    def _run(coro):
        return asyncio.run(coro)

    async def _authorized_client(self):
        client = self._client()
        await client.connect()
        if not await client.is_user_authorized():
            await client.disconnect()
            raise TelegramAuthRequired("Telegram owner session is not connected.")
        return client

    def status(self):
        async def runner():
            try:
                client = self._client()
            except TelegramStorageError as exc:
                return {"authorized": False, "name": None, "username": None, "error": str(exc)}
            try:
                await client.connect()
                if not await client.is_user_authorized():
                    return {"authorized": False, "name": None, "username": None}
                me = await client.get_me()
                name = f"{me.first_name or ''} {me.last_name or ''}".strip()
                return {"authorized": True, "name": name, "username": me.username}
            except Exception as exc:
                return {"authorized": False, "name": None, "username": None, "error": str(exc)}
            finally:
                if client.is_connected():
                    await client.disconnect()

        return self._run(runner())

    def send_login_code(self, phone_number):
        async def runner():
            client = self._client()
            try:
                await client.connect()
                sent = await client.send_code_request(phone_number)
                return sent.phone_code_hash
            except Exception as exc:
                raise TelegramStorageError(str(exc)) from exc
            finally:
                await client.disconnect()

        return self._run(runner())

    def complete_login(self, phone_number, phone_code_hash, code, password=None):
        async def runner():
            client = self._client()
            try:
                await client.connect()
                try:
                    await client.sign_in(phone=phone_number, code=code, phone_code_hash=phone_code_hash)
                except SessionPasswordNeededError:
                    if not password:
                        raise TelegramAuthRequired("Telegram two-step password is required.")
                    await client.sign_in(password=password)
                return True
            except TelegramAuthRequired:
                raise
            except Exception as exc:
                raise TelegramStorageError(str(exc)) from exc
            finally:
                await client.disconnect()

        return self._run(runner())

    def upload_file(self, file_path, filename, storage_chat=None, owner_label=None, progress_callback=None):
        async def runner():
            client = await self._authorized_client()
            target_chat = storage_chat or self.storage_chat
            caption = f"TCloud backup: {filename}"
            if owner_label:
                caption = f"TCloud / {owner_label}: {filename}"
            try:
                # Use str(file_path) if it's a path, or the file object itself if it's already a stream
                message = await client.send_file(
                    target_chat,
                    file_path,
                    caption=caption,
                    force_document=True,
                    progress_callback=progress_callback
                )
                return message.id
            except Exception as exc:
                raise TelegramStorageError(str(exc)) from exc
            finally:
                await client.disconnect()

        return self._run(runner())

    def get_upload_progress(self, tracking_id):
        return TELEGRAM_UPLOAD_TRACKER.get(tracking_id)

    def download_stream(self, message_id, storage_chat=None):
        """Returns a generator that yields chunks of the file from Telegram."""
        target_chat = storage_chat or self.storage_chat

        async def get_stream():
            client = await self._authorized_client()
            try:
                message = await client.get_messages(target_chat, ids=int(message_id))
                if not message or not message.media:
                    raise TelegramStorageError("Telegram message does not contain media.")
                
                # We yield chunks from iter_download
                async for chunk in client.iter_download(message.media):
                    yield chunk
            except Exception as exc:
                raise TelegramStorageError(str(exc)) from exc
            finally:
                await client.disconnect()

        # Since we are in a sync Flask app, we need to bridge the async generator to sync
        # We'll use a queue or a simple wrapper if possible, but the best way for Flask 
        # is to use a thread or just run the loop until it yields.
        # Actually, for Flask streaming, we can use a wrapper that runs the event loop for each chunk.
        
        loop = asyncio.new_event_loop()
        def sync_gen():
            async_gen = get_stream()
            try:
                while True:
                    try:
                        chunk = loop.run_until_complete(async_gen.__anext__())
                        yield chunk
                    except StopAsyncIteration:
                        break
            finally:
                loop.close()
        
        return sync_gen()

    def delete_message(self, message_id, storage_chat=None):
        async def runner():
            client = await self._authorized_client()
            target_chat = storage_chat or self.storage_chat
            try:
                await client.delete_messages(target_chat, [int(message_id)])
            except Exception as exc:
                raise TelegramStorageError(str(exc)) from exc
            finally:
                await client.disconnect()

        return self._run(runner())
