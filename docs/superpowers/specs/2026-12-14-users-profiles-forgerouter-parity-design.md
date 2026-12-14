# Design Spec: Cadastro de Usuário e Perfis de Acesso no Padrão ForgeRouter

- **Data:** 2026-12-14
- **Projeto:** ForgeHub (`feat/users-profiles-forgerouter-parity`)
- **Referência:** ForgeRouter (`frontend/src/main.tsx`, `frontend/src/passwordGenerator.ts`, `app/main.py`, `app/storage.py`)
- **Abordagem escolhida:** Abordagem A — paridade fiel ao fluxo e UX do ForgeRouter, usando o design system nativo do ForgeHub (React, Tailwind, shadcn/ui, React Hook Form + Zod, TanStack Query, i18next) e preservando os recursos exclusivos do ForgeHub.

---

## 1. Objetivo e Escopo

Trazer para o ForgeHub a mesma experiência e regras operacionais de **Usuários** e **Perfis de Acesso** já adotadas no ForgeRouter:

1. **Editor no lugar da tabela** (tanto em Usuários quanto em Perfis de Acesso), com botão *Voltar* no cabeçalho.
2. **Cadastro/edição de usuário** com:
   - `AvatarPicker` (preview circular, drag-and-drop, resize client-side para 256px, botão remover foto).
   - Campo de senha com **mostrar/ocultar**, **gerador de senha forte (16 chars)** e **copiar**.
   - Flag configurável **`must_change_password`** (*Exigir troca de senha no próximo login*), default `true` na criação.
   - Proteção do **último administrador ativo** contra rebaixamento, desativação ou exclusão.
   - Preservação integral dos recursos exclusivos do ForgeHub: `phone`, `job_title`, `department`, status de **2FA (TOTP)**, **Auditoria de acessos** (`UserAudit`) e **Conexões/Sessões** (`UserConnections`).
3. **Perfis de Acesso** com:
   - Listagem em **tabela compacta única** (Nome, Descrição, chips de Módulos Visíveis, contagem de Usuários `users_count`, Criado em, Ações).
   - Matriz de permissões com regra de acoplamento do `can_view` (marcar *Consultar/Escrever/Excluir* ativa *Visualizar*; desmarcar *Visualizar* limpa a linha), mantendo o toggle por coluna e a seção de **Ações sensíveis** (`SENSITIVE_ACTIONS`).
4. **Exclusão validada** via `ConfirmDialog` exigindo digitar o `username` (em Usuários) ou o nome do perfil (em Perfis, exibindo aviso de quantos usuários ficarão sem perfil), eliminando `window.confirm()`.
5. **Troca obrigatória de senha no login** (`ForceChangePasswordPage` acionada pelo `RequireAuth` quando `user.must_change_password === true`).

---

## 2. Backend e Banco de Dados

### 2.1 Migration Alembic (`company.users`)
- Nova migration adicionando:
  ```sql
  ALTER TABLE company.users
    ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT false;
  ```
- Usuários existentes recebem `false` (sem bloqueio surpresa no próximo login).
- No modelo ORM `app/db/models/user.py`:
  ```python
  must_change_password: Mapped[bool] = mapped_column(
      Boolean, nullable=False, default=False, server_default="false"
  )
  ```

### 2.2 Schemas e Rotas de Usuários (`app/api/schemas/user.py`, `app/api/routes/users.py`)
- **`UserOut`**: expõe `must_change_password: bool`.
- **`UserCreate`**: aceita `must_change_password: bool = True`.
  - Valida unicidade de `username` e de `email` (case-insensitive via `func.lower(User.email) == email.lower()`, ignorando `None`/vazio), retornando `400` claro (`"Email already in use"`).
  - Grava `email = body.email.strip() or None` quando informado.
- **`UserUpdate`**: aceita `must_change_password: bool | None = None`.
  - Valida unicidade de `username` e `email` (case-insensitive, excluindo o próprio `user_id`).
  - **Regra de rearmamento de senha** (idêntica ao ForgeRouter): se `password` for enviado no `PATCH` e `must_change_password` não tiver sido explicitamente enviado no payload (`"must_change_password" not in data`), define `user.must_change_password = True`. Se o admin enviou `must_change_password` explicitamente, respeita o valor enviado.
  - **Proteção do último admin ativo**: antes de aplicar `is_admin=False` ou `is_active=False` em um usuário que atualmente é admin ativo (`user.is_admin and user.is_active`), conta quantos usuários têm `is_admin == True` e `is_active == True`. Se a contagem for `<= 1`, retorna `400` (`"Cannot demote or deactivate the last active administrator"`).
- **`DELETE /api/v1/users/{user_id}`**:
  - Mantém a trava `user_id == current_admin.id` (`400`).
  - Adiciona a proteção do último admin ativo (`400` `"Cannot delete the last active administrator"`).
