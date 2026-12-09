import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select

from app.api.deps import SessionDep, SettingsDep
from app.api.schemas import (
    FileOut,
    FileWrite,
    FileWritten,
    ProjectCreate,
    ProjectOut,
    TreeEntryOut,
)
from app.db.models import MEMORY_TEXT_MAX, Connection, Mission, Project, ProjectMemory
from app.providers.presets import preset_for
from app.workspace import files, git
from app.workspace.paths import PathViolation

router = APIRouter(prefix="/projects", tags=["projects"])


def _validate_workspace(raw: str) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "workspace_path must be absolute")
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "workspace_path does not exist") from None
    if not resolved.is_dir():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "workspace_path is not a directory")
    if resolved.parent == resolved:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "a drive or filesystem root cannot be a workspace"
        )
    return resolved


async def _get_project(session: SessionDep, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    return project


@router.get("", response_model=list[ProjectOut])
async def list_projects(session: SessionDep) -> list[Project]:
    result = await session.scalars(select(Project).order_by(Project.updated_at.desc()).limit(20))
    return list(result)


@router.post("", response_model=ProjectOut)
async def open_project(body: ProjectCreate, session: SessionDep) -> Project:
    """Register a workspace, or return the existing project for the same folder."""
    workspace = await run_in_threadpool(_validate_workspace, body.workspace_path)
    git_enabled = await run_in_threadpool((workspace / ".git").exists)

    project = await session.scalar(select(Project).where(Project.workspace_path == str(workspace)))
    if project is None:
        project = Project(name=workspace.name, workspace_path=str(workspace))
        session.add(project)
    project.git_enabled = git_enabled
    project.updated_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(project)
    return project


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(project_id: uuid.UUID, session: SessionDep) -> Project:
    return await _get_project(session, project_id)


@router.post("/{project_id}/git/init", response_model=ProjectOut)
async def init_git(project_id: uuid.UUID, session: SessionDep) -> Project:
    """Initialize a Git repository with one commit of the current files (explicit user action).
    Agent runs require Git so their changes stay isolated and revertible."""
    project = await _get_project(session, project_id)
    root = Path(project.workspace_path)
    if await run_in_threadpool(git.is_repo, root):
        raise HTTPException(status.HTTP_409_CONFLICT, "the workspace is already a Git repository")
    try:
        await run_in_threadpool(git.init_repo, root)
    except git.GitError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from None
    project.git_enabled = True
    project.updated_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(project)
    return project


@router.get("/{project_id}/tree", response_model=list[TreeEntryOut])
async def get_tree(
    project_id: uuid.UUID, session: SessionDep, path: str = ""
) -> list[TreeEntryOut]:
    project = await _get_project(session, project_id)
    try:
        entries = await run_in_threadpool(files.list_directory, Path(project.workspace_path), path)
    except PathViolation as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    except (FileNotFoundError, NotADirectoryError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "directory not found") from None
    return [TreeEntryOut(**vars(e)) for e in entries]


@router.get("/{project_id}/file", response_model=FileOut)
async def read_file(
    project_id: uuid.UUID, path: str, session: SessionDep, settings: SettingsDep
) -> FileOut:
    project = await _get_project(session, project_id)
    try:
        content = await run_in_threadpool(
            files.read_file,
            Path(project.workspace_path),
            path,
            max_bytes=settings.max_editor_file_bytes,
        )
    except PathViolation as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    except (files.NotAFile, FileNotFoundError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "file not found") from None
    return FileOut(**vars(content))


@router.put(
    "/{project_id}/file",
    response_model=FileWritten,
    responses={409: {"description": "File changed on disk since it was read"}},
)
async def write_file(
    project_id: uuid.UUID, body: FileWrite, session: SessionDep
) -> FileWritten | JSONResponse:
    project = await _get_project(session, project_id)
    try:
        new_hash = await run_in_threadpool(
            files.write_file,
            Path(project.workspace_path),
            body.path,
            body.content,
            base_hash=body.base_hash,
        )
    except PathViolation as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    except files.NotAFile:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "path is a directory") from None
    except files.FileConflict as exc:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": "file changed on disk", "current_hash": exc.current_hash},
        )
    return FileWritten(path=body.path, hash=new_hash)


class PrivacyConnection(BaseModel):
    id: uuid.UUID
    name: str
    local: bool  # runs on this machine: always allowed


class PrivacyOut(BaseModel):
    mode: Literal["any", "trusted", "local"]
    trusted_connections: list[uuid.UUID]
    connections: list[PrivacyConnection]


class PrivacyIn(BaseModel):
    mode: Literal["any", "trusted", "local"]
    trusted_connections: list[uuid.UUID] = Field(default_factory=list, max_length=50)


