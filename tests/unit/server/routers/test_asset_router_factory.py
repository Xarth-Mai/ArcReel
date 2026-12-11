"""统一资产工厂单测：覆盖 character 的 extra 字段透传与 409 冲突响应。

scenes/props 的 CRUD 行为由 test_scenes_router / test_props_router 覆盖；本文件聚焦
factory 引入的新能力（character extras + extra='allow' 创建语义）。
"""

import unicodedata
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.http.auth import CurrentUserInfo, get_current_user
from server.http.error_handlers import register_error_handlers
from server.routers.assets import characters
from tests.auth_deps import AUTH_DEPENDENCIES
from tests.factories import make_translator
from tests.fakes import use_project_manager

pytestmark = pytest.mark.usefixtures("bound_db_factory")

_INTERNAL_ERROR_DETAIL = make_translator()("internal_server_error")

_NAME_NFC = unicodedata.normalize("NFC", "Hiếu")
_NAME_NFD = unicodedata.normalize("NFD", "Hiếu")


class FakeProjectAssetMutationMixin:
    """Share production-shaped asset mutation contracts across router fakes."""

    expected_delete_asset_table: str | None = None

    def load_project(self, project_name: str) -> dict[str, Any]:
        raise NotImplementedError

    def update_project(self, project_name: str, mutate_fn: Callable[[dict], None]) -> Any:
        raise NotImplementedError

    def get_project_path(self, project_name: str) -> Path:
        return Path("/nonexistent-arcreel-fake-projects") / project_name

    def update_asset_entry(
        self,
        asset_type: str,
        project_name: str,
        name: str,
        mutate_fn: Callable[[dict], None],
        *,
        on_commit: Callable[[Path], None] | None = None,
        formal_paths: Sequence[Path] = (),
    ) -> dict[str, Any]:
        from lib.project.asset_types import ASSET_SPECS, resolve_asset_key

        spec = ASSET_SPECS[asset_type]
        result: dict[str, Any] = {}

        def _mutate(project: dict) -> None:
            bucket = project.get(spec.bucket_key) or {}
            key = resolve_asset_key(bucket, name)
            if key is None:
                raise KeyError(name)
            entry = bucket[key]
            mutate_fn(entry)
            result.update(entry)

        self.update_project(project_name, _mutate)
        if on_commit is not None:
            # 生产契约给的是 project.json 的路径，不是项目名：替身给同一形状，
            # 否则用到该入参的 on_commit 在用例里拿到的是一段相对名字。
            on_commit(self.get_project_path(project_name) / "project.json")
        return result

    def rename_asset_derivative(
        self,
        asset_type: str,
        project_name: str,
        entry_name: str,
        old_name: str,
        new_name: str,
    ) -> dict[str, Any]:
        """衍生改名的项目侧结果；剧本引用的级联改写由 ProjectManager 的用例覆盖。"""
        from lib.project.asset_derivatives import find_derivative_name
        from lib.project.asset_rename import AssetRenameConflictError, AssetRenameNotFoundError
        from lib.project.asset_types import (
            DERIVATIVES_FIELD,
            rekey_equivalent_entries,
            resolve_asset_key,
            validate_asset_name,
        )

        clean = validate_asset_name(new_name)

        def _mutate(entry: dict) -> None:
            table = entry.get(DERIVATIVES_FIELD)
            if not isinstance(table, dict):
                raise AssetRenameNotFoundError(old_name)
            key = resolve_asset_key(table, old_name)
            if key is None:
                raise AssetRenameNotFoundError(old_name)
            taken = find_derivative_name(table, clean, exclude=key)
            if taken is not None:
                raise AssetRenameConflictError(taken)
            rekey_equivalent_entries(table, key, clean)

        return self.update_asset_entry(asset_type, project_name, entry_name, _mutate)

    def delete_asset(self, project_name: str, table: str, name: str) -> dict[str, Any]:
        from lib.project.asset_types import resolve_asset_key

        if self.expected_delete_asset_table is not None:
            assert table == self.expected_delete_asset_table
        project = self.load_project(project_name)
        bucket = project.get(table) or {}
        key = resolve_asset_key(bucket, name)
        if key is None:
            raise KeyError(name)
        del bucket[key]
        return project


