# ForgeHub Remote Support Installer v1.0 & Revisão dos Scripts de Acesso Remoto

**Data:** 2026-12-29  
**Branch:** `feature/remote-support-installer`  
**Worktree:** `/root/project/forgehub/.claude/worktrees/remote-support-installer`  
**Versão inicial do pacote:** `1.0.0`  
**Solicitante:** Marcelo — Product Owner (Darckware)

---

## 1. Contexto e Problema

No módulo **Acesso Remoto** do ForgeHub, o primeiro provisionamento de uma estação ou servidor novo (antes mesmo de cadastrar a máquina no inventário) precisa funcionar enviando um único script para o cliente ou técnico executar com privilégios administrativos.

Na revisão do fluxo atual (`Acesso Remoto › Scripts e execuções › Executar › Escolher script › Copiar script`, com `0` máquinas selecionadas) e de todos os scripts existentes do Acesso Remoto, foram identificados dois grupos de lacunas:

1. **Ausência do Remote Support Installer v1.0:** não existe um instalador padronizado, independente e idempotente para Windows e Linux que provisione **Tailscale + OpenSSH + usuário administrativo `darckware` + PowerShell como shell SSH padrão (Windows) + firewall restrito à Tailscale + tratamento do erro 401 do Tailscale + backup/rollback + relatório final**, nem uma tela no Acesso Remoto para baixar os instaladores puros, verificar SHA-256 e consultar documentação/rollback.
2. **Inconsistências e falhas na sequência de scripts existentes e suas variações:**
   - `POST /api/v1/host-scripts/{id}:render` não gera Auth Key via API da Tailscale quando `TAILSCALE_AUTHKEY` é deixado em branco com `TAILSCALE_TAG` preenchido, fazendo o script copiado falhar na máquina alvo mesmo quando a interface afirma que o ForgeHub geraria a chave.
   - `remote_access_install` com `COMPONENTES = somente_tailscale` ainda consulta e injeta segredos do `RUSTDESK_SERVER` do ForgeVault.
   - `ExecutionComposer` permite apenas copiar texto (sem baixar `.ps1`/`.sh`, forçando colagem multilinha no Windows), exibe o aviso *"Escolha ao menos uma máquina"* como pendência geral mesmo quando o operador só quer gerar/baixar o script, e exibe a instrução fixa `ingressar.sh` para qualquer script Linux.
   - Vários scripts Windows administrativos (`tailscale_install`, `tailscale_unattended`, `user_password`, `rustdesk_firewall`, `rustdesk_password`, `host_enrollment`, `host_preparation`) não validam privilégio de Administrador logo no início.
   - `tailscale_install:windows` depende de um `.zip` externo no GitHub e não trata `401 Unauthorized: Tailscale already in use by another Windows user`; `host_enrollment.py` baixa o MSI sem validar assinatura digital e sem tratar 401.
   - Scripts Linux em `_SH_PRELUDE`, `host_enrollment.py` e `host_preparation.py` não validam elevação de forma amigável quando rodados fora do SSH, não verificam `curl`/`wget`, não garantem `tailscaled` habilitado e só configuram `ufw` (ignorando `firewalld`, `nftables` e `iptables`).
   - `diagnose_ssh.ps1` não consulta a regra `Darckware-SSH-Tailscale` e `diagnose_ssh.sh` não reporta `nftables`/`iptables`.

---

## 2. Decisões Alinhadas com o Product Owner

1. **Modo híbrido no mesmo instalador:**
   - Se o operador preencher **Auth Key do Tailscale** e/ou **Senha do usuário `darckware`** no Acesso Remoto (sem informar máquina) e copiar/baixar o script, o arquivo gerado já leva esses valores em variáveis no cabeçalho efêmero (auditado, nunca persistido em código-fonte nem em banco) e executa sem exigir que o cliente digite segredos — limpando todas as variáveis sensíveis ao final.
   - Se o instalador puro for baixado (ou se os campos ficarem em branco), o script apresenta a interface interativa padronizada da Missão v1.0 e solicita Auth Key e senha sem eco no terminal.
