import os
import json
import ipaddress
import requests
import time
import random

SOURCE_URL = "https://raw.githubusercontent.com/Internet-Helper/GeoHideDNS/refs/heads/main/hosts/hosts"

API = "https://api.nextdns.io"
KEY = os.environ["NEXTDNS_API_KEY"]
PROFILE = os.environ["NEXTDNS_PROFILE_ID"]

HEADERS = {
    "X-Api-Key": KEY,
    "Content-Type": "application/json"
}

# Оставляем только ChatGPT (OpenAI), чтобы не забивать лимит и обновлять быстро
BLOCKS = {
    "# ChatGPT (OpenAI) AI"
}


def request(method, url, **kwargs):
    for attempt in range(7):
        r = requests.request(
            method,
            url,
            headers=HEADERS,
            timeout=40,
            **kwargs
        )

        if r.status_code == 429:
            retry = r.headers.get("Retry-After")
            try:
                wait = float(retry) if retry else min(30 * (2 ** attempt), 600)
            except ValueError:
                wait = min(30 * (2 ** attempt), 600)

            wait += random.uniform(1, 5)
            print(f"NextDNS ограничил запросы. Попытка {attempt + 1}/7. Ожидание {wait:.0f} сек.")

            if attempt == 6:
                r.raise_for_status()

            time.sleep(wait)
            continue

        if not r.ok:
            print("ОШИБКА NEXTDNS API:")
            print("HTTP:", r.status_code)
            print("Ответ:", r.text)
            r.raise_for_status()

        # Исправление ошибки пустого ответа при DELETE
        data = r.json() if r.text.strip() else {}

        if isinstance(data, dict) and data.get("errors"):
            raise RuntimeError(str(data["errors"]))

        return data

    raise RuntimeError("Превышено количество попыток NextDNS API")


def main():
    print("Скачиваю исходный hosts...")
    r = requests.get(SOURCE_URL, timeout=60)
    r.raise_for_status()

    selected = []
    current = None

    for line in r.text.splitlines():
        s = line.strip()
        if s.startswith("# "):
            current = s if s in BLOCKS else None
        if current:
            selected.append(line)

    if not selected:
        raise RuntimeError("Нужные блоки не найдены!")

    domains = {}

    for line in selected:
        s = line.strip()
        if not s or s.startswith("#"):
            continue

        parts = s.split()
        if len(parts) < 2:
            continue

        ip, domain = parts[0], parts[1]

        # Пропускаем ://oaistatic.com, чтобы картинки и интерфейс грузились напрямую без тормозов
        if domain == "://oaistatic.com":
            continue

        try:
            ipaddress.ip_address(ip)
        except ValueError:
            continue

        domains.setdefault(domain, ip)

    if not domains:
        raise RuntimeError("Домены не найдены!")

    endpoint = f"{API}/profiles/{PROFILE}/rewrites"

    print("Получаю текущие записи NextDNS...")
    result = request("GET", endpoint)
    existing = result.get("data", [])

    existing_by_name = {
        item["name"]: item for item in existing
        if "name" in item
    }

    # Удаляем всё лишнее, чего нет в новом списке (включая старые Supercell/Gemini и ://oaistatic.com)
    for domain, item in existing_by_name.items():
        if domain not in domains:
            request("DELETE", f"{endpoint}/{item['id']}")
            time.sleep(1.0)
            print("Удалён:", domain)

    # Создаём новые или обновляем изменившиеся IP
    for domain, ip in domains.items():
        item = existing_by_name.get(domain)

        if item and item.get("content") == ip:
            continue

        if item:
            request("DELETE", f"{endpoint}/{item['id']}")
            time.sleep(1.0)

        request(
            "POST",
            endpoint,
            json={
                "name": domain,
                "content": ip
            }
        )
        time.sleep(1.0)
        print("Добавлен:", domain, "->", ip)

    print("Успешно! Доменов:", len(domains))


if __name__ == "__main__":
    main()
