# Users & Access Profiles (ForgeRouter Parity) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring ForgeRouter's Users and Access Profiles UX, password policy (`must_change_password`), strong password generator, `AvatarPicker`, validated deletion modal, last-admin protection, and profile `users_count` into ForgeHub while preserving ForgeHub's own fields and features (phone/job_title/department, 2FA, UserAudit, UserConnections, and Sensitive Actions).

**Architecture:** Backend adds `must_change_password` to `company.users` via Alembic, enforces last-admin protection and case-insensitive email uniqueness in `/api/v1/users`, clears `must_change_password` on `/api/v1/users/me/change-password`, and returns `users_count` on `/api/v1/profiles`. Frontend adds reusable `passwordGenerator.ts`, `AvatarPicker`, and `ConfirmDialog` `expectedText`, restructures `UsersPage`/`UserForm` and `ProfilesPage`/`ProfileForm` to render editors in place of compact tables, and gates `RequireAuth` with `ForceChangePasswordPage` when `user.must_change_password` is `true`.

**Tech Stack:** FastAPI, SQLAlchemy 2 (async), Alembic, PostgreSQL (`company` schema), pytest, Ruff; React 18, TypeScript, Tailwind CSS, shadcn/ui, React Hook Form + Zod, TanStack Query, Zustand, i18next (`pt-BR`, `en`, `es`), Vitest + React Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-14-users-profiles-forgerouter-parity-design.md`

## Global Constraints

- Work strictly inside the isolated worktree `/root/project/forgehub/.claude/worktrees/users-profiles-forgerouter-parity` (branch `feat/users-profiles-forgerouter-parity`). Never modify `/root/project/forgehub` root checkout.
- Never touch production DB (`forgehub_postgres` :5433, db `forgehub`) from tests; use the isolated test database/environment.
- Never use `--no-verify` on commits. Never merge, push, or deploy without Marcelo's explicit approval.
- Keep ForgeHub-exclusive features intact: `phone`, `job_title`, `department`, 2FA (TOTP), `UserAudit`, `UserConnections`, `SENSITIVE_ACTIONS`, and column toggle on `ProfileForm`.
- All user-visible strings must be internationalized across `pt-BR`, `en`, and `es`.
- Ruff check (`cd backend && ruff check app`), `pytest`, `npm test`, and `npm run build` must pass before completion.

---

### Task 1: Backend `must_change_password`, last-admin guard, and email uniqueness

**Files:**
- Create: `backend/alembic/versions/a8b9c0d1e2f3_add_must_change_password_to_users.py`
- Modify: `backend/app/db/models/user.py`
- Modify: `backend/app/api/schemas/user.py`
- Modify: `backend/app/api/routes/users.py`
- Create: `backend/app/tests/test_user_password_policy.py`

**Interfaces:**
- Produces:
  - `User.must_change_password: Mapped[bool]` (DB default `false`, `UserCreate` default `True`, `UserUpdate` optional `bool | None = None`, `UserOut` exposes `must_change_password: bool`).
  - `PATCH /api/v1/users/{id}` re-arms `must_change_password = True` when `password` is updated and `must_change_password` is not explicitly provided.
  - `POST /api/v1/users/me/change-password` sets `current_user.must_change_password = False`.
  - `PATCH /api/v1/users/{id}` and `DELETE /api/v1/users/{id}` return `400` if the operation would demote, deactivate, or delete the last active admin.
  - `POST /api/v1/users` and `PATCH /api/v1/users/{id}` return `400` on case-insensitive duplicate email.

- [ ] **Step 1: Write the failing backend tests**

Create `backend/app/tests/test_user_password_policy.py`:

```python
"""Tests for must_change_password policy, last-admin guard, and email uniqueness."""
import uuid

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update

from app.core.security import create_access_token
from app.db.base import AsyncSessionLocal
from app.db.models.user import User
from app.main import app