2. **Disponibilização integrada em dois pontos do Acesso Remoto:**
   - **Biblioteca / Executar (`Scripts e execuções › Executar`):** novos scripts de sistema `Suporte Remoto — Primeiro Acesso` (Windows e Linux), usáveis com `0` máquinas selecionadas, com botões **Copiar script** e **Baixar arquivo (`.ps1` / `.sh`)**.
   - **Sub-aba `Instaladores` (`Scripts e execuções › Instaladores`):** centraliza downloads dos instaladores puros e scripts de rollback, versão atual (`1.0.0`), hashes SHA-256 verificados e copiáveis, `CHANGELOG`, documentação completa (Instalação, Segurança, Troubleshooting, Rollback) e atalho rápido para gerar o script pré-preenchido no Executar.
3. **Política estrita da Missão v1.0 para o primeiro acesso:**
   - **Linux (`sudo`):** `darckware` recebe grupo `sudo` (Debian/Ubuntu) ou `wheel` (Rocky/Alma/RHEL), com capacidade `sudo -i`, UID normal (nunca `0`), sem login SSH direto como root e **sem `NOPASSWD` por padrão**.
   - **Usuário `darckware` já existente (Windows e Linux):** valida/corrige associação ao grupo administrativo, **preserva a senha existente** (sem redefinição automática) e reporta explicitamente essa condição no relatório final.
   - **Independência:** o instalador básico funciona sem nenhuma dependência de ForgeHub, ForgeAuth ou ForgeVault. Depois que a máquina ingressa na tailnet, o operador pode cadastrá-la no ForgeHub e usar *Configurar acesso* se desejar chave SSH única no ForgeVault e automação completa.
4. **Revisão da sequência completa e suas variações:** todas as lacunas listadas na Seção 1 são corrigidas junto na mesma entrega para manter coerência entre primeiro acesso, instalação avulsa de Tailscale/RustDesk, preparação, ingresso e diagnóstico.

---

## 3. Arquitetura da Fonte Única (`remote-support/`)

### 3.1. Estrutura do pacote na raiz do repositório

```text
remote-support/
├── installers/
│   ├── windows/
│   │   └── install-windows.ps1
│   └── linux/
│       └── install-linux.sh
├── rollback/
│   ├── rollback-windows.ps1
│   └── rollback-linux.sh
├── tests/
│   ├── windows/
│   │   └── test-install-windows.ps1
│   └── linux/
│       └── test-install-linux.sh
├── docs/
│   ├── INSTALLATION.md
│   ├── SECURITY.md
│   ├── TROUBLESHOOTING.md
│   └── ROLLBACK.md
├── checksums.sha256
├── CHANGELOG.md
├── VERSION
└── README.md
```

### 3.2. Empacotamento e acesso pelo Backend (Dev + Docker)

- `docker-compose.yml` monta `./remote-support:/app/remote-support:ro` no serviço `forgehub-backend` (exatamente o mesmo padrão já adotado para `./docs/releases/CHANGELOG.md:/app/CHANGELOG.md:ro`).
- Novo módulo `backend/app/core/remote_support.py`:
  - Resolve a pasta raiz em ordem: `<repo_root>/remote-support`, `<backend_root>/remote-support` (compatível com `./dev.sh`, `pytest` e container `/app`).
  - Mantém catálogo tipado e fixo (allowlist, sem path traversal) dos 4 arquivos baixáveis (`install-windows`, `install-linux`, `rollback-windows`, `rollback-linux`) e dos 4 documentos (`installation`, `security`, `troubleshooting`, `rollback`), além de `VERSION`, `CHANGELOG.md` e `checksums.sha256`.
  - Calcula SHA-256 em tempo real e compara com `checksums.sha256`, expondo o status de verificação (`verified: bool`) e o hash real.
  - Fornece `load_installer_script("windows" | "linux")` consumido por `backend/app/core/system_scripts.py`, garantindo **fonte única** sem duplicação de código entre o instalador standalone e a biblioteca de scripts.

---

## 4. Especificação Técnica dos Instaladores e Rollbacks

### 4.1. Códigos de saída padronizados (Windows e Linux)

| Código | Significado |
|---:|---|
| `0` | Instalação concluída e validada com sucesso |
| `10` | Privilégios administrativos / root ausentes |
| `15` | Sistema operacional ou arquitetura não suportados / dependência crítica ausente |
| `20` | Entradas inválidas (Auth Key ausente/inválida ou senha fora da política de complexidade) |
| `30` | Falha ao instalar, iniciar ou autenticar o Tailscale |
| `31` | Conflito de sessão Tailscale (401) persistente — requer ação na sessão proprietária |
| `40` | Falha ao instalar, configurar ou validar OpenSSH Server/Client / TCP 22 |
| `50` | Falha ao criar/validar o usuário `darckware` ou privilégios administrativos |
| `60` | Falha ao configurar ou validar o firewall |
| `70` | Falha na configuração de shell padrão ou na validação pós-instalação |

