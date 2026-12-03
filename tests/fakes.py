from types import SimpleNamespace


class FakeBot:
    """Records what the bot would send to Telegram."""

    def __init__(self):
        self.sent = []  # (kind, text, reply_markup)
        self.edits = []  # (message_id, text)
        self.deleted = []
        self._next_id = 100
        self.fail_voice = None

    def _message(self, chat_id):
        self._next_id += 1
        return SimpleNamespace(message_id=self._next_id, chat=SimpleNamespace(id=chat_id))

    async def send_message(self, chat_id, text, reply_markup=None, **kwargs):
        self.sent.append(("message", text, reply_markup))
        return self._message(chat_id)

    async def send_voice(self, chat_id, voice=None, caption=None, reply_markup=None, **kwargs):
        if self.fail_voice is not None:
            error, self.fail_voice = self.fail_voice, None
            raise error

        self.sent.append(("voice", caption, reply_markup))
        return self._message(chat_id)

    async def send_audio(self, chat_id, audio=None, caption=None, reply_markup=None, **kwargs):
        self.sent.append(("audio", caption, reply_markup))
        return self._message(chat_id)

    async def edit_message_text(self, text, chat_id, message_id, reply_markup=None, **kwargs):
        self.edits.append((message_id, text))
        return True

    async def delete_message(self, chat_id, message_id):
        self.deleted.append(message_id)
        return True

    async def get_file(self, file_id):
        return SimpleNamespace(file_path="voice/1.oga")

    async def download_file(self, file_path, destination):
        destination.write_bytes(b"ogg-data")

    def texts(self, kind="message"):
        return [text for sent_kind, text, _markup in self.sent if sent_kind == kind]


def button_texts(markup):
    return [button.text for row in markup.inline_keyboard for button in row]


def button_data(markup):
    return [button.callback_data for row in markup.inline_keyboard for button in row]