- **`POST /api/v1/users/me/change-password`**:
  - Além de atualizar `hashed_password` e registrar `password_changed` na auditoria, define `current_user.must_change_password = False`.

### 2.3 Schemas e Rotas de Perfis (`app/api/schemas/profile.py`, `app/api/routes/profiles.py`)
- **`ProfileOut`**: adiciona `users_count: int = 0`.
- Helper `_profile_user_counts(db, profile_ids)` executa uma única query agregada:
  ```python
  select(User.profile_id, func.count(User.id))
      .where(User.profile_id.in_(profile_ids))
      .group_by(User.profile_id)
  ```
- `GET /api/v1/profiles`, `GET /api/v1/profiles/{id}`, `POST /api/v1/profiles` e `PATCH /api/v1/profiles/{id}` preenchem `users_count` na resposta sem N+1 queries.

---

## 3. Frontend e UX

### 3.1 `ConfirmDialog` com validação por texto (`src/components/ui/confirm-dialog.tsx`)
- Nova prop opcional `expectedText?: string`.
- Quando `expectedText` é fornecida:
  - Exibe um input controlado com label/placeholder instruindo o operador a digitar `expectedText` exatamente.
  - O botão de confirmação fica desabilitado enquanto `typed.trim() !== expectedText` (além de `loading || confirmDisabled`).
  - O estado interno `typed` é limpo sempre que `open` muda ou `expectedText` muda.

### 3.2 Gerador de senha forte (`src/lib/passwordGenerator.ts`)
- `generateStrongPassword(length = 16)`: gera senha via `crypto.getRandomValues` com rejection sampling (sem viés de módulo), garantindo no mínimo 1 maiúscula, 1 minúscula, 1 dígito e 1 símbolo (excluindo caracteres ambíguos `I, O, l, 0, 1`), embaralhada com Fisher-Yates.
- `copyText(text: string): Promise<boolean>`: usa `navigator.clipboard.writeText` com fallback seguro via `<textarea>` temporária.

### 3.3 `AvatarPicker` (`src/components/ui/avatar-picker.tsx`)
- Preview circular (`UserAvatar`: foto quando disponível ou inicial do username em círculo estilizado).
- Botão *Adicionar foto* / *Alterar foto* (dispara `<input type="file" accept="image/*">`) e botão *Remover foto* (quando há foto).
- Área com suporte a **drag-and-drop** (`onDragEnter`, `onDragOver`, `onDragLeave`, `onDrop`) com destaque visual ao arrastar imagem.
- Redimensionamento client-side via `<canvas>` (quadrado central/proporcional até 256×256, exportado como `image/webp` ou fallback `image/jpeg`), evitando payloads gigantes.
- Reutilizado em `UserForm` (e no modal de conta de `UserSettingsMenu`).

### 3.4 Página de Usuários (`src/pages/users/index.tsx`, `UserForm.tsx`)
- **Cabeçalho:** título + subtítulo explicativo; botão *Novo usuário* na listagem, trocado por *Voltar para usuários* quando o editor está aberto.
- **Editor no lugar da tabela:** quando `creating || editingUser`, renderiza o painel de `UserForm` no lugar da tabela (em vez de linha expandida inline). `UserAudit` e `UserConnections` continuam acessíveis na visualização de lista.
- **Tabela de usuários:**
  - Colunas: *Usuário* (avatar circular pequeno + `username` mono + tag *(você)*), *Nome*, *E-mail*, *Perfil*, *Papel* (badge Admin/Usuário), *Status* (badge Ativo/Inativo), *Criado em* (data formatada), *Ações* (ícones Editar, Conexões, Excluir).
  - Responsivo em 390px (scroll horizontal seguro / ações compactas) e 1440px.
- **`UserForm`:**
  - `AvatarPicker` no topo.
  - Campos: `username`, `full_name`, `email`, `phone`, `job_title`, `department`.
  - **Campo de senha único** no padrão ForgeRouter: input com botão olho (`Eye` / `EyeOff`), botão **Gerar** (`Shuffle`, gera 16 chars e revela automaticamente) e botão **Copiar** (`Copy` → `Check` por 1,8s). Na criação exige mínimo de 4 caracteres; na edição, vazio mantém a senha atual.
  - Seletor **Perfil de acesso** (oculto quando `is_admin` está marcado).
  - Checkboxes:
    - *Exigir troca de senha no próximo login* (`must_change_password`, default `true` na criação; reflete valor atual na edição).
    - *Administrador (ignora perfis)* (`is_admin`).
    - *Ativo* (`is_active`, exibido na edição).
  - Na edição, exibe status de **2FA (TOTP)** (Ativo/Inativo).
