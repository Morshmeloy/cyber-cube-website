"""Create three accounts in the local database for checking the document UI."""

import asyncio
import os
from getpass import getpass
from urllib.parse import urlsplit

from sqlalchemy import select

from src.core.config import settings
from src.core.database import AsyncSessionLocal, engine
from src.core.security import get_password_hash
from src.models.role import Role
from src.models.user import User


async def seed(password: str) -> None:
    accounts = (
        ("docs_owner", "Владелец документов", False),
        ("docs_peer", "Коллега", False),
        ("docs_reviewer", "Проверяющий документы", True),
    )
    async with AsyncSessionLocal() as db:
        roles = {}
        for view_all, name in (
            (False, "Проверка документов · сотрудник"),
            (True, "Проверка документов · просмотр всех"),
        ):
            role = await db.scalar(select(Role).where(Role.name == name))
            if role is None:
                role = Role(name=name, can_view_all_documents=view_all)
                db.add(role)
            roles[view_all] = role

        new_users = []
        password_hash = get_password_hash(password)
        for username, full_name, view_all in accounts:
            existing = await db.scalar(select(User.id).where(User.username == username))
            if existing is not None:
                print(f"{username}: уже существует, пароль и роль сохранены")
                continue
            db.add(
                User(
                    username=username,
                    full_name=full_name,
                    email=f"{username}@example.test",
                    hashed_password=password_hash,
                    role=roles[view_all],
                    is_active=True,
                )
            )
            new_users.append(username)
        await db.commit()
        for username in new_users:
            print(f"{username}: создан")


async def main(password: str) -> None:
    try:
        await seed(password)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    if urlsplit(settings.DATABASE_URL).hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise SystemExit("Используйте локальную тестовую базу")
    password = os.environ.get("D4_DOCUMENTS_DEMO_PASSWORD") or getpass(
        "Пароль для локальных тестовых аккаунтов: "
    )
    if not password.strip():
        raise SystemExit("Введите пароль")
    asyncio.run(main(password))