class _FakePM(FakeProjectAssetMutationMixin):
    def __init__(self):
        self.projects = {"demo": {"characters": {}, "scenes": {}, "props": {}, "products": {}}}

    def _add_asset(self, asset_type, project_name, name, entry):
        from lib.project.asset_types import ASSET_SPECS, ensure_project_asset_name_available

        if project_name not in self.projects:
            raise FileNotFoundError(project_name)
        bucket = self.projects[project_name].setdefault(ASSET_SPECS[asset_type].bucket_key, {})
        if name in bucket:
            return False
        ensure_project_asset_name_available(self.projects[project_name], name)
        bucket[name] = entry
        return True

    def load_project(self, project_name):
        if project_name not in self.projects:
            raise FileNotFoundError(project_name)
        return self.projects[project_name]

    def rename_asset(self, project_name, table, old_name, new_name, *, dry_run=False):
        from lib.project.asset_rename import AssetRenameConflictError, AssetRenameNotFoundError, AssetRenameReport
        from lib.project.asset_types import resolve_asset_key

        if project_name not in self.projects:
            raise FileNotFoundError(project_name)
        bucket = self.projects[project_name].setdefault(table, {})
        old_key = resolve_asset_key(bucket, old_name)
        if old_key is None:
            raise AssetRenameNotFoundError(old_name)
        conflict_key = resolve_asset_key(bucket, new_name)
        if conflict_key is not None and conflict_key != old_key:
            raise AssetRenameConflictError(conflict_key)
        if not dry_run:
            bucket[new_name] = bucket.pop(old_key)
        return AssetRenameReport(
            table=table,
            old_name=old_key,
            new_name=new_name,
            episodes=2,
            references=5,
            files=3,
            dry_run=dry_run,
        )

    def preview_asset_deletion(self, project_name, table, name):
        from lib.project.asset_rename import AssetDeletionPreview, AssetEpisodeReferences
        from lib.project.asset_types import resolve_asset_key

        key = resolve_asset_key(self.load_project(project_name).get(table), name)
        if key is None:
            raise KeyError(name)
        return AssetDeletionPreview(
            table=table,
            name=key,
            references=3,
            episodes=(AssetEpisodeReferences(episode=1, references=2), AssetEpisodeReferences(episode=4, references=1)),
        )

    def save_project(self, project_name, project):
        self.projects[project_name] = project

    def update_project(self, project_name, mutate_fn):
        project = self.load_project(project_name)
        mutate_fn(project)
        self.save_project(project_name, project)


def _client(monkeypatch):
    fake_pm = _FakePM()
    use_project_manager(monkeypatch, fake_pm)
    app = FastAPI()
    register_error_handlers(app)
    app.dependency_overrides[get_current_user] = lambda: CurrentUserInfo(id="default", sub="testuser", role="admin")
    app.include_router(characters.router, prefix="/api/v1", dependencies=AUTH_DEPENDENCIES)
    return TestClient(app, raise_server_exceptions=False), fake_pm