async def test_create_user_must_change_password_default_and_override(admin_headers):
    u1 = f"mcp-def-{uuid.uuid4().hex[:8]}"
    u2 = f"mcp-off-{uuid.uuid4().hex[:8]}"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": u1, "password": "secret-password",
            })
            assert r1.status_code == 201, r1.text
            assert r1.json()["must_change_password"] is True

            r2 = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": u2, "password": "secret-password", "must_change_password": False,
            })
            assert r2.status_code == 201, r2.text
            assert r2.json()["must_change_password"] is False
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.in_([u1, u2])))
            await db.commit()


async def test_patch_password_rearms_must_change_password_unless_explicit(admin_headers):
    uname = f"mcp-patch-{uuid.uuid4().hex[:8]}"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": uname, "password": "password-1", "must_change_password": False,
            })
            assert created.status_code == 201
            uid = created.json()["id"]

            # Changing password without explicit flag re-arms must_change_password
            r1 = await client.patch(f"/api/v1/users/{uid}", headers=admin_headers, json={
                "password": "password-2",
            })
            assert r1.status_code == 200
            assert r1.json()["must_change_password"] is True

            # Changing password with explicit must_change_password=False keeps it False
            r2 = await client.patch(f"/api/v1/users/{uid}", headers=admin_headers, json={
                "password": "password-3", "must_change_password": False,
            })
            assert r2.status_code == 200
            assert r2.json()["must_change_password"] is False
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username == uname))
            await db.commit()


async def test_change_my_password_clears_must_change_password(admin_headers):
    uname = f"mcp-self-{uuid.uuid4().hex[:8]}"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": uname, "password": "old-password", "must_change_password": True,
            })
            assert created.status_code == 201
            uid = created.json()["id"]
            token = create_access_token(subject=uid, extra={"is_admin": False})
            headers = {"Authorization": f"Bearer {token}"}

            chg = await client.post("/api/v1/users/me/change-password", headers=headers, json={
                "current_password": "old-password", "new_password": "new-password-123",
            })
            assert chg.status_code == 204, chg.text

            me = await client.get("/api/v1/users/me", headers=headers)
            assert me.status_code == 200
            assert me.json()["must_change_password"] is False
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username == uname))
            await db.commit()


async def test_duplicate_email_case_insensitive_returns_400(admin_headers):
    u1 = f"email-u1-{uuid.uuid4().hex[:8]}"
    u2 = f"email-u2-{uuid.uuid4().hex[:8]}"
    email = f"Dup.{uuid.uuid4().hex[:8]}@Example.COM"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": u1, "password": "password-1", "email": email,
            })
            assert r1.status_code == 201

            r2 = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": u2, "password": "password-1", "email": email.lower(),
            })
            assert r2.status_code == 400
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.in_([u1, u2])))
            await db.commit()