### 4.2. Política de credenciais e validação de entradas (Windows e Linux)

- **Complexidade da senha (quando um novo usuário `darckware` for criado):** mínimo 12 caracteres, contendo ao menos 1 letra maiúscula, 1 letra minúscula, 1 dígito e 1 símbolo; sem caracteres de controle (`NUL`/quebra de linha).
- **Auth Key do Tailscale:** formato `tskey-...` (sem espaços/quebras de linha). Se o Tailscale já estiver instalado e com `BackendState == Running` e IP Tailscale ativo, a instalação é idempotente e não exige nova Auth Key nem desconecta a máquina.
- **Se o usuário `darckware` já existir:** não exige redefinição de senha; se uma senha foi pré-preenchida ou digitada, ela **não** é aplicada sobre a senha existente, e o relatório final registra `Preservada (usuario ja existia)`.
- **Proteção contra vazamento:**
  - Entrada interativa sem exibição de caracteres (`Read-Host -AsSecureString` no Windows; `read -r -s` no Linux).
  - Variáveis sensíveis (`TAILSCALE_AUTHKEY`, `DARCKWARE_PASSWORD`, objetos `SecureString`/temporários) limpas explicitamente em `finally` (Windows) e `trap cleanup EXIT INT TERM` (Linux).
  - Nenhum segredo é escrito em stdout, stderr, arquivo de log ou relatório final; funções de log aplicam redação defensiva sobre `tskey-[A-Za-z0-9-]+` e sobre a senha em memória.
  - No Linux, a senha é enviada via `stdin` para `chpasswd` (nunca em argumentos de linha de comando) e o arquivo de log é criado com `chmod 600`.
  - No Windows, a pasta de estado/log/backup (`%ProgramData%\Darckware\RemoteSupport`) recebe ACL restrita a Administradores (`*S-1-5-32-544`) e SYSTEM (`*S-1-5-18`), e o script é salvo como UTF-8 com BOM e CRLF para funcionar corretamente tanto no Windows PowerShell 5.1 quanto no PowerShell 7+.

- **Compatibilidade com `render_script` (modo híbrido sem quebra de sintaxe):**
  - `backend/app/core/host_scripts.py` (`render_script`) preserva qualquer shebang inicial (`#!...`) na linha 1, inserindo as atribuições de parâmetros imediatamente após a linha do shebang (para que `chmod +x` / execução direta continue usando `#!/usr/bin/env bash`).
  - `install-windows.ps1` não declara bloco `param(...)` de topo (lê variáveis de escopo `$TAILSCALE_AUTHKEY` / `$DARCKWARE_PASSWORD` ou `$env:TAILSCALE_AUTHKEY` / `$env:DARCKWARE_PASSWORD`), garantindo compatibilidade direta com o prelúdio de variáveis gerado por `render_script`.
  - `install-linux.sh` usa `#!/usr/bin/env bash` e, caso seja invocado via `sudo sh install-linux.sh` (onde `/bin/sh` pode ser `dash`), re-executa automaticamente sob `bash "$0" "$@"` antes de ativar `set -o pipefail` ou usar `read -r -s`.

### 4.3. Instalador Windows (`install-windows.ps1`)

