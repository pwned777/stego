# -*- coding: utf-8 -*-
"""
Стеганография: прячет файлы в младших битах пикселей.

Каждый канал пикселя — число 0..255. Изменение его последнего бита сдвигает
оттенок максимум на 1/256, что незаметно глазу. В освободившийся бит и
пишутся данные: три бита на пиксель, то есть примерно 1/8 от размера
картинки в байтах.

Формат вложения — сначала заголовок, затем данные:

    MAGIC (4 байта)     "STG2", чтобы отличить контейнер от случайного шума
    флаги (1 байт)      бит 0 — данные зашифрованы
    соль (16 байт)      для получения ключа из пароля; нули, если без пароля
    отпечаток (8 байт)  контрольная сумма исходных данных
    длина (4 байта)     размер полезных данных
    длина имени (2)     длина имени файла в UTF-8
    имя файла           чтобы при извлечении вернуть исходное расширение
    данные              сам файл

Отпечаток нужен, чтобы отличить неверный пароль от верного. Гамма расшифрует
что угодно и молча выдаст мусор, поэтому без проверки пользователь получил бы
битый файл вместо честного «пароль не подошёл».

Заголовок читается первым, поэтому извлечение не сканирует всю картинку:
разобрав длину, оно знает, сколько бит забирать.

Сохранять результат можно только в форматы без потерь — PNG, BMP, TIFF.
JPEG пережимает изображение и уничтожает младшие биты вместе с вложением,
поэтому запись в него запрещена явной ошибкой, а не тихой порчей данных.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
from pathlib import Path

from PIL import Image

MAGIC = b"STG2"
SALT_LEN = 16
DIGEST_LEN = 8
#: MAGIC + флаги + соль + отпечаток + длина данных + длина имени
HEADER_LEN = len(MAGIC) + 1 + SALT_LEN + DIGEST_LEN + 4 + 2

FLAG_ENCRYPTED = 0b1

#: Форматы, которые сохраняют пиксели побитово точно.
LOSSLESS = {".png", ".bmp", ".tiff", ".tif"}

#: Сколько раз прогоняется хеш при получении ключа из пароля. Нужно, чтобы
#: перебор паролей стоил дорого: один вариант — 200 тысяч хешей.
KDF_ROUNDS = 200_000


class StegoError(Exception):
    """Понятная пользователю ошибка."""


# --------------------------------------------------------------------------
# Шифрование
# --------------------------------------------------------------------------

def _derive_key(password: str, salt: bytes) -> bytes:
    """Превращает пароль в ключ. Соль не даёт заранее насчитать таблицы."""
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, KDF_ROUNDS)


def _keystream(key: bytes, length: int) -> bytes:
    """
    Гамма для шифрования: SHA-256 от ключа и номера блока, склеенные подряд.

    Это конструкция «хеш в режиме счётчика». Своя криптография — плохая идея,
    но для сокрытия файла в картинке от постороннего взгляда её достаточно, и
    она не тянет зависимостей. Ключ уникален для каждой соли, поэтому одна и
    та же гамма дважды не используется.
    """
    out = bytearray()
    block = 0
    while len(out) < length:
        out += hashlib.sha256(key + struct.pack(">Q", block)).digest()
        block += 1
    return bytes(out[:length])


def _crypt(data: bytes, key: bytes) -> bytes:
    """Наложение гаммы. Обратимо: повторный вызов возвращает исходные данные."""
    stream = _keystream(key, len(data))
    return bytes(a ^ b for a, b in zip(data, stream))


def _fingerprint(data: bytes, key: bytes | None) -> bytes:
    """
    Короткая контрольная сумма исходных данных.

    С паролем считается на ключе, поэтому заодно проверяет и пароль: подобрать
    данные под чужой отпечаток без ключа нельзя. Без пароля это просто защита
    от повреждения картинки.
    """
    if key is None:
        return hashlib.sha256(data).digest()[:DIGEST_LEN]
    return hmac.new(key, data, hashlib.sha256).digest()[:DIGEST_LEN]


# --------------------------------------------------------------------------
# Биты
# --------------------------------------------------------------------------

def _bits_of(data: bytes) -> list[int]:
    """Разбирает байты на отдельные биты, старший бит первым."""
    bits = []
    for byte in data:
        bits.extend((byte >> shift) & 1 for shift in range(7, -1, -1))
    return bits


def _bytes_of(bits: list[int]) -> bytes:
    """Собирает биты обратно в байты."""
    out = bytearray()
    for index in range(0, len(bits) - 7, 8):
        byte = 0
        for bit in bits[index:index + 8]:
            byte = (byte << 1) | bit
        out.append(byte)
    return bytes(out)


# --------------------------------------------------------------------------
# Ёмкость
# --------------------------------------------------------------------------

def capacity_bytes(image_path: str | Path) -> int:
    """Сколько байт полезных данных вместит картинка (заголовок уже вычтен)."""
    with Image.open(image_path) as image:
        width, height = image.size
    return max(0, (width * height * 3) // 8 - HEADER_LEN)


def human_size(count: int) -> str:
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if count < 1024 or unit == "ГБ":
            return f"{count:.0f} {unit}" if unit == "Б" else f"{count:.1f} {unit}"
        count /= 1024
    return f"{count:.1f} ГБ"


# --------------------------------------------------------------------------
# Запись и чтение
# --------------------------------------------------------------------------

def hide(carrier: str | Path, secret: str | Path, output: str | Path,
         password: str = "") -> dict:
    """
    Прячет файл `secret` внутрь картинки `carrier` и сохраняет в `output`.

    :raises StegoError: если файл не влезает или формат вывода с потерями.
    """
    carrier, secret, output = Path(carrier), Path(secret), Path(output)

    if output.suffix.lower() not in LOSSLESS:
        raise StegoError(
            f"Сохранять можно только в {', '.join(sorted(LOSSLESS))} — "
            f"эти форматы не искажают пиксели.\n"
            f"JPEG пережимает картинку, и вложение погибнет."
        )

    try:
        payload = secret.read_bytes()
    except OSError as error:
        raise StegoError(f"Не удалось прочитать файл: {error}")

    if not payload:
        raise StegoError("Файл пустой — прятать нечего.")

    flags = 0
    salt = b"\x00" * SALT_LEN
    key = None
    if password:
        flags |= FLAG_ENCRYPTED
        salt = os.urandom(SALT_LEN)
        key = _derive_key(password, salt)

    # Отпечаток снимается с исходных данных, до шифрования.
    digest = _fingerprint(payload, key)
    if key is not None:
        payload = _crypt(payload, key)

    name = secret.name.encode("utf-8")[:65535]
    header = MAGIC + bytes([flags]) + salt + digest + struct.pack(">I", len(payload)) \
        + struct.pack(">H", len(name))
    message = header + name + payload

    try:
        image = Image.open(carrier)
    except OSError as error:
        raise StegoError(f"Не удалось открыть картинку: {error}")

    with image:
        # Прозрачность отбрасывается намеренно: альфа-канал часто пересчитывают
        # при сохранении, и биты в нём переживают путь ненадёжно.
        image = image.convert("RGB")
        pixels = bytearray(image.tobytes())
        bits = _bits_of(message)

        if len(bits) > len(pixels):
            raise StegoError(
                f"Не влезает. Нужно {human_size(len(message))}, "
                f"а картинка вмещает {human_size(len(pixels) // 8)}.\n"
                f"Возьмите изображение побольше."
            )

        for index, bit in enumerate(bits):
            pixels[index] = (pixels[index] & 0xFE) | bit

        result = Image.frombytes("RGB", image.size, bytes(pixels))
        result.save(output)

    return {
        "output": str(output),
        "payload": len(payload),
        "used_bits": len(bits),
        "capacity": len(pixels),
        "encrypted": bool(flags & FLAG_ENCRYPTED),
    }


def extract(carrier: str | Path, out_dir: str | Path, password: str = "") -> dict:
    """
    Достаёт спрятанный файл из картинки в папку `out_dir`.

    :raises StegoError: если вложения нет, пароль неверен или файл повреждён.
    """
    carrier, out_dir = Path(carrier), Path(out_dir)

    try:
        image = Image.open(carrier)
    except OSError as error:
        raise StegoError(f"Не удалось открыть картинку: {error}")

    with image:
        pixels = image.convert("RGB").tobytes()

    def read(offset_bits: int, count_bytes: int) -> bytes:
        """Читает нужное число байт из младших битов, начиная с указанного бита."""
        end = offset_bits + count_bytes * 8
        if end > len(pixels):
            raise StegoError("Картинка обрывается раньше, чем данные — файл повреждён.")
        return _bytes_of([pixels[i] & 1 for i in range(offset_bits, end)])

    header = read(0, HEADER_LEN)
    if header[:4] != MAGIC:
        raise StegoError(
            "В этой картинке ничего не спрятано.\n"
            "Либо её пересохранили в JPEG, и вложение уничтожено сжатием."
        )

    flags = header[4]
    salt = header[5:5 + SALT_LEN]
    digest = header[5 + SALT_LEN:5 + SALT_LEN + DIGEST_LEN]
    size, name_len = struct.unpack(">IH", header[5 + SALT_LEN + DIGEST_LEN:])
    encrypted = bool(flags & FLAG_ENCRYPTED)

    if encrypted and not password:
        raise StegoError("Вложение зашифровано — нужен пароль.")
    if not encrypted and password:
        raise StegoError("Вложение не зашифровано — пароль не требуется.")

    offset = HEADER_LEN * 8
    name = read(offset, name_len).decode("utf-8", errors="replace")
    payload = read(offset + name_len * 8, size)

    key = _derive_key(password, salt) if encrypted else None
    if key is not None:
        payload = _crypt(payload, key)

    # Сверяем отпечаток до записи на диск, чтобы не оставлять битый файл.
    if not hmac.compare_digest(digest, _fingerprint(payload, key)):
        raise StegoError(
            "Неверный пароль." if encrypted
            else "Вложение повреждено — картинку пересохраняли или редактировали."
        )

    # Имя пришло из файла и может содержать что угодно, включая «..» и слеши.
    # Берём только последний элемент пути, чтобы запись не ушла из папки.
    safe_name = Path(name.replace("\\", "/")).name or "извлечённое"
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / safe_name

    # Не затираем существующий файл молча.
    counter = 1
    while target.exists():
        target = out_dir / f"{Path(safe_name).stem} ({counter}){Path(safe_name).suffix}"
        counter += 1

    target.write_bytes(payload)
    return {"path": str(target), "name": safe_name, "size": size, "encrypted": encrypted}


def looks_like_container(carrier: str | Path) -> bool:
    """Быстрая проверка: есть ли в картинке метка вложения."""
    try:
        with Image.open(carrier) as image:
            pixels = image.convert("RGB").tobytes()
        if len(pixels) < len(MAGIC) * 8:
            return False
        return _bytes_of([pixels[i] & 1 for i in range(len(MAGIC) * 8)]) == MAGIC
    except Exception:
        return False
