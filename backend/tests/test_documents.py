import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from sqlalchemy import delete, select

from src.core.database import AsyncSessionLocal, engine
from src.core.security import get_password_hash
from src.main import app
from src.models.audit import AuditLog
from src.models.auth_session import AuthSession
from src.models.documents import Document, DocumentFolder
from src.models.role import Role
from src.models.user import User
from src.services.document_storage import MAX_DOCUMENT_BYTES

DOCUMENTS = "/api/documents"
PASSWORD = "test-password-47"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


class DocumentAccessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temporary_storage = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_storage.cleanup)
        self.storage = Path(temporary_storage.name)
        storage_patch = patch(
            "src.services.document_storage._STORAGE_DIR", self.storage
        )
        storage_patch.start()
        self.addCleanup(storage_patch.stop)
        self.addAsyncCleanup(engine.dispose)
        suffix = uuid4().hex[:10]
        async with AsyncSessionLocal() as db:
            regular = Role(name=f"doc-test-{suffix}", can_view_warehouse=True)
            reviewer = Role(name=f"doc-viewer-{suffix}", can_view_all_documents=True)
            password_hash = get_password_hash(PASSWORD)
            users = {
                label: User(
                    username=f"{label}-{suffix}",
                    email=f"{label}-{suffix}@example.test",
                    hashed_password=password_hash,
                    is_active=True,
                    role=role,
                )
                for label, role in (
                    ("owner", regular),
                    ("peer", regular),
                    ("reviewer", reviewer),
                )
            }
            db.add_all(users.values())
            await db.commit()
            self.user_ids = {label: user.id for label, user in users.items()}
            self.role_ids = [regular.id, reviewer.id]
        self.addAsyncCleanup(self.remove_test_rows)

        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://testserver",
            )
        )
        self.headers = {}
        for label, user in users.items():
            login = await self.client.post(
                "/api/auth/login",
                json={"username": user.username, "password": PASSWORD},
            )
            self.assertEqual(login.status_code, 200, login.text)
            self.headers[label] = {
                "Authorization": f"Bearer {login.json()['access_token']}"
            }

    async def remove_test_rows(self):
        ids = tuple(self.user_ids.values())
        async with AsyncSessionLocal() as db:
            for model in (AuthSession, AuditLog, Document, DocumentFolder):
                await db.execute(delete(model).where(model.user_id.in_(ids)))
            await db.execute(delete(User).where(User.id.in_(ids)))
            await db.execute(delete(Role).where(Role.id.in_(self.role_ids)))
            await db.commit()

    async def folder(self, name, parent_id=None):
        result = await self.client.post(
            f"{DOCUMENTS}/folders",
            json={"name": name, "parent_id": parent_id},
            headers=self.headers["owner"],
        )
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()["id"]

    async def upload(self, title, *, folder_id=None, data=PNG, mime="image/png"):
        fields = {"title": title}
        if folder_id is not None:
            fields["folder_id"] = str(folder_id)
        return await self.client.post(
            DOCUMENTS,
            data=fields,
            files={"file": ("Тестовый файл.png", data, mime)},
            headers=self.headers["owner"],
        )

    async def share(self, kind, item_id, shared=True, by="owner"):
        return await self.client.patch(
            f"{DOCUMENTS}/{kind}/{item_id}/sharing",
            json={"is_shared": shared},
            headers=self.headers[by],
        )

    async def browse(self, by, scope, folder_id=None):
        params = {"scope": scope}
        if folder_id is not None:
            params["folder_id"] = folder_id
        return await self.client.get(
            f"{DOCUMENTS}/browser/users/{self.user_ids['owner']}",
            params=params,
            headers=self.headers[by],
        )

    async def test_private_defaults_and_read_only_roles(self):
        folder_id = await self.folder("Закрытая папка")
        file = await self.upload("Закрытый файл", folder_id=folder_id)
        self.assertEqual(file.status_code, 201, file.text)
        file_id = file.json()["id"]
        own = await self.browse("owner", "mine", folder_id)
        self.assertEqual(own.status_code, 200, own.text)
        self.assertFalse(own.json()["files"][0]["is_effectively_shared"])
        for route in ("view", "download"):
            path = f"{DOCUMENTS}/{file_id}/{route}"
            self.assertEqual((await self.client.get(path)).status_code, 401)
            self.assertEqual(
                (await self.client.get(path, headers=self.headers["peer"])).status_code,
                404,
            )
            self.assertEqual(
                (
                    await self.client.get(path, headers=self.headers["reviewer"])
                ).status_code,
                200,
            )
        self.assertEqual((await self.browse("peer", "all")).status_code, 403)
        self.assertEqual((await self.browse("peer", "mine")).status_code, 403)
        self.assertEqual(
            (await self.browse("peer", "shared", folder_id)).status_code, 404
        )
        for role in ("peer", "reviewer"):
            for kind, item_id in (("files", file_id), ("folders", folder_id)):
                self.assertEqual(
                    (await self.share(kind, item_id, by=role)).status_code, 404
                )
            foreign_parent = await self.client.post(
                f"{DOCUMENTS}/folders",
                json={"name": "Чужая папка", "parent_id": folder_id},
                headers=self.headers[role],
            )
            self.assertEqual(foreign_parent.status_code, 404)
            foreign_upload = await self.client.post(
                DOCUMENTS,
                data={"title": "Чужой файл", "folder_id": str(folder_id)},
                files={"file": ("file.txt", b"test")},
                headers=self.headers[role],
            )
            self.assertEqual(foreign_upload.status_code, 404)

    async def test_shared_folders_inherit_and_hide_private_ancestors(self):
        hidden = await self.folder("Скрытый путь")
        shared = await self.folder("Общая папка", hidden)
        nested = await self.folder("Вложенная папка", shared)
        orphan = await self.upload("Отдельно открыт", folder_id=hidden)
        orphan_id = orphan.json()["id"]
        self.assertEqual((await self.share("files", orphan_id)).status_code, 204)
        self.assertEqual((await self.share("folders", shared)).status_code, 204)
        inherited = await self.upload("Загружен после открытия", folder_id=nested)
        inherited_id = inherited.json()["id"]
        self.assertEqual((await self.share("folders", nested)).status_code, 204)
        root = await self.browse("peer", "shared")
        self.assertEqual(root.status_code, 200, root.text)
        self.assertEqual([folder["id"] for folder in root.json()["folders"]], [shared])
        self.assertEqual([file["id"] for file in root.json()["files"]], [orphan_id])
        directory = await self.browse("peer", "shared", nested)
        self.assertEqual(directory.status_code, 200, directory.text)
        self.assertEqual(
            [item["id"] for item in directory.json()["breadcrumbs"]], [shared, nested]
        )
        self.assertFalse(directory.json()["files"][0]["is_shared"])
        self.assertTrue(directory.json()["files"][0]["is_effectively_shared"])
        download_path = f"{DOCUMENTS}/{inherited_id}/download"
        download = await self.client.get(download_path, headers=self.headers["peer"])
        self.assertEqual(download.content, PNG)
        self.assertEqual(download.headers["cache-control"], "private, no-store")
        # Closing the parent revokes even an individually shared descendant.
        self.assertEqual((await self.share("files", inherited_id)).status_code, 204)
        self.assertEqual((await self.share("folders", shared, False)).status_code, 204)
        self.assertEqual((await self.browse("peer", "shared", nested)).status_code, 404)
        for action in ("view", "download"):
            denied = await self.client.get(
                f"{DOCUMENTS}/{inherited_id}/{action}",
                headers=self.headers["peer"],
            )
            self.assertEqual(denied.status_code, 404)
        self.assertEqual((await self.share("files", inherited_id)).status_code, 409)
        self.assertEqual((await self.share("folders", nested)).status_code, 409)
        self.assertEqual(
            (
                await self.client.get(download_path, headers=self.headers["reviewer"])
            ).status_code,
            200,
        )
        self.assertEqual((await self.share("files", orphan_id, False)).status_code, 204)
        roster = await self.client.get(
            f"{DOCUMENTS}/browser/users", headers=self.headers["peer"]
        )
        self.assertNotIn(self.user_ids["owner"], {row["id"] for row in roster.json()})

        # A nested folder can be closed under an open parent, then reopened
        # along with everything else when the parent is opened again.
        self.assertEqual((await self.share("folders", shared)).status_code, 204)
        self.assertEqual((await self.share("folders", nested, False)).status_code, 204)
        contents = await self.browse("peer", "shared", shared)
        self.assertEqual(contents.status_code, 200, contents.text)
        self.assertEqual(contents.json()["folders"], [])
        self.assertEqual(
            (
                await self.client.get(download_path, headers=self.headers["peer"])
            ).status_code,
            404,
        )
        self.assertEqual((await self.share("folders", shared, False)).status_code, 204)
        self.assertEqual((await self.share("folders", shared)).status_code, 204)
        self.assertEqual(
            (
                await self.client.get(download_path, headers=self.headers["peer"])
            ).status_code,
            200,
        )

    async def test_owner_can_rename_folder_and_delete_file_or_folder_tree(self):
        folder_id = await self.folder("Старое название")
        nested_id = await self.folder("Подпапка", folder_id)
        file_response = await self.upload("Файл в подпапке", folder_id=nested_id)
        self.assertEqual(file_response.status_code, 201, file_response.text)
        file_id = file_response.json()["id"]
        root_response = await self.upload("Файл в корне")
        self.assertEqual(root_response.status_code, 201, root_response.text)
        root_file_id = root_response.json()["id"]
        rename_path = f"{DOCUMENTS}/folders/{folder_id}"
        delete_file_path = f"{DOCUMENTS}/files/{root_file_id}"
        for role in ("peer", "reviewer"):
            for response in (
                await self.client.patch(
                    rename_path, json={"name": "Чужое имя"}, headers=self.headers[role]
                ),
                await self.client.delete(rename_path, headers=self.headers[role]),
                await self.client.delete(delete_file_path, headers=self.headers[role]),
            ):
                self.assertEqual(response.status_code, 404)
        renamed = await self.client.patch(
            rename_path, json={"name": "Новое название"}, headers=self.headers["owner"]
        )
        self.assertEqual(renamed.status_code, 204, renamed.text)
        directory = await self.browse("owner", "mine", nested_id)
        self.assertEqual(directory.json()["breadcrumbs"][0]["name"], "Новое название")
        self.assertEqual(len(list(self.storage.iterdir())), 2)
        self.assertEqual(
            (
                await self.client.delete(
                    delete_file_path, headers=self.headers["owner"]
                )
            ).status_code,
            204,
        )
        self.assertEqual(len(list(self.storage.iterdir())), 1)
        deleted = await self.client.delete(rename_path, headers=self.headers["owner"])
        self.assertEqual(deleted.status_code, 204, deleted.text)
        self.assertEqual(list(self.storage.iterdir()), [])
        self.assertEqual(
            (await self.browse("owner", "mine", nested_id)).status_code, 404
        )
        self.assertEqual(
            (
                await self.client.get(
                    f"{DOCUMENTS}/{file_id}/download",
                    headers=self.headers["owner"],
                )
            ).status_code,
            404,
        )

    async def test_roster_includes_empty_public_folder_and_respects_rights(self):
        roster_path = f"{DOCUMENTS}/browser/users"
        self.assertEqual(
            (
                await self.client.get(
                    roster_path, params={"scope": "all"}, headers=self.headers["peer"]
                )
            ).status_code,
            403,
        )
        reviewer_roster = await self.client.get(
            roster_path, params={"scope": "all"}, headers=self.headers["reviewer"]
        )
        self.assertIn(
            self.user_ids["owner"], {user["id"] for user in reviewer_roster.json()}
        )
        public_folder = await self.folder("Пустая папка")
        self.assertEqual((await self.share("folders", public_folder)).status_code, 204)
        roster = await self.client.get(roster_path, headers=self.headers["peer"])
        self.assertIn(self.user_ids["owner"], {user["id"] for user in roster.json()})

    async def test_type_is_detected_and_documents_are_hidden_from_warehouse_audit(self):
        file = await self.upload(
            "Частное название", data=b"plain text", mime="image/png"
        )
        self.assertEqual(file.status_code, 201, file.text)
        self.assertFalse(file.json()["is_previewable"])
        preview = await self.client.get(
            f"{DOCUMENTS}/{file.json()['id']}/view", headers=self.headers["owner"]
        )
        self.assertEqual(preview.status_code, 400)
        journal = await self.client.get(
            "/api/warehouse/audit-log", headers=self.headers["peer"]
        )
        self.assertEqual(journal.status_code, 200, journal.text)
        self.assertNotIn("Частное название", journal.text)

    async def test_failed_or_oversized_upload_leaves_no_files_or_records(self):
        oversized = await self.upload(
            "Слишком большой", data=b"0" * (MAX_DOCUMENT_BYTES + 1)
        )
        self.assertEqual(oversized.status_code, 413)
        with patch(
            "src.services.document_service.AuditRepository.log",
            side_effect=RuntimeError("test audit failure"),
        ):
            failed = await self.upload("Ошибка записи аудита")
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(list(self.storage.iterdir()), [])
        async with AsyncSessionLocal() as db:
            self.assertIsNone(
                await db.scalar(
                    select(Document).where(Document.user_id == self.user_ids["owner"])
                )
            )

    async def test_api_documentation_uses_a_separate_route(self):
        self.assertEqual((await self.client.get("/api/docs")).status_code, 200)
        self.assertEqual((await self.client.get("/docs")).status_code, 404)
        self.assertEqual((await self.client.get("/api/openapi.json")).status_code, 200)