async def test_cannot_demote_or_deactivate_last_active_admin(admin_headers):
    async with AsyncSessionLocal() as db:
        admins = (await db.execute(
            select(User).where(User.is_admin.is_(True), User.is_active.is_(True))
        )).scalars().all()
        assert len(admins) >= 1
        target = admins[0]
        other_admin_ids = [a.id for a in admins[1:]]
        if other_admin_ids:
            await db.execute(update(User).where(User.id.in_(other_admin_ids)).values(is_active=False))
            await db.commit()
    try:
        token = create_access_token(subject=str(target.id), extra={"is_admin": True})
        headers = {"Authorization": f"Bearer {token}"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.patch(f"/api/v1/users/{target.id}", headers=headers, json={"is_admin": False})
            assert r1.status_code == 400
            r2 = await client.patch(f"/api/v1/users/{target.id}", headers=headers, json={"is_active": False})
            assert r2.status_code == 400
    finally:
        if other_admin_ids:
            async with AsyncSessionLocal() as db:
                await db.execute(update(User).where(User.id.in_(other_admin_ids)).values(is_active=True))
                await db.commit()
```

- [ ] **Step 2: Create Alembic migration `a8b9c0d1e2f3_add_must_change_password_to_users.py`**

```python
"""Add must_change_password column to company.users.

Revision ID: a8b9c0d1e2f3
Revises: f2c4a6e8b0d1
Create Date: 2026-12-14
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a8b9c0d1e2f3"
down_revision: Union[str, Sequence[str], None] = "f2c4a6e8b0d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        schema="company",
    )


def downgrade() -> None:
    op.drop_column("users", "must_change_password", schema="company")
```

- [ ] **Step 3: Update `backend/app/db/models/user.py` and `backend/app/api/schemas/user.py`**

In `backend/app/db/models/user.py`, add after `is_admin`:
```python
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
```

In `backend/app/api/schemas/user.py`:
- Add `must_change_password: bool = True` to `UserCreate`.
- Add `must_change_password: bool | None = None` to `UserUpdate`.
- Add `must_change_password: bool = False` to `UserOut`.

- [ ] **Step 4: Update `backend/app/api/routes/users.py`**

Add helpers:
```python
async def _active_admin_count(db: AsyncSession) -> int:
    res = await db.execute(
        select(func.count(User.id)).where(User.is_admin.is_(True), User.is_active.is_(True))
    )
    return int(res.scalar_one() or 0)


async def _ensure_unique_email(
    db: AsyncSession, email: str | None, exclude_user_id: uuid.UUID | None = None
) -> str | None:
    if email is None:
        return None
    cleaned = email.strip() or None
    if cleaned is None:
        return None
    stmt = select(User).where(func.lower(User.email) == cleaned.lower())
    if exclude_user_id is not None:
        stmt = stmt.where(User.id != exclude_user_id)
    if (await db.execute(stmt)).scalar_one_or_none() is not None:
        raise HTTPException(status_code=400, detail="Email already in use")
    return cleaned
```

Update `create_user`:
- Normalize and validate email via `_ensure_unique_email(db, body.email)`.
- Pass `must_change_password=body.must_change_password` to `User(...)`.

Update `change_my_password`:
- Set `current_user.must_change_password = False`.

Update `update_user`:
- If `"email" in data`: `data["email"] = await _ensure_unique_email(db, data["email"], exclude_user_id=user.id)`.
- Check last-admin guard: if `user.is_admin and user.is_active`:
  - `new_is_admin = data.get("is_admin", user.is_admin)`
  - `new_is_active = data.get("is_active", user.is_active)`
  - if `(not new_is_admin or not new_is_active) and await _active_admin_count(db) <= 1`:
    raise `HTTPException(status_code=400, detail="Cannot demote or deactivate the last active administrator")`.
- Password re-arm rule:
  - `has_explicit_mcp = "must_change_password" in data and data["must_change_password"] is not None`
  - If `"password" in data`:
    `record_user_event(...)`
    `user.hashed_password = hash_password(data.pop("password"))`
    if `not has_explicit_mcp`: `user.must_change_password = True`

Update `delete_user`:
- If `user.is_admin and user.is_active and await _active_admin_count(db) <= 1`:
  raise `HTTPException(status_code=400, detail="Cannot delete the last active administrator")`.

- [ ] **Step 5: Run backend tests & ruff**

Run (against isolated test DB):
`cd /root/project/forgehub/.claude/worktrees/users-profiles-forgerouter-parity/backend && pytest app/tests/test_user_password_policy.py app/tests/test_user_registration.py app/tests/test_auth.py -v && ruff check app/db/models/user.py app/api/schemas/user.py app/api/routes/users.py app/tests/test_user_password_policy.py`
Expected: PASS, 0 lint errors.

- [ ] **Step 6: Commit Task 1**

```bash
git add backend/alembic/versions/a8b9c0d1e2f3_add_must_change_password_to_users.py backend/app/db/models/user.py backend/app/api/schemas/user.py backend/app/api/routes/users.py backend/app/tests/test_user_password_policy.py
git commit -m "feat(users): add must_change_password policy, last-admin guard, and email uniqueness"
```

---

### Task 2: Backend `users_count` on Access Profiles

**Files:**
- Modify: `backend/app/api/schemas/profile.py`
- Modify: `backend/app/api/routes/profiles.py`
- Create: `backend/app/tests/test_profiles_users_count.py`

**Interfaces:**
- Produces: `ProfileOut.users_count: int = 0` populated on `GET /api/v1/profiles`, `GET /api/v1/profiles/{id}`, `POST /api/v1/profiles`, and `PATCH /api/v1/profiles/{id}`.

- [ ] **Step 1: Write the failing test**

Create `backend/app/tests/test_profiles_users_count.py`:

```python
"""Profiles endpoints report how many users are assigned to each profile."""
import uuid

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core.security import hash_password
from app.db.base import AsyncSessionLocal
from app.db.models.profile import Profile
from app.db.models.user import User
from app.main import app


async def test_profiles_include_users_count(admin_headers):
    pname = f"prof-count-{uuid.uuid4().hex[:8]}"
    u1 = f"prof-u1-{uuid.uuid4().hex[:8]}"
    u2 = f"prof-u2-{uuid.uuid4().hex[:8]}"
    profile_id = None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/api/v1/profiles", headers=admin_headers, json={
                "name": pname, "description": "Count test", "permissions": [],
            })
            assert created.status_code == 201, created.text
            assert created.json()["users_count"] == 0
            profile_id = uuid.UUID(created.json()["id"])

            async with AsyncSessionLocal() as db:
                db.add(User(username=u1, hashed_password=hash_password("pw1"), profile_id=profile_id))
                db.add(User(username=u2, hashed_password=hash_password("pw2"), profile_id=profile_id))
                await db.commit()

            listed = await client.get("/api/v1/profiles", headers=admin_headers)
            assert listed.status_code == 200
            found = next(p for p in listed.json() if p["id"] == str(profile_id))
            assert found["users_count"] == 2

            detail = await client.get(f"/api/v1/profiles/{profile_id}", headers=admin_headers)
            assert detail.status_code == 200
            assert detail.json()["users_count"] == 2
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.in_([u1, u2])))
            if profile_id is not None:
                await db.execute(delete(Profile).where(Profile.id == profile_id))
            await db.commit()
```

- [ ] **Step 2: Add `users_count` to `ProfileOut` and populate via grouped query in `profiles.py`**

In `backend/app/api/schemas/profile.py`:
Add `users_count: int = 0` to `ProfileOut`.

In `backend/app/api/routes/profiles.py`:
```python
async def _profile_user_counts(db: AsyncSession, profile_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not profile_ids:
        return {}
    rows = await db.execute(
        select(User.profile_id, func.count(User.id))
        .where(User.profile_id.in_(profile_ids))
        .group_by(User.profile_id)
    )
    return {pid: int(cnt) for pid, cnt in rows.all() if pid is not None}


def _to_profile_out(profile: Profile, counts: dict[uuid.UUID, int]) -> ProfileOut:
    out = ProfileOut.model_validate(profile)
    out.users_count = counts.get(profile.id, 0)
    return out
```

Use `_profile_user_counts` + `_to_profile_out` in `list_profiles`, `create_profile`, `get_profile`, and `update_profile`.

- [ ] **Step 3: Run tests & ruff**

Run: `cd /root/project/forgehub/.claude/worktrees/users-profiles-forgerouter-parity/backend && pytest app/tests/test_profiles_users_count.py app/tests/test_profile_module_catalog.py -v && ruff check app/api/schemas/profile.py app/api/routes/profiles.py app/tests/test_profiles_users_count.py`
Expected: PASS, 0 lint errors.

- [ ] **Step 4: Commit Task 2**

```bash
git add backend/app/api/schemas/profile.py backend/app/api/routes/profiles.py backend/app/tests/test_profiles_users_count.py
git commit -m "feat(profiles): include users_count in profile API responses"
```

---

### Task 3: Frontend `passwordGenerator` + `ConfirmDialog` `expectedText` validation

**Files:**
- Create: `frontend/src/lib/passwordGenerator.ts`
- Create: `frontend/src/lib/passwordGenerator.test.ts`
- Modify: `frontend/src/components/ui/confirm-dialog.tsx`
- Create: `frontend/src/components/ui/confirm-dialog.test.tsx`
- Modify: `frontend/src/i18n/locales/pt-BR/common.json`
- Modify: `frontend/src/i18n/locales/en/common.json`
- Modify: `frontend/src/i18n/locales/es/common.json`

**Interfaces:**
- Produces:
  - `generateStrongPassword(length = 16): string`
  - `copyText(text: string): Promise<boolean>`
  - `ConfirmDialogProps.expectedText?: string` (blocks confirm button until input matches `expectedText` verbatim).

- [ ] **Step 1: Write failing tests for `passwordGenerator` and `ConfirmDialog` `expectedText`**

Create `frontend/src/lib/passwordGenerator.test.ts` testing:
- default length 16, min length floor 12
- contains at least 1 uppercase, 1 lowercase, 1 digit, 1 symbol
- no ambiguous characters (`I`, `O`, `l`, `0`, `1`)
- distinct outputs across calls.

Create `frontend/src/components/ui/confirm-dialog.test.tsx` testing:
- when `expectedText="alice"` is set, confirm button is disabled initially, stays disabled on partial/wrong text, enables when `"alice"` is typed, and invokes `onConfirm` on click.
- when closed and reopened, the typed input resets to empty.

- [ ] **Step 2: Implement `frontend/src/lib/passwordGenerator.ts`**

Implement `generateStrongPassword(length = 16)` (identical CSPRNG rejection-sampling + Fisher-Yates algorithm to ForgeRouter's `passwordGenerator.ts`) and `copyText(text: string): Promise<boolean>` (Clipboard API with `<textarea>` fallback).

- [ ] **Step 3: Add `expectedText?: string` support to `frontend/src/components/ui/confirm-dialog.tsx` + i18n keys in `common.json` (`pt-BR`, `en`, `es`)**

Add `expectedText?: string` to `ConfirmDialogProps`, maintain `const [typed, setTyped] = React.useState("")`, reset on `[open, expectedText]`, render labeled `<Input>` when `expectedText` is provided, and set `disabled={loading || confirmDisabled || (Boolean(expectedText) && typed !== expectedText)}`.

- [ ] **Step 4: Run Vitest**

Run: `cd /root/project/forgehub/.claude/worktrees/users-profiles-forgerouter-parity/frontend && npx vitest run src/lib/passwordGenerator.test.ts src/components/ui/confirm-dialog.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit Task 3**

```bash
git add frontend/src/lib/passwordGenerator.ts frontend/src/lib/passwordGenerator.test.ts frontend/src/components/ui/confirm-dialog.tsx frontend/src/components/ui/confirm-dialog.test.tsx frontend/src/i18n/locales/*/common.json
git commit -m "feat(ui): add strong password generator and expectedText guard to ConfirmDialog"
```

---

### Task 4: Frontend `AvatarPicker` component + `UserSettingsMenu` integration

**Files:**
- Create: `frontend/src/components/ui/avatar-picker.tsx`
- Create: `frontend/src/components/ui/avatar-picker.test.tsx`
- Modify: `frontend/src/components/layout/UserSettingsMenu.tsx`

**Interfaces:**
- Produces:
  - `UserAvatar({ username, avatarUrl, size }: { username: string; avatarUrl?: string | null; size?: "sm" | "md" | "lg" })`
  - `AvatarPicker({ username, value, onChange, onError }: { username: string; value: string | null; onChange: (next: string | null) => void; onError?: (message: string) => void })`
  - `readAvatarFile(file: File): Promise<string>` (client-side 256px canvas downscale with FileReader fallback in jsdom).

- [ ] **Step 1: Write failing tests in `frontend/src/components/ui/avatar-picker.test.tsx`**

Test:
- renders initial fallback when `value` is null
- renders `<img>` when `value` is a data URL and shows remove button
- clicking remove button calls `onChange(null)`
- dropping a non-image file invokes `onError`.

- [ ] **Step 2: Implement `frontend/src/components/ui/avatar-picker.tsx`**

Export `UserAvatar`, `readAvatarFile`, and `AvatarPicker` styled with Tailwind/shadcn tokens (drag-and-drop highlight ring, circular preview, add/change photo button, remove photo icon button, drop hint via i18next `common` keys).

- [ ] **Step 3: Wire `AvatarPicker` into `UserSettingsMenu.tsx` account modal** (preserving all existing props and tests).

- [ ] **Step 4: Run Vitest**

Run: `cd /root/project/forgehub/.claude/worktrees/users-profiles-forgerouter-parity/frontend && npx vitest run src/components/ui/avatar-picker.test.tsx src/components/layout/UserSettingsMenu.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit Task 4**

```bash
git add frontend/src/components/ui/avatar-picker.tsx frontend/src/components/ui/avatar-picker.test.tsx frontend/src/components/layout/UserSettingsMenu.tsx
git commit -m "feat(ui): add reusable AvatarPicker with drag-and-drop and client-side resize"
```

---

### Task 5: Frontend `UsersPage` & `UserForm` (ForgeRouter layout & password generator)

**Files:**
- Modify: `frontend/src/store/authStore.ts` (`must_change_password?: boolean`, `created_at?: string`)
- Modify: `frontend/src/hooks/useAuth.ts` (add `must_change_password` to `useCreateUser`/`useUpdateUser` and `users_count` to `Profile`)
- Modify: `frontend/src/pages/users/index.tsx`
- Modify: `frontend/src/pages/users/UserForm.tsx`
- Create: `frontend/src/pages/users/UsersPage.test.tsx`
- Modify: `frontend/src/i18n/locales/pt-BR/users.json`
- Modify: `frontend/src/i18n/locales/en/users.json`
- Modify: `frontend/src/i18n/locales/es/users.json`

**Interfaces:**
- Consumes: `AvatarPicker`, `UserAvatar`, `generateStrongPassword`, `copyText`, `ConfirmDialog` (`expectedText`).
- Produces: In-place editor for create/edit user, ForgeRouter-style table (with avatar & created date), password field with eye/generate/copy, `must_change_password` checkbox, validated delete modal, while keeping `phone`, `job_title`, `department`, 2FA status, `UserAudit`, and `UserConnections`.

- [ ] **Step 1: Write failing tests in `frontend/src/pages/users/UsersPage.test.tsx`**

Test:
- clicking "Novo usuário" hides the users table and renders the editor with "Voltar para usuários"
- clicking "Gerar" populates a >=16 char password and reveals it (`type="text"`)
- `must_change_password` checkbox defaults to checked on create
- clicking Delete opens `ConfirmDialog` requiring the exact username to enable deletion.

- [ ] **Step 2: Update `authStore.ts`, `useAuth.ts`, and `users.json` (pt-BR, en, es)**

- [ ] **Step 3: Refactor `UserForm.tsx` and `UsersPage` (`index.tsx`)**

- [ ] **Step 4: Run Vitest**

Run: `cd /root/project/forgehub/.claude/worktrees/users-profiles-forgerouter-parity/frontend && npx vitest run src/pages/users/`
Expected: PASS.

- [ ] **Step 5: Commit Task 5**

```bash
git add frontend/src/store/authStore.ts frontend/src/hooks/useAuth.ts frontend/src/pages/users/ frontend/src/i18n/locales/*/users.json
git commit -m "feat(users): match ForgeRouter in-place editor, password generator, avatar picker, and validated delete"
```

---

### Task 6: Frontend `ProfilesPage` & `ProfileForm` (compact table, in-place editor, `can_view` coupling, validated delete)

**Files:**
- Modify: `frontend/src/pages/profiles/index.tsx`
- Modify: `frontend/src/pages/profiles/ProfileForm.tsx`
- Modify: `frontend/src/pages/profiles/ProfileForm.test.tsx`
- Create: `frontend/src/pages/profiles/ProfilesPage.test.tsx`
- Modify: `frontend/src/i18n/locales/pt-BR/profiles.json`
- Modify: `frontend/src/i18n/locales/en/profiles.json`
- Modify: `frontend/src/i18n/locales/es/profiles.json`

**Interfaces:**
- Consumes: `ConfirmDialog` (`expectedText`), `Profile.users_count`.
- Produces: Compact single-table `ProfilesPage` with visible module chips, `users_count`, created date, in-place editor with Back button, `can_view` auto-coupling in `ProfileForm` (while keeping column toggles and `SENSITIVE_ACTIONS`), and validated `ConfirmDialog` delete (no `window.confirm`).

- [ ] **Step 1: Write failing tests in `ProfileForm.test.tsx` and `ProfilesPage.test.tsx`**

Test:
- in `ProfileForm`: checking `can_write` automatically checks `can_view`; unchecking `can_view` unchecks `can_query`, `can_write`, `can_delete`.
- in `ProfilesPage`: renders compact table with visible module badges and `users_count`; clicking "Novo perfil" or Edit replaces the table with the editor and shows Back button; clicking Delete opens `ConfirmDialog` (never `window.confirm`) mentioning affected `users_count` and requiring exact profile name.

- [ ] **Step 2: Update `profiles.json` (pt-BR, en, es), `ProfileForm.tsx`, and `ProfilesPage` (`index.tsx`)**

- [ ] **Step 3: Run Vitest**

Run: `cd /root/project/forgehub/.claude/worktrees/users-profiles-forgerouter-parity/frontend && npx vitest run src/pages/profiles/`
Expected: PASS.

- [ ] **Step 4: Commit Task 6**

```bash
git add frontend/src/pages/profiles/ frontend/src/i18n/locales/*/profiles.json
git commit -m "feat(profiles): match ForgeRouter compact table, in-place editor, can_view coupling, and validated delete"
```

---

### Task 7: Frontend `ForceChangePasswordPage` & `RequireAuth` gate + full verification

**Files:**
- Create: `frontend/src/pages/auth/ForceChangePasswordPage.tsx`
- Create: `frontend/src/pages/auth/ForceChangePasswordPage.test.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/hooks/useAuth.ts` (`useChangeMyPassword` updates `must_change_password: false` in `authStore` on success)

**Interfaces:**
- Consumes: `useChangeMyPassword`, `useAuthStore` (`user.must_change_password`, `updateUser`, `clearAuth`).
- Produces: Mandatory password change screen inside `RequireAuth` whenever `user?.must_change_password === true`.

- [ ] **Step 1: Write failing tests in `frontend/src/pages/auth/ForceChangePasswordPage.test.tsx`**

Test:
- renders form requiring current password, new password (>=4 chars), and confirmation
- rejects mismatched passwords
- calls `POST /api/v1/users/me/change-password` and clears `must_change_password` in `authStore` on success
- clicking Logout clears auth state.

- [ ] **Step 2: Implement `ForceChangePasswordPage.tsx`, update `useChangeMyPassword` and `RequireAuth` in `App.tsx`**

- [ ] **Step 3: Run full test suites, linter, and build**

Run:
- `cd /root/project/forgehub/.claude/worktrees/users-profiles-forgerouter-parity/backend && pytest app/tests/test_user_password_policy.py app/tests/test_user_registration.py app/tests/test_profiles_users_count.py app/tests/test_profile_module_catalog.py app/tests/test_auth.py -v && ruff check app`
- `cd /root/project/forgehub/.claude/worktrees/users-profiles-forgerouter-parity/frontend && npm test && npm run build`
Expected: All PASS, 0 errors.

- [ ] **Step 4: Commit Task 7**

```bash
git add frontend/src/pages/auth/ForceChangePasswordPage.tsx frontend/src/pages/auth/ForceChangePasswordPage.test.tsx frontend/src/App.tsx frontend/src/hooks/useAuth.ts
git commit -m "feat(auth): enforce mandatory password change screen when must_change_password is true"
```
