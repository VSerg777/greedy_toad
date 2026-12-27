"""Telegram private-chat shortcuts for the six dashboard tabs."""
import json
import os
import re
from getpass import getpass
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

# Command, dashboard tab ID, menu caption.
TABS = (
    ("search", "search", "Умный поиск"),
    ("baskets", "baskets", "Готовые корзины"),
    ("alcohol", "explorer", "Алкоголь"),
    ("cocktails", "cocktails", "Коктейли"),
    ("compare", "compare", "Сравнение товаров"),
    ("methodology", "methodology", "Товары и методика"),
)
WEBHOOK = "/telegram/webhook"


def public_url(url):
    address = urlsplit(url.strip())
    if (address.scheme != "https" or not address.hostname or address.username is not None
            or address.path not in ("", "/") or address.query or address.fragment):
        raise ValueError("Укажите корневой HTTPS-адрес сервиса Render.")
    return "https://" + address.netloc


def webhook_secret(value):
    # Render's generateValue can produce standard Base64. Telegram accepts
    # only the URL-safe alphabet without trailing padding.
    token = value.strip().translate(str.maketrans("+/", "-_")).rstrip("=")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,256}", token):
        raise ValueError("Нужен секрет вебхука из Render длиной не менее 32 символов.")
    return token


def reply(update, base):
    """Reply through the webhook response, without storing chat or user data."""
    if not isinstance(update, dict):
        return None
    message = update.get("message")
    if not isinstance(message, dict):
        return None
    chat = message.get("chat")
    text = message.get("text")
    if not isinstance(chat, dict) or chat.get("type") != "private" or type(chat.get("id")) is not int:
        return None
    if not isinstance(text, str) or not text.startswith("/"):
        return None
    parts = text[1:].split()
    if not parts:
        return None
    command = parts[0].split("@")[0].lower()
    if command == "start" and len(parts) == 2:
        command = parts[1].lower()
    selected = [tab for tab in TABS if command == tab[0]]
    title = f"Открыть раздел «{selected[0][2]}»" if selected else "Выберите раздел Greedy Toad"
    buttons = [[{"text": label, "web_app": {"url": base + "/?tab=" + view}}]
               for _, view, label in selected or TABS]
    return {"method": "sendMessage", "chat_id": chat["id"], "text": title,
            "reply_markup": {"inline_keyboard": buttons}}


def configure():
    """Run explicitly from the operator's terminal, never from a web request."""
    url = public_url(os.getenv("APP_URL") or input("Render URL (https://…onrender.com): "))
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET") or getpass("TELEGRAM_WEBHOOK_SECRET из Render: ")
    token = os.getenv("TELEGRAM_BOT_TOKEN") or getpass("Токен бота из BotFather: ")
    secret = webhook_secret(secret)
    if not re.fullmatch(r"\d+:[a-zA-Z0-9_-]+", token):
        raise ValueError("Проверьте токен Telegram.")

    def call(method, payload):
        request = Request(f"https://api.telegram.org/bot{token}/{method}",
                          data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=15) as result:
                data = json.load(result)
        except (URLError, TimeoutError, ValueError):
            raise SystemExit(f"Telegram: {method} failed. Check the token and connection.") from None
        if not data.get("ok"):
            raise SystemExit(f"Telegram: {method} failed.")
        return data["result"]

    bot = call("getMe", {})
    current = call("getWebhookInfo", {}).get("url")
    endpoint = url + WEBHOOK
    print(f"@{bot['username']} → {endpoint}")
    if current and current != endpoint:
        raise SystemExit("У бота уже настроен другой вебхук. Используйте отдельного бота.")
    commands = [{"command": "start", "description": "Все разделы"}]
    commands.extend({"command": key, "description": label} for key, _, label in TABS)
    call("setMyCommands", {"commands": commands, "scope": {"type": "all_private_chats"}})
    call("setChatMenuButton", {"menu_button": {"type": "commands"}})
    call("setWebhook", {"url": endpoint, "secret_token": secret, "allowed_updates": ["message"]})
    if call("getWebhookInfo", {}).get("url") != endpoint:
        raise SystemExit("Проверьте вебхук в Telegram.")
    print("Команды и вебхук настроены. Отправьте боту /start.")


if __name__ == "__main__":
    try:
        configure()
    except ValueError as error:
        raise SystemExit(str(error)) from None