1. **Banner e detecção:** exibe o cabeçalho padronizado v1.0.0 com `Sistema operacional: WINDOWS (<Caption>)` e `Hostname: $env:COMPUTERNAME`; valida Windows 10/11 ou Windows Server 2019/2022/2025 e arquitetura `amd64`/`arm64`.
2. **Privilégios:** valida `WindowsBuiltInRole::Administrator` (código `10` se ausente). Não altera permanentemente `ExecutionPolicy` nem desabilita Defender/Firewall.
3. **Backup prévio:** registra em `%ProgramData%\Darckware\RemoteSupport\backup-<timestamp>.json` (e `latest-backup.json`) o estado anterior de: `HKLM:\SOFTWARE\OpenSSH\DefaultShell`, existência e estado de `OpenSSH-Server-In-TCP`, existência de `Darckware-SSH-Tailscale`, existência prévia do usuário `darckware`, estado do serviço `Tailscale` e `sshd`.
4. **Tailscale:**
   - Verifica se `$env:ProgramFiles\Tailscale\tailscale.exe` existe.
   - Se não existir: baixa `https://pkgs.tailscale.com/stable/tailscale-setup-latest-<arch>.msi` com TLS 1.2, timeout e até 3 tentativas controladas (sem Winget).
   - Valida assinatura Authenticode com `Get-AuthenticodeSignature`: exige `Status -eq 'Valid'` e `SignerCertificate.Subject` contendo `Tailscale Inc.`. Remove o MSI em `finally`.
   - Executa instalação silenciosa `msiexec.exe /i "<msi>" /quiet /norestart TS_UNATTENDEDMODE=always` (aceita `0` e `3010`), configura serviço `Tailscale` como `Automatic` e aguarda o serviço ficar `Running`.
   - Se `BackendState` não for `Running`: executa `tailscale up --auth-key="<AUTH_KEY>" --unattended=true` (preservando as tags definidas na Auth Key).
   - **Tratamento do erro 401 (`401 Unauthorized` / `already in use by`):**
     - Verifica se a sessão atual não depende da interface Tailscale (checa variável `SSH_CONNECTION` começando em `100.64-127.*` e conexões TCP remotas estabelecidas nas portas `22`/`3389` a partir de `100.64.0.0/10` associadas à sessão atual).
     - Se depender do Tailscale: aborta recuperação destrutiva e orienta o operador a executar localmente ou na sessão proprietária (código `31`).
     - Se for seguro: executa exatamente (1) `Stop-Service Tailscale -Force`, (2) encerrar processo `tailscale-ipn` (`Stop-Process -Name tailscale-ipn -Force -ErrorAction SilentlyContinue`), (3) `Set-Service Tailscale -StartupType Automatic`, (4) `Start-Service Tailscale`, (5) aguardar serviço operacional (timeout controlado), (6) repetir `tailscale up --auth-key=... --unattended=true`.
     - Nunca encerra sessões de usuários Windows. Se o 401 persistir após a tentativa, emite instrução clara para executar na sessão proprietária e encerra com código `31`.
   - Captura IPv4 Tailscale (`tailscale ip -4`), tags (`tailscale status --json` -> `Self.Tags`) e valida `BackendState -eq 'Running'`.
5. **OpenSSH:**
   - Se `sshd` ausente: verifica/instala `OpenSSH.Server~~~~0.0.1.0` via `Add-WindowsCapability -Online`.
   - Verifica/instala `OpenSSH.Client~~~~0.0.1.0` via `Add-WindowsCapability -Online` (tolerando instalações pré-existentes no PATH).
   - Configura `sshd` para `Automatic`, inicia o serviço e valida escuta real em TCP 22 (`Get-NetTCPConnection -LocalPort 22 -State Listen`).
6. **Usuário `darckware`:**
   - Resolve o grupo local de Administradores pelo SID `S-1-5-32-544`.
   - Se não existir: cria `darckware` (`FullName = 'Darckware - Suporte Tecnico'`, `Description = 'Conta administrativa de suporte remoto'`, `-PasswordNeverExpires`, `-AccountNeverExpires`) e adiciona ao grupo `S-1-5-32-544` (com fallback `net localgroup`).
   - Se já existir: garante conta habilitada, valida/corrige associação ao grupo `S-1-5-32-544`, **preserva a senha existente** e marca no relatório.
7. **PowerShell como shell padrão SSH:**
   - Aplica `New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name 'DefaultShell' -Value 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -PropertyType String -Force`.
   - Valida lendo o registro de volta e confirmando que o executável existe.
8. **Firewall Windows (`Darckware-SSH-Tailscale`):**
   - Detecta dinamicamente a interface Tailscale (`Get-NetIPAddress -AddressFamily IPv4` com `100.64-127.*` ou `Get-NetAdapter` com `InterfaceDescription`/`Name` contendo `Tailscale`).
   - Cria ou atualiza a regra `Darckware-SSH-Tailscale`: `Direction = Inbound`, `Protocol = TCP`, `LocalPort = 22`, `InterfaceAlias = <Tailscale>`, `RemoteAddress = 100.64.0.0/10`, `Action = Allow`, `Profile = Any`.
   - Inspeciona regras inbound TCP/22 habilitadas: desabilita `OpenSSH-Server-In-TCP` quando ativa (registrando no backup); reporta outras regras customizadas amplas sem apagar nem desabilitar o Defender Firewall.