async def _privacy_out(session: SessionDep, project: Project) -> PrivacyOut:
    connections = list(await session.scalars(select(Connection).order_by(Connection.name)))
    return PrivacyOut(
        mode=project.privacy_mode,  # type: ignore[arg-type]
        trusted_connections=[uuid.UUID(str(c)) for c in project.trusted_connections or []],
        connections=[
            PrivacyConnection(id=c.id, name=c.name, local=preset_for(c.provider_type).local)
            for c in connections
        ],
    )


@router.get("/{project_id}/privacy", response_model=PrivacyOut)
async def get_privacy(project_id: uuid.UUID, session: SessionDep) -> PrivacyOut:
    """Which providers may see this project's prompts (PRD §13.5)."""
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    return await _privacy_out(session, project)


@router.put("/{project_id}/privacy", response_model=PrivacyOut)
async def set_privacy(project_id: uuid.UUID, body: PrivacyIn, session: SessionDep) -> PrivacyOut:
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    known = set(await session.scalars(select(Connection.id)))
    unknown = [str(c) for c in body.trusted_connections if c not in known]
    if unknown:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, f"no such connection: {', '.join(unknown)}"
        )
    project.privacy_mode = body.mode
    # The list only matters for "trusted"; it is kept as given so switching modes loses nothing.
    project.trusted_connections = [str(c) for c in dict.fromkeys(body.trusted_connections)]
    await session.flush()
    return await _privacy_out(session, project)


# ---------- project memory (PRD D91) ----------
# H.E.X's own short notes on a project: kept here (never in the user's repository), shown to every
# agent of the project (the newest ~2,500 characters), and fully editable by the user.

MemoryKind = Literal["decision", "lesson", "note"]
MemoryText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MEMORY_TEXT_MAX)
]


class MemoryOut(BaseModel):
    id: uuid.UUID
    kind: MemoryKind
    text: str
    source_mission_id: uuid.UUID | None
    source_mission_title: str | None
    created_at: datetime
    updated_at: datetime


class MemoryCreate(BaseModel):
    text: MemoryText
    kind: MemoryKind = "note"


class MemoryUpdate(BaseModel):
    text: MemoryText | None = None
    kind: MemoryKind | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> "MemoryUpdate":
        if self.text is None and self.kind is None:
            raise ValueError("give a text, a kind, or both")
        return self


async def _memory_out(session: SessionDep, entry: ProjectMemory) -> MemoryOut:
    title = None
    if entry.source_mission_id is not None:
        title = await session.scalar(
            select(Mission.title).where(Mission.id == entry.source_mission_id)
        )
    return MemoryOut(
        id=entry.id,
        kind=entry.kind,  # type: ignore[arg-type]
        text=entry.text,
        source_mission_id=entry.source_mission_id,
        source_mission_title=title,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


async def _get_memory(
    session: SessionDep, project_id: uuid.UUID, entry_id: uuid.UUID
) -> ProjectMemory:
    """The entry, only when it belongs to this project (another project's is a 404)."""
    await _get_project(session, project_id)
    entry = await session.scalar(
        select(ProjectMemory).where(
            ProjectMemory.id == entry_id, ProjectMemory.project_id == project_id
        )
    )
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "memory entry not found")
    return entry


@router.get("/{project_id}/memory", response_model=list[MemoryOut])
async def list_memory(project_id: uuid.UUID, session: SessionDep) -> list[MemoryOut]:
    """The project's memory, newest first."""
    await _get_project(session, project_id)
    rows = await session.scalars(
        select(ProjectMemory)
        .where(ProjectMemory.project_id == project_id)
        .order_by(ProjectMemory.created_at.desc(), ProjectMemory.id)
    )
    return [await _memory_out(session, row) for row in rows]


@router.post("/{project_id}/memory", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
async def add_memory(project_id: uuid.UUID, body: MemoryCreate, session: SessionDep) -> MemoryOut:
    await _get_project(session, project_id)
    entry = ProjectMemory(project_id=project_id, kind=body.kind, text=body.text)
    session.add(entry)
    await session.flush()
    return await _memory_out(session, entry)


@router.patch("/{project_id}/memory/{entry_id}", response_model=MemoryOut)
async def edit_memory(
    project_id: uuid.UUID, entry_id: uuid.UUID, body: MemoryUpdate, session: SessionDep
) -> MemoryOut:
    entry = await _get_memory(session, project_id, entry_id)
    if body.text is not None:
        entry.text = body.text
    if body.kind is not None:
        entry.kind = body.kind
    await session.flush()
    return await _memory_out(session, entry)


@router.delete("/{project_id}/memory/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(project_id: uuid.UUID, entry_id: uuid.UUID, session: SessionDep) -> None:
    entry = await _get_memory(session, project_id, entry_id)
    await session.delete(entry)