class TestAssetRouterFactory:
    def test_character_post_passes_extra_voice_style(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        with client:
            resp = client.post(
                "/api/v1/projects/demo/characters",
                json={"name": "Bob", "description": "hero", "voice_style": "calm"},
            )
            assert resp.status_code == 200
            entry = fake_pm.projects["demo"]["characters"]["Bob"]
            assert entry["voice_style"] == "calm"
            assert entry["character_sheet"] == ""
            assert entry["reference_image"] == ""

    def test_character_post_with_reference_audio_stamps_voice_updated_at(self, monkeypatch):
        """创建即携带 reference_audio 时同样须机械戳 voice_updated_at，与 PATCH/上传/
        入库导入等其它写点同一口径，否则该角色的存量片段横幅永远感知不到这次设置。"""
        client, fake_pm = _client(monkeypatch)
        with client:
            resp = client.post(
                "/api/v1/projects/demo/characters",
                json={"name": "Bob", "description": "hero", "reference_audio": "characters/refs_audio/Bob.wav"},
            )
            assert resp.status_code == 200
            entry = fake_pm.projects["demo"]["characters"]["Bob"]
            assert entry["reference_audio"] == "characters/refs_audio/Bob.wav"
            assert isinstance(entry.get("voice_updated_at"), str)
            assert entry["voice_updated_at"]

    def test_character_post_without_reference_audio_does_not_stamp(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        with client:
            resp = client.post(
                "/api/v1/projects/demo/characters",
                json={"name": "Bob", "description": "hero"},
            )
            assert resp.status_code == 200
            entry = fake_pm.projects["demo"]["characters"]["Bob"]
            assert "voice_updated_at" not in entry

    def test_character_post_rejects_dismissed_at(self, monkeypatch):
        """新建角色尚无 voice_updated_at，PATCH 侧的等值校验在创建时恒不成立；创建
        端点直接拒绝携带该字段，防止绕过 PATCH 校验写入远未来时间戳。"""
        client, fake_pm = _client(monkeypatch)
        with client:
            resp = client.post(
                "/api/v1/projects/demo/characters",
                json={"name": "Bob", "description": "hero", "voice_notice_dismissed_at": "9999-12-31T00:00:00+00:00"},
            )
            assert resp.status_code == 422
            assert "Bob" not in fake_pm.projects["demo"]["characters"]

    def test_character_post_400_on_path_unsafe_name(self, monkeypatch):
        """名字含路径分隔符须在 HTTP 边界拒绝：这类名字会让生成（嵌套文件路径）
        与后续单段路由（PATCH/DELETE/{name}）全部失效。"""
        client, fake_pm = _client(monkeypatch)
        with client:
            for bad_name in ("李白/诗人", "a\\b", ".."):
                resp = client.post(
                    "/api/v1/projects/demo/characters",
                    json={"name": bad_name, "description": "x"},
                )
                assert resp.status_code == 400, bad_name
                assert bad_name not in fake_pm.projects["demo"]["characters"]

    def test_character_post_409_on_duplicate(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Alice"] = {
            "description": "old",
            "character_sheet": "",
            "voice_style": "",
            "reference_image": "",
        }
        with client:
            resp = client.post(
                "/api/v1/projects/demo/characters",
                json={"name": "Alice", "description": "dup", "voice_style": ""},
            )
            assert resp.status_code == 409

    @pytest.mark.parametrize("locale", ["zh", "en", "vi"])
    def test_character_post_409_on_cross_type_duplicate_is_localized(self, monkeypatch, locale):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["scenes"]["Shared"] = {"description": "scene", "scene_sheet": ""}
        with client:
            resp = client.post(
                "/api/v1/projects/demo/characters",
                json={"name": "Shared", "description": "character"},
                headers={"Accept-Language": locale},
            )
        assert resp.status_code == 409
        assert "Shared" in resp.json()["detail"]
        assert fake_pm.projects["demo"]["characters"] == {}

    def test_character_patch_accepts_extra_fields(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Alice"] = {
            "description": "old",
            "character_sheet": "",
            "voice_style": "",
            "reference_image": "",
        }
        with client:
            resp = client.patch(
                "/api/v1/projects/demo/characters/Alice",
                json={
                    "description": "new",
                    "voice_style": "strong",
                    "character_sheet": "characters/Alice.png",
                    "reference_image": "characters/refs/Alice.png",
                },
            )
            assert resp.status_code == 200
            entry = fake_pm.projects["demo"]["characters"]["Alice"]
            assert entry["voice_style"] == "strong"
            assert entry["reference_image"] == "characters/refs/Alice.png"

    def test_character_patch_normalizes_aliases(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Alice"] = {"description": "old", "aliases": ["旧称"]}
        with client:
            resp = client.patch(
                "/api/v1/projects/demo/characters/Alice",
                json={"aliases": [" 阿离 ", "阿离", "Alice", ""]},
            )
        assert resp.status_code == 200
        assert fake_pm.projects["demo"]["characters"]["Alice"]["aliases"] == ["阿离"]

    def test_character_patch_rejects_non_string_value(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Alice"] = {
            "description": "old",
            "character_sheet": "",
            "voice_style": "",
            "reference_image": "",
        }
        with client:
            resp = client.patch(
                "/api/v1/projects/demo/characters/Alice",
                json={"reference_image": {"foo": "bar"}},
            )
            assert resp.status_code == 422
            assert fake_pm.projects["demo"]["characters"]["Alice"]["reference_image"] == ""

    def test_character_patch_reference_audio_stamps_voice_updated_at(self, monkeypatch):
        """reference_audio 本应只经 update_character_reference_audio 写入，但该字段仍在通用
        PATCH 可写集合内；经这条路径改声音时也须补戳 voice_updated_at，否则存量过渡横幅
        感知不到变化。"""
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Alice"] = {
            "description": "old",
            "character_sheet": "",
            "voice_style": "",
            "reference_image": "",
            "reference_audio": "",
        }
        with client:
            resp = client.patch(
                "/api/v1/projects/demo/characters/Alice",
                json={"reference_audio": "characters/refs_audio/Alice.wav"},
            )
            assert resp.status_code == 200
            entry = fake_pm.projects["demo"]["characters"]["Alice"]
            assert entry["reference_audio"] == "characters/refs_audio/Alice.wav"
            assert isinstance(entry.get("voice_updated_at"), str)
            assert entry["voice_updated_at"]

    def test_character_confirms_clone_for_its_own_sample_and_edit_clears_confirmation(self, monkeypatch, tmp_path):
        from lib.backends.audio_profiles import AudioProfile
        from lib.config.resolver import ConfigResolver
        from lib.speech.audio_utils import VOICE_CLONE_CONFIRMATION

        async def profile(_self, provider, model):
            assert (provider, model) == ("custom-7", "speech-2.8-turbo")
            return AudioProfile()

        client, fake_pm = _client(monkeypatch)
        monkeypatch.setattr(ConfigResolver, "audio_model_profile", profile)
        monkeypatch.setattr(fake_pm, "get_project_path", lambda _name: tmp_path)
        rel = "characters/refs_audio/Alice.wav"
        sample = tmp_path / rel
        sample.parent.mkdir(parents=True)
        sample.write_bytes(b"RIFF-authorized")
        entry = {"description": "old", "reference_audio": rel}
        fake_pm.projects["demo"]["characters"]["Alice"] = entry
        url = "/api/v1/projects/demo/characters/Alice"
        with client:
            reply = client.patch(
                url,
                json={
                    "tts_backend": "custom-7/speech-2.8-turbo",
                    "tts_voice": "authorized-project-clone",
                    "confirm_voice_clone": True,
                },
            )
            assert reply.status_code == 200, reply.text
            assert entry[VOICE_CLONE_CONFIRMATION]
            assert client.patch(url, json={"tts_voice": "another-voice"}).status_code == 200
            assert VOICE_CLONE_CONFIRMATION not in entry

    def test_character_patch_reference_audio_unchanged_does_not_stamp(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Alice"] = {
            "description": "old",
            "character_sheet": "",
            "voice_style": "",
            "reference_image": "",
            "reference_audio": "characters/refs_audio/Alice.wav",
        }
        with client:
            resp = client.patch(
                "/api/v1/projects/demo/characters/Alice",
                json={"reference_audio": "characters/refs_audio/Alice.wav", "description": "new"},
            )
            assert resp.status_code == 200
            entry = fake_pm.projects["demo"]["characters"]["Alice"]
            assert "voice_updated_at" not in entry

    def test_character_patch_accepts_dismissed_at_matching_current_voice_updated_at(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Alice"] = {
            "description": "old",
            "character_sheet": "",
            "voice_style": "",
            "reference_image": "",
            "reference_audio": "characters/refs_audio/Alice.wav",
            "voice_updated_at": "2026-01-01T00:00:00+00:00",
        }
        with client:
            resp = client.patch(
                "/api/v1/projects/demo/characters/Alice",
                json={"voice_notice_dismissed_at": "2026-01-01T00:00:00+00:00"},
            )
            assert resp.status_code == 200
            entry = fake_pm.projects["demo"]["characters"]["Alice"]
            assert entry["voice_notice_dismissed_at"] == "2026-01-01T00:00:00+00:00"

    def test_character_patch_rejects_dismissed_at_not_matching_voice_updated_at(self, monkeypatch):
        """voice_notice_dismissed_at 只能确认到角色当前实际的 voice_updated_at，不接受任意
        字符串——否则客户端可写入远未来时间戳，永久压制存量过渡横幅。"""
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Alice"] = {
            "description": "old",
            "character_sheet": "",
            "voice_style": "",
            "reference_image": "",
            "reference_audio": "characters/refs_audio/Alice.wav",
            "voice_updated_at": "2026-01-01T00:00:00+00:00",
        }
        with client:
            resp = client.patch(
                "/api/v1/projects/demo/characters/Alice",
                json={"voice_notice_dismissed_at": "9999-12-31T00:00:00+00:00"},
            )
            assert resp.status_code == 422
            assert "voice_notice_dismissed_at" not in fake_pm.projects["demo"]["characters"]["Alice"]

    def test_unknown_asset_type_raises(self):
        from server.routers.assets._asset_router_factory import build_asset_router

        with pytest.raises(ValueError, match="unknown asset_type"):
            build_asset_router(asset_type="unknown", pm_getter=lambda: None)


class TestAssetRouterNoLeak:
    """末端 catch-all：未预期异常返回通用 500，内部异常细节不泄露给客户端。

    把 add/update/delete 各自 try 块里最早调用的 pm_getter（get_project_manager）
    monkeypatch 成抛带哨兵串的 RuntimeError，绕过前置的 FileNotFoundError/HTTPException
    分支落到末端 except Exception，断言 500、detail 为通用 i18n 文案且哨兵串不出现在响应体。
    """

    def test_add_unexpected_error_no_leak(self, monkeypatch):
        monkeypatch.setattr(characters, "get_project_manager", lambda: (_ for _ in ()).throw(RuntimeError("LEAK_add")))
        app = FastAPI()
        register_error_handlers(app)
        app.dependency_overrides[get_current_user] = lambda: CurrentUserInfo(id="default", sub="testuser", role="admin")
        app.include_router(characters.router, prefix="/api/v1", dependencies=AUTH_DEPENDENCIES)
        with TestClient(app, raise_server_exceptions=False) as client:
            resp = client.post("/api/v1/projects/demo/characters", json={"name": "Bob", "description": "x"})
            assert resp.status_code == 500
            assert resp.json()["detail"] == _INTERNAL_ERROR_DETAIL
            assert "LEAK_add" not in resp.text

    def test_update_unexpected_error_no_leak(self, monkeypatch):
        monkeypatch.setattr(
            characters, "get_project_manager", lambda: (_ for _ in ()).throw(RuntimeError("LEAK_update"))
        )
        app = FastAPI()
        register_error_handlers(app)
        app.dependency_overrides[get_current_user] = lambda: CurrentUserInfo(id="default", sub="testuser", role="admin")
        app.include_router(characters.router, prefix="/api/v1", dependencies=AUTH_DEPENDENCIES)
        with TestClient(app, raise_server_exceptions=False) as client:
            resp = client.patch("/api/v1/projects/demo/characters/Alice", json={"description": "new"})
            assert resp.status_code == 500
            assert resp.json()["detail"] == _INTERNAL_ERROR_DETAIL
            assert "LEAK_update" not in resp.text

    def test_delete_unexpected_error_no_leak(self, monkeypatch):
        monkeypatch.setattr(
            characters, "get_project_manager", lambda: (_ for _ in ()).throw(RuntimeError("LEAK_delete"))
        )
        app = FastAPI()
        register_error_handlers(app)
        app.dependency_overrides[get_current_user] = lambda: CurrentUserInfo(id="default", sub="testuser", role="admin")
        app.include_router(characters.router, prefix="/api/v1", dependencies=AUTH_DEPENDENCIES)
        with TestClient(app, raise_server_exceptions=False) as client:
            resp = client.delete("/api/v1/projects/demo/characters/Alice")
            assert resp.status_code == 500
            assert resp.json()["detail"] == _INTERNAL_ERROR_DETAIL
            assert "LEAK_delete" not in resp.text


class TestNfcConvergence:
    """PATCH/DELETE 的路径参数与桶 key 形态可以不同：登记闸口落 NFC，存量 key 未迁移。"""

    def test_patch_resolves_across_normalization_forms(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"][_NAME_NFD] = {"name": _NAME_NFD, "description": "legacy"}

        resp = client.patch(f"/api/v1/projects/demo/characters/{_NAME_NFC}", json={"description": "new"})

        assert resp.status_code == 200
        chars = fake_pm.projects["demo"]["characters"]
        assert list(chars) == [_NAME_NFD]
        assert chars[_NAME_NFD]["description"] == "new"

    def test_delete_resolves_across_normalization_forms(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"][_NAME_NFC] = {"name": _NAME_NFC, "description": "d"}

        resp = client.delete(f"/api/v1/projects/demo/characters/{_NAME_NFD}")

        assert resp.status_code == 200
        assert fake_pm.projects["demo"]["characters"] == {}


class TestRenameEndpoint:
    """级联重命名端点：dry_run 预览与执行同一路由，错误按 400/404/409 映射。"""

    def test_rename_executes_and_returns_counts(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Bob"] = {"description": "hero"}

        resp = client.post("/api/v1/projects/demo/characters/Bob/rename", json={"new_name": "Alice"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        assert body["dry_run"] is False
        assert (body["episodes"], body["references"], body["files"]) == (2, 5, 3)
        assert body["new_name"] == "Alice"
        assert list(fake_pm.projects["demo"]["characters"]) == ["Alice"]

    def test_rename_dry_run_previews_without_writing(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Bob"] = {"description": "hero"}

        resp = client.post(
            "/api/v1/projects/demo/characters/Bob/rename",
            json={"new_name": "Alice", "dry_run": True},
        )

        assert resp.status_code == 200
        assert resp.json()["dry_run"] is True
        assert list(fake_pm.projects["demo"]["characters"]) == ["Bob"]

    def test_rename_missing_returns_404(self, monkeypatch):
        client, _fake_pm = _client(monkeypatch)
        resp = client.post("/api/v1/projects/demo/characters/Ghost/rename", json={"new_name": "Alice"})
        assert resp.status_code == 404

    def test_rename_conflict_returns_409(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Bob"] = {"description": "hero"}
        fake_pm.projects["demo"]["characters"][_NAME_NFD] = {"description": "existing"}

        resp = client.post("/api/v1/projects/demo/characters/Bob/rename", json={"new_name": _NAME_NFC})

        assert resp.status_code == 409
        assert list(fake_pm.projects["demo"]["characters"]) == ["Bob", _NAME_NFD]

    def test_rename_invalid_new_name_returns_400(self, monkeypatch):
        client, _fake_pm = _client(monkeypatch)
        resp = client.post("/api/v1/projects/demo/characters/Bob/rename", json={"new_name": "bad/name"})
        assert resp.status_code == 400


class TestDeleteDryRun:
    """删除端点的 dry_run：只返回按集列出的引用数，资产保留。"""

    def test_dry_run_returns_references_by_episode_and_keeps_the_asset(self, monkeypatch):
        client, fake_pm = _client(monkeypatch)
        fake_pm.projects["demo"]["characters"]["Bob"] = {"description": "hero"}

        resp = client.delete("/api/v1/projects/demo/characters/Bob", params={"dry_run": "true"})

        assert resp.status_code == 200
        assert resp.json() == {
            "success": True,
            "dry_run": True,
            "name": "Bob",
            "references": 3,
            "episodes": [{"episode": 1, "references": 2}, {"episode": 4, "references": 1}],
        }
        assert "Bob" in fake_pm.projects["demo"]["characters"]