9. **Validação pós-instalação e relatório final:**
   - Só exibe `OK` para cada item cuja verificação efetivamente passou.
   - Emite o relatório padronizado da Seção 10 diferenciando **Validação local** (executada pelo instalador) de **Validação remota** (testar de outra estação/ForgeHub com `ssh darckware@<IP>`).

### 4.4. Instalador Linux (`install-linux.sh`)

1. **Banner e detecção:** Bash (`#!/usr/bin/env bash`, `set -euo pipefail`), valida execução como root (`id -u -eq 0`, código `10`), detecta distro via `/etc/os-release` (Ubuntu, Debian, Rocky Linux, AlmaLinux, RHEL — avisando e continuando com cautela em derivados compatíveis), arquitetura (`uname -m`) e gerenciador (`apt-get` / `dnf` / `yum`).
2. **Backup prévio:** salva snapshot em `/var/backups/darckware-remote-support/backup-<timestamp>/` (e symlink `latest`) com estado anterior de `sshd_config`, regras do firewall ativo (`ufw`, `firewalld`, `nftables` ou `iptables`) e existência prévia de `darckware`.
3. **Tailscale:**
   - Se `tailscale` não estiver instalado: instala via fontes oficiais (`https://tailscale.com/install.sh` baixado via `curl -fsSL` ou `wget -qO-` com timeout e retries; se nem `curl` nem `wget` existirem, instala `curl` via gerenciador da distro antes).
   - Executa `systemctl enable --now tailscaled` (com espera controlada até o socket do daemon responder).
   - Se `BackendState` não for `Running`: executa `tailscale up --auth-key="$TAILSCALE_AUTHKEY"` (com timeout/retries; preservando tags da Auth Key).
   - Captura IPv4 (`tailscale ip -4`), tags (`tailscale status --json`) e valida conexão.
4. **OpenSSH:**
   - Instala `openssh-server` e `openssh-client` (no RHEL/Rocky/Alma: `openssh-server` e `openssh-clients`) via `apt-get`/`dnf`/`yum`.
   - Identifica serviço `ssh` ou `sshd`, habilita e inicia (`systemctl enable --now`).
   - Verifica que `PermitRootLogin` não é habilitado pelo instalador.
   - Valida escuta real na porta TCP 22 (`ss -ltn` / `netstat -ltn`).
5. **Usuário `darckware`:**
   - Determina grupo administrativo (`sudo` para Ubuntu/Debian; `wheel` para Rocky/Alma/RHEL).
   - Se não existir: `useradd -m -d /home/darckware -s /bin/bash -c "Darckware - Suporte Tecnico" darckware`, define senha via `chpasswd` em `stdin` (nunca argumento), adiciona ao grupo `sudo`/`wheel`, verifica que UID != `0`.
   - Se já existir: **preserva senha/credenciais**, garante conta desbloqueada, garante shell `/bin/bash`, valida/corrige grupo `sudo`/`wheel` e relata no relatório final.
   - **Não** cria regra `NOPASSWD` em `/etc/sudoers.d/`.
6. **Firewall Linux:**
   - Detecta mecanismo ativo na ordem: `ufw` (se `Status: active`), `firewalld` (se `firewall-cmd --state` == `running`), `nftables` (se serviço `nftables` ativo ou `nft list ruleset` não vazio), `iptables` (se regras/política DROP ativas). Se nenhum firewall ativo estiver gerenciando bloqueio, registra `Sem firewall ativo (regras locais nao aplicadas; acesso protegido por ACL Tailscale)` sem criar falso `OK` nem ativar firewall abruptamente travando SSH existente.
   - **UFW:** `ufw allow in on tailscale0 from 100.64.0.0/10 to any port 22 proto tcp comment 'Darckware-SSH-Tailscale'`, preserva regras existentes.
   - **Firewalld:** adiciona `tailscale0` à zona `trusted` ou cria rich rule na zona ativa (`rule family="ipv4" source address="100.64.0.0/10" port protocol="tcp" port="22" accept` + `--permanent` + `--reload`), preservando serviços existentes.
   - **Nftables:** cria tabela dedicada `inet darckware_remote_support` (idempotente) com regra permitindo `iifname "tailscale0" ip saddr 100.64.0.0/10 tcp dport 22 accept`, sem dar flush em tabelas existentes.
   - **Iptables:** insere (se ainda não existir) regra em `INPUT` (`-i tailscale0 -s 100.64.0.0/10 -p tcp --dport 22 -m comment --comment "Darckware-SSH-Tailscale" -j ACCEPT`), preservando regras existentes.
   - Nunca dá flush indiscriminado nem desabilita firewall; preserva acessos administrativos existentes até validação remota.