- **Exclusão:** `ConfirmDialog` com `expectedText={deleting.username}`.

### 3.5 Página de Perfis de Acesso (`src/pages/profiles/index.tsx`, `ProfileForm.tsx`)
- **Cabeçalho:** título + subtítulo explicativo; botão *Novo perfil* na listagem, trocado por *Voltar para perfis* quando o editor está aberto.
- **Editor no lugar da tabela:** quando `creating || editingProfile`, renderiza o painel de `ProfileForm` no lugar da tabela.
- **Tabela compacta de perfis:**
  - Colunas: *Nome*, *Descrição*, *Módulos visíveis* (chips com os nomes traduzidos dos módulos que têm `can_view === true`, ou *nenhum*), *Usuários* (`users_count`), *Criado em*, *Ações* (ícones Editar, Excluir).
- **`ProfileForm`:**
  - Campos *Nome* e *Descrição*.
  - **Matriz de permissões:**
    - Mantém o toggle de coluna clicando no cabeçalho.
    - Regra de acoplamento do ForgeRouter: ao ativar `can_query`, `can_write` ou `can_delete` em um módulo, `can_view` é marcado automaticamente; ao desmarcar `can_view`, `can_query`, `can_write` e `can_delete` da linha são desmarcados automaticamente.
    - No toggle de coluna: ativar `can_query`/`can_write`/`can_delete` em todos também ativa `can_view` em todos; desativar `can_view` em todos limpa todas as colunas.
  - Mantém a seção de **Ações sensíveis** (`SENSITIVE_ACTIONS`).
- **Exclusão:** substitui `window.confirm()` por `ConfirmDialog` com `expectedText={deleting.name}` e descrição avisando quantos usuários ficarão sem perfil quando `deleting.users_count > 0`.

### 3.6 Troca Obrigatória de Senha no Login (`ForceChangePasswordPage`)
- `AuthUser` em `src/store/authStore.ts` inclui `must_change_password?: boolean`.
- `RequireAuth` em `src/App.tsx` verifica `user?.must_change_password`: se `true`, renderiza `ForceChangePasswordPage` em vez do `AppLayout`.
- `ForceChangePasswordPage`:
  - Exibe aviso claro informando que a conta requer troca de senha antes de continuar.
  - Campos: *Senha atual*, *Nova senha* (com botão mostrar/ocultar e mínimo de 4 caracteres) e *Confirmar nova senha*.
  - Botões: *Salvar nova senha* (chama `POST /api/v1/users/me/change-password`; no sucesso, chama `updateUser({ must_change_password: false })` e libera o painel) e *Sair* (chama `clearAuth()` e redireciona para `/login`).

### 3.7 Internacionalização (`src/i18n/locales/{pt-BR,en,es}/`)
- Atualiza `users.json`, `profiles.json` e `common.json` nos 3 locales (`pt-BR`, `en`, `es`) com todas as novas labels, placeholders, dicas de drag-and-drop, confirmação digitada e tela de troca obrigatória de senha.

---

## 4. Estratégia de Testes e Verificação

1. **Backend (`pytest`, ambiente isolado de teste — nunca banco de produção):**
   - `test_user_password_policy.py` (ou adição em `test_users.py` / `test_profiles.py`):
     - Criação de usuário com `must_change_password` default `True` e explícito `False`.
     - `PATCH /users/{id}` com nova senha rearma `must_change_password=True` quando omitido, e respeita `must_change_password=False` quando explícito.
     - `POST /users/me/change-password` limpa `must_change_password=False`.
     - Proteção do último admin ativo em `PATCH` (`is_admin=False`, `is_active=False`) e `DELETE`.
     - Duplicidade de e-mail case-insensitive retorna `400`.
     - `GET /api/v1/profiles` retorna `users_count` exato.
   - `ruff check app`.
2. **Frontend (`Vitest` + `npm run build`):**
   - `passwordGenerator.test.ts`: tamanho mínimo, presença de todas as classes de caracteres, variação entre chamadas.
   - `confirm-dialog.test.tsx`: validação de `expectedText` bloqueando/desbloqueando botão de confirmação e resetando estado ao fechar.
   - `UsersPage` / `UserForm`: editor no lugar da tabela, gerar/mostrar/copiar senha, checkbox `must_change_password`, exclusão validada.
   - `ProfilesPage` / `ProfileForm`: tabela compacta com `users_count`, editor no lugar da tabela, acoplamento de `can_view` na matriz, exclusão validada com `ConfirmDialog` (sem `window.confirm`).
   - `ForceChangePasswordPage` / `RequireAuth`: bloqueio quando `must_change_password === true` e liberação após troca bem-sucedida.
   - Verificação de build TypeScript/Vite (`npm run build`).
   - Verificação visual em 390px e 1440px (quando dev server disponível).
