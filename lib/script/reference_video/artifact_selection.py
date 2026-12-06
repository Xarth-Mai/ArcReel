"""Manifest-aware selection and recheck evidence for reference-video images."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from lib.artifacts.artifact_activation import (
    ArtifactCurrencyResolver,
    ArtifactInputClaim,
    active_artifact_currency_resolver,
    artifact_input_is_usable,
    resolve_usable_artifact_input_claim,
    snapshot_usable_artifact_input_claim,
)
from lib.artifacts.artifact_manifest import ArtifactKey, ArtifactStatus
from lib.project.asset_types import BUCKET_KEY, asset_name_comparison_key
from lib.script.reference_video.request_projection import FilesystemReferenceAssets, ResolvedReferenceAsset
from lib.script.storyboard_sequence import StoryboardImageUnavailable, resolve_storyboard_video_image


def current_segment_storyboard(
    project_path: Path, resolver: ArtifactCurrencyResolver, episode: int, item: dict
) -> Path | None:
    unit_id = item["unit_id"]
    try:
        image = resolve_storyboard_video_image(project_path=project_path, resource_id=unit_id, item=item)
    except StoryboardImageUnavailable:
        return None
    comparison = resolver.compare(
        ArtifactKey.episode_storyboard(episode, unit_id), artifact_path=image.relative_to(project_path).as_posix()
    )
    return image if comparison.status == ArtifactStatus.CURRENT else None


class CurrentReferenceAssets:
    """Select reference images through filesystem and active-Manifest ownership.

    Product originals are user-owned source media and remain filesystem-gated.
    A Segment storyboard selected for a new submission must match the current
    plan. Asset sheets can still be selected from the project's existing versions.
    """

    def __init__(
        self, project_path: Path, project: Mapping[str, object], *, resolver: ArtifactCurrencyResolver | None = None
    ) -> None:
        self._project_path = project_path.resolve()
        self._filesystem = FilesystemReferenceAssets(project_path)
        self._resolver: ArtifactCurrencyResolver = resolver or active_artifact_currency_resolver(project_path, project)

    def preload(self, groups: Sequence[Sequence[ResolvedReferenceAsset]]) -> None:
        self._resolver.preload_sheet_history(
            {
                (BUCKET_KEY[item.reference.type], asset_name_comparison_key(item.reference.name))
                for group in groups
                for item in group
                if item.kind == "sheet"
            }
        )

    def _claim_for(self, asset: ResolvedReferenceAsset) -> ArtifactInputClaim | None:
        if asset.kind == "original":
            return None
        try:
            artifact_path = asset.path.relative_to(self._project_path).as_posix()
        except ValueError:
            return None
        if asset.kind == "storyboard":
            unit_id = asset.reference.name
            match = re.fullmatch(r"E([1-9][0-9]*)U[0-9]+", unit_id)
            if match is None:
                raise ValueError(f"invalid storyboard unit id: {unit_id}")
            key = ArtifactKey.episode_storyboard(int(match[1]), unit_id)
        else:
            key = ArtifactKey.asset_sheet(asset.reference.type, asset.reference.name)
        return ArtifactInputClaim(key=key, artifact_path=artifact_path)

    def is_available(self, asset: ResolvedReferenceAsset) -> bool:
        if not self._filesystem.is_available(asset):
            return False
        claim = self._claim_for(asset)
        if claim is None:
            return True
        if asset.kind == "storyboard":
            return (
                self._resolver.resolve_usable_entry(claim.key, artifact_path=claim.artifact_path, require_current=True)
                is not None
            )
        return artifact_input_is_usable(
            resolver=self._resolver,
            key=claim.key,
            artifact_path=claim.artifact_path,
            claims=None,
        )

    def snapshot_selected_claims(
        self,
        assets: Sequence[ResolvedReferenceAsset],
        *,
        staged_content_digests: Mapping[str, str] | None = None,
    ) -> tuple[ArtifactInputClaim, ...]:
        """Freeze formal sheets against their source or exact staged bytes."""

        claims: list[ArtifactInputClaim] = []
        for asset in assets:
            if not self._filesystem.is_available(asset):
                raise ValueError(f"selected reference image is no longer available: {asset.path}")
            claim = self._claim_for(asset)
            if claim is None:
                continue
            if staged_content_digests is None:
                selected = snapshot_usable_artifact_input_claim(
                    resolver=self._resolver,
                    key=claim.key,
                    artifact_path=claim.artifact_path,
                    require_current=asset.kind == "storyboard",
                )
            else:
                content_digest = staged_content_digests.get(claim.artifact_path)
                if content_digest is None:
                    raise ValueError(f"staged formal artifact digest is missing: {claim.artifact_path}")
                selected = resolve_usable_artifact_input_claim(
                    resolver=self._resolver,
                    key=claim.key,
                    artifact_path=claim.artifact_path,
                    content_digest=content_digest,
                    require_current=asset.kind == "storyboard",
                )
            if selected is None:
                raise ValueError(f"formal artifact input is no longer current or registered: {claim.artifact_path}")
            claims.append(selected)
        return tuple(claims)


__all__ = ["CurrentReferenceAssets", "current_segment_storyboard"]