7. **Validação pós-instalação e relatório final:**
   - Exibe `Privilegios: sudo/root` e `Shell padrao: Bash`, só marcando `OK` para checagens efetivamente confirmadas, diferenciando validação local de validação remota (`ssh darckware@<IP>`).

### 4.5. Scripts de Rollback (`rollback-windows.ps1` e `rollback-linux.sh`)

- Exigem privilégios administrativos/root e leem o snapshot de backup mais recente (`latest-backup.json` / `latest`).
- **Ações padrão seguras:**
  - Remove a regra de firewall criada (`Darckware-SSH-Tailscale` no Windows; regra/tabela marcada no Linux).
  - Restaura `OpenSSH-Server-In-TCP` e `DefaultShell` no Windows (se modificados pelo instalador) a partir do backup.
- **Ações opcionais destrutivas (desligadas por padrão, exigem flag explícita `-RemoveUser` / `--remove-user`, `-LogoutTailscale` / `--logout-tailscale` ou confirmação interativa):**
  - Remover usuário `darckware` (somente se foi criado pelo instalador segundo o backup).
  - Desconectar Tailscale (`tailscale logout`).
- Nunca removem serviços compartilhados que já existiam antes da instalação.

---

## 5. Integração no ForgeHub (Acesso Remoto)

### 5.1. Backend

1. **`backend/app/core/remote_support.py`:** loader da pasta `remote-support/`, validação SHA-256 e leitura dos documentos/arquivos.
2. **`backend/app/api/routes/remote_support.py`** (prefixo `/api/v1/remote-support`, admin-only via `get_current_admin`):
   - `GET /api/v1/remote-support/info` → retorna versão (`1.0.0`), status de integridade dos checksums, lista de arquivos (`key`, `filename`, `platform`, `kind` installer|rollback, `size_bytes`, `sha256`, `checksum_valid`), lista de documentos (`key`, `title`, `filename`), e `changelog` (Markdown).
   - `GET /api/v1/remote-support/files/{file_key}` → baixa o arquivo puro (`text/plain; charset=utf-8`, `Content-Disposition: attachment; filename="..."`, header `X-Content-SHA256`), com registro de auditoria (`remote_support_file`, `downloaded`).
   - `GET /api/v1/remote-support/docs/{doc_key}` → retorna o conteúdo Markdown do documento selecionado (`installation`, `security`, `troubleshooting`, `rollback`).
   - Registrado em `backend/app/main.py`.
3. **`backend/app/core/system_scripts.py`:**
   - Adiciona dois novos scripts de sistema na categoria `acesso_remoto`:
     - `remote_support_installer:windows` — **Suporte Remoto — Primeiro Acesso** (`windows`, `risk: "change"`, `timeout_seconds: 1200`), carregado diretamente de `remote-support/installers/windows/install-windows.ps1`.
     - `remote_support_installer:linux` — **Suporte Remoto — Primeiro Acesso** (`linux`, `risk: "change"`, `timeout_seconds: 1200`), carregado diretamente de `remote-support/installers/linux/install-linux.sh`.
   - Parâmetros (apenas 2, opcionais e secretos):
     - `TAILSCALE_AUTHKEY` — *"Auth Key do Tailscale (tskey-auth-...; vazio = solicitar no terminal)"* (`secret: True`, `required: False`)
     - `DARCKWARE_PASSWORD` — *"Senha do usuário darckware (vazio = solicitar no terminal)"* (`secret: True`, `required: False`)
4. **Correção do `:render` em `backend/app/api/routes/host_script.py` e `host_execution.py`:**
   - Em `prepare_script_run`: quando o script tem parâmetro `COMPONENTES` com valor `somente_tailscale`, **não** exigir nem carregar segredos `RUSTDESK_*` do ForgeVault (evita erro `503` e evita vazar credenciais RustDesk num script que só instala Tailscale).
   - Em `POST /api/v1/host-scripts/{script_id}:render`: se o script declara `TAILSCALE_AUTHKEY` e `TAILSCALE_TAG`, e o operador deixou `TAILSCALE_AUTHKEY` vazio mas informou `TAILSCALE_TAG`, gera automaticamente uma auth key de uso único (`preauthorized=False`) usando a credencial da API da Tailscale configurada na aba Rede Tailscale (se configurada) e injeta apenas nessa renderização efêmera (nunca gravada em log/auditoria).

### 5.2. Frontend (`frontend/src/pages/remote-access/`)

1. **`ExecutionComposer.tsx` + `useExecutionComposerViewModel.ts`:**
   - Adiciona botão **Baixar arquivo (`.ps1` / `.sh`)** ao lado de **Copiar script** (tanto antes quanto depois de renderizar): gera download local via `Blob` com nome adequado (`install-windows.ps1` / `install-linux.sh` para `remote_support_installer`, ou `<slug>.ps1`/`.sh` para os demais; arquivos `.ps1` recebem UTF-8 BOM + CRLF para total compatibilidade com Windows PowerShell 5.1).
   - Quando `0` máquinas estão selecionadas e um script da biblioteca está selecionado, diferencia visualmente que **Copiar / Baixar script** funciona sem selecionar máquina, e apenas **Revisar** (execução remota via SSH) exige máquinas.
   - Mostra aviso discreto de segurança quando o script gerado contém credenciais preenchidas (usar Auth Key de uso único e apagar o arquivo após a execução).
   - Corrige o texto de instrução Linux para não dizer `ingressar.sh` para todos os scripts (usa o nome de arquivo do script baixado e comando `sudo bash <arquivo>` ou `sudo sh <arquivo>`).
2. **Nova sub-aba `Instaladores` (`InstallersPanel.tsx`)** em `Acesso Remoto › Scripts e execuções` (`sub=installers`):
   - Cabeçalho com versão atual (`v1.0.0`), selo de integridade SHA-256 e atalhos **"Gerar script personalizado — Windows"** / **"Linux"** (que navegam para `Executar` já com `remote_support_installer` selecionado, sem máquina).
   - Cards de download para os instaladores puros (`install-windows.ps1`, `install-linux.sh`) e scripts de rollback (`rollback-windows.ps1`, `rollback-linux.sh`), com tamanho, botão de download e hash SHA-256 com botão copiar.
   - Visualizador em abas da documentação (`Instalação`, `Segurança`, `Troubleshooting`, `Rollback`, `Histórico de Versões`).
   - Layout responsivo testado em **390px** e **1440px**, com traduções em `pt-BR`, `en` e `es`.

---

## 6. Revisão e Padronização dos Scripts Existentes (Sequência e Variações)

Para garantir consistência operacional em toda a sequência de Acesso Remoto e suas variações:

1. **`system_scripts.py`:**
   - Adicionar `_WIN_REQUIRE_ADMIN` a: `tailscale_install:windows`, `tailscale_unattended:windows`, `user_password:windows`, `rustdesk_firewall:windows` e `rustdesk_password:windows`.
   - Endurecer `_SH_PRELUDE`: se `id -u != 0`, verificar `command -v sudo` e `sudo -n true` logo no início; caso falhe, sair com mensagem clara (`Execute como root ou com sudo: sudo sh <script>`) em vez de quebrar no meio do script.
   - Modernizar `tailscale_install:windows`: baixar o MSI oficial direto de `pkgs.tailscale.com` com validação Authenticode (`Tailscale Inc.`), configurar `TS_UNATTENDEDMODE=always` / serviço automático e aplicar o mesmo tratamento seguro do erro `401 Unauthorized` (eliminando dependência do `.zip` do GitHub para instalar só Tailscale).
   - Endurecer `_SH_TAILSCALE_UP` (`tailscale_install:linux` e `remote_access_install:linux`): checar `curl` com fallback `wget`, garantir `systemctl enable --now tailscaled` antes do `tailscale up` e validar IP final.
   - Proteger `tailscale_adjust:linux`: em `ver_configuracao`, não abortar se `tailscale ip -4` retornar vazio/erro quando desconectado (mostrar `nao conectado`).
   - Em `_SH_RUSTDESK_SETUP`: verificar disponibilidade de `curl` (ou `wget`) antes de baixar o `.deb`.
2. **`backend/app/core/script_assets/diagnose_ssh.ps1` e `diagnose_ssh.sh`:**
   - Windows: incluir `'Darckware-SSH-Tailscale'` na lista de regras de firewall inspecionadas.
   - Linux: acrescentar leitura somente-leitura de `nft` (`nft list tables`) e `iptables` (`iptables -S INPUT` quando root), mantendo caráter read-only.
3. **`backend/app/core/host_enrollment.py`:**
   - Windows: adicionar verificação de Administrador, validação Authenticode (`Tailscale Inc.`) do MSI baixado de `pkgs.tailscale.com`, tratamento seguro do erro `401` do Tailscale, instalação de `OpenSSH.Client~~~~0.0.1.0` e restrição `-InterfaceAlias` da interface Tailscale na regra de firewall.
   - Linux: adicionar checagem `curl`/`wget`, `systemctl enable --now tailscaled`, instalação de `openssh-client`/`openssh-clients`, suporte a `yum` e configuração de firewall para `ufw`, `firewalld`, `nftables` e `iptables`.
4. **`backend/app/core/host_preparation.py`:**
   - Windows: adicionar verificação de Administrador e garantia de `OpenSSH.Client~~~~0.0.1.0` (mantendo a regra `sshd-tailnet` compatível com as máquinas existentes e sem alterar o contrato do `PrepareDialog`).
   - Linux: adicionar suporte a `yum` e configuração de firewall para `firewalld`, `nftables` e `iptables` além de `ufw`.

---

## 7. Estratégia de Verificação, Testes e Revisão

- **Testes de scripts standalone (`remote-support/tests/`):**
  - `test-install-linux.sh`: executa testes automatizados em sandbox isolado (com `PATH` contendo stubs/mocks de `tailscale`, `systemctl`, `apt-get`/`dnf`, `useradd`, `chpasswd`, `usermod`, `ss`, `ufw`/`firewall-cmd`/`nft`/`iptables`) validando: instalação nova, modo híbrido (env vs interativo), validação de complexidade de senha, idempotência na reinstalação, preservação de senha quando `darckware` já existe, ausência de credenciais nos logs e relatório, geração de backup e execução de `rollback-linux.sh`.
  - `test-install-windows.ps1`: script de verificação estrutural/smoke em PowerShell + testes unitários Python em `backend/app/tests/test_remote_support.py` validando presença e correção de todas as diretivas críticas (Authenticode, SID `S-1-5-32-544`, `DefaultShell`, `Darckware-SSH-Tailscale`, tratamento 401 com checagem de sessão Tailscale, limpeza de segredos, BOM/CRLF no download, integridade `checksums.sha256`).
  - Validação sintática com `bash -n` (e `shellcheck` / `pwsh` se instalados no ambiente).
- **Testes Backend (`pytest` no ambiente de teste isolado):**
  - Novos testes para `/api/v1/remote-support/*` (RBAC admin-only, allowlist contra path traversal, validação SHA-256, downloads, docs).
  - Atualização/ampliação de `test_system_scripts.py`, `test_host_scripts.py`, `test_host_enrollment.py` e `test_host_preparation.py` cobrindo os novos scripts de primeiro acesso, geração de auth key no `:render`, `somente_tailscale` sem exigir segredo RustDesk e todas as correções dos scripts existentes.
  - `ruff check app`.
- **Testes Frontend (`vitest` + `npm run build`):**
  - Testes unitários de `InstallersPanel`, `ExecutionComposer` (botão baixar `.ps1`/`.sh`, geração sem máquina, aviso de segurança, instruções corretas) e `RemoteAccessPage` (sub-aba `Instaladores`).
  - Verificação visual/layout em **390px** e **1440px** no dev server isolado.
- **Revisão independente (obrigatória pela classificação P3/P4 — segurança/credenciais/firewall):**
  - Subagente revisor independente (ferramentas somente leitura) auditando todos os scripts, rotas, segurança de credenciais, tratamento 401, regras de firewall e aderência aos critérios de aceite da Missão v1.0.
  - Nenhum merge, push ou deploy sem aprovação explícita de Marcelo.
